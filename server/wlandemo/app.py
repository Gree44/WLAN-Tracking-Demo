"""FastAPI app + WebSocket broadcaster.

Run with:  python -m wlandemo.app
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .sniffer_state import SnifferState
from .state import MISSING_RSSI, RadioMap, Scan

log = logging.getLogger("wlandemo")

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"


# ---------------------------------------------------------------------- models


class ApReading(BaseModel):
    bssid: str
    rssi: float
    ssid: str = ""


class ScanIn(BaseModel):
    aps: list[ApReading]
    cell_id: str | None = None  # overrides server-side active cell if set
    ts: float | None = None


class ReshapeIn(BaseModel):
    rows: int = Field(ge=1, le=20)
    cols: int = Field(ge=1, le=20)


class ActiveCellIn(BaseModel):
    cell_id: str | None


class ProbeIn(BaseModel):
    mac: str
    rssi: float
    ts: float | None = None
    ssid: str | None = None


class ProbeBatchIn(BaseModel):
    frames: list[ProbeIn]


class CalibrateIn(BaseModel):
    mac: str
    rssi_at_1m: float | None = None


class PinIn(BaseModel):
    mac: str
    pinned: bool = True


# ----------------------------------------------------------------- broadcaster


class Hub:
    """Trivial WebSocket fan-out."""

    def __init__(self) -> None:
        self.peers: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def join(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self.peers.add(ws)

    async def leave(self, ws: WebSocket) -> None:
        async with self._lock:
            self.peers.discard(ws)

    async def broadcast(self, payload: dict) -> None:
        msg = json.dumps(payload)
        dead: list[WebSocket] = []
        async with self._lock:
            peers = list(self.peers)
        for ws in peers:
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self.peers.discard(ws)


# ------------------------------------------------------------------- snapshot


def build_snapshot(rmap: RadioMap) -> dict:
    """Serialise the full demo state so the frontend can render it."""
    cell_ids, bssids, mat = rmap.fingerprint_matrix()
    inference = rmap.infer()
    distinct = rmap.distinctness()

    # Per-AP heatmap data: ssid + 2D matrix [rows][cols].
    heatmaps = []
    if bssids:
        cell_lookup = {cid: rmap.cells[cid] for cid in cell_ids}
        for j, bssid in enumerate(bssids):
            grid = [[None for _ in range(rmap.cols)] for _ in range(rmap.rows)]
            for i, cid in enumerate(cell_ids):
                cell = cell_lookup[cid]
                if cell.n_scans == 0:
                    grid[cell.row][cell.col] = None
                else:
                    val = float(mat[i, j])
                    grid[cell.row][cell.col] = None if val <= MISSING_RSSI + 0.5 else val
            meta = rmap.bssid_meta.get(bssid, {})
            heatmaps.append(
                {
                    "bssid": bssid,
                    "ssid": meta.get("ssid", ""),
                    "rssi_max": meta.get("rssi_max", MISSING_RSSI),
                    "seen": meta.get("seen", 0),
                    "grid": grid,
                }
            )
        # Sort by signal strength (strongest APs first — most informative).
        heatmaps.sort(key=lambda h: -h["rssi_max"])

    # Distinctness grid.
    distinct_grid = [[None for _ in range(rmap.cols)] for _ in range(rmap.rows)]
    for cid, score in distinct.items():
        cell = rmap.cells[cid]
        distinct_grid[cell.row][cell.col] = (
            float(score) if rmap.cells[cid].n_scans > 0 else None
        )

    # Inference grid.
    prob_grid = [[0.0 for _ in range(rmap.cols)] for _ in range(rmap.rows)]
    best = inference.get("best_cell")
    for cid, p in inference["probabilities"].items():
        cell = rmap.cells[cid]
        prob_grid[cell.row][cell.col] = float(p)

    return {
        "type": "snapshot",
        "ts": time.time(),
        "status": rmap.status(),
        "heatmaps": heatmaps,
        "distinctness": distinct_grid,
        "inference": {
            "grid": prob_grid,
            "best_cell": best,
            "scans_used": inference["scans_used"],
        },
    }


# ----------------------------------------------------------------------- wiring


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.rmap = RadioMap(rows=4, cols=5)
    app.state.hub = Hub()
    app.state.snapshot_q = asyncio.Queue(maxsize=1)
    app.state.snap_task = asyncio.create_task(_snapshot_loop(app))

    # Sniffer demo — runs alongside the fingerprinting one. Independent state,
    # independent broadcast, independent WS endpoint.
    app.state.sniffer = SnifferState()
    app.state.sniffer_hub = Hub()
    app.state.sniffer_q = asyncio.Queue(maxsize=1)
    app.state.sniffer_task = asyncio.create_task(_sniffer_snapshot_loop(app))

    try:
        yield
    finally:
        app.state.snap_task.cancel()
        app.state.sniffer_task.cancel()


async def _snapshot_loop(app: FastAPI) -> None:
    """Coalesce snapshot requests and push them to every WebSocket peer."""
    rmap: RadioMap = app.state.rmap
    hub: Hub = app.state.hub
    q: asyncio.Queue = app.state.snapshot_q
    last_push = 0.0
    while True:
        try:
            await asyncio.wait_for(q.get(), timeout=1.0)
        except asyncio.TimeoutError:
            pass  # heartbeat snapshot every second anyway
        # rate-limit to 5 fps
        wait = 0.2 - (time.time() - last_push)
        if wait > 0:
            await asyncio.sleep(wait)
        snap = build_snapshot(rmap)
        await hub.broadcast(snap)
        last_push = time.time()


def _bump(app: FastAPI) -> None:
    q: asyncio.Queue = app.state.snapshot_q
    if q.full():
        return
    try:
        q.put_nowait(None)
    except asyncio.QueueFull:
        pass


async def _sniffer_snapshot_loop(app: FastAPI) -> None:
    """Same coalescing pattern as _snapshot_loop, but for the sniffer state."""
    sniffer: SnifferState = app.state.sniffer
    hub: Hub = app.state.sniffer_hub
    q: asyncio.Queue = app.state.sniffer_q
    last_push = 0.0
    while True:
        try:
            await asyncio.wait_for(q.get(), timeout=1.0)
        except asyncio.TimeoutError:
            pass  # heartbeat → also prunes stale devices
        wait = 0.2 - (time.time() - last_push)
        if wait > 0:
            await asyncio.sleep(wait)
        sniffer.prune_stale()
        await hub.broadcast(sniffer.snapshot())
        last_push = time.time()


def _bump_sniffer(app: FastAPI) -> None:
    q: asyncio.Queue = app.state.sniffer_q
    if q.full():
        return
    try:
        q.put_nowait(None)
    except asyncio.QueueFull:
        pass


app = FastAPI(title="WLAN-Tracking-Demo", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ----------------------------------------------------------------------- routes


@app.post("/api/scan")
async def post_scan(body: ScanIn):
    rmap: RadioMap = app.state.rmap
    scan = Scan(
        ts=body.ts or time.time(),
        aps={ap.bssid: ap.rssi for ap in body.aps},
        ssids={ap.bssid: ap.ssid for ap in body.aps if ap.ssid},
        cell_id=body.cell_id,
    )
    rmap.ingest(scan)
    _bump(app)
    return {"ok": True, "n_aps": len(scan.aps)}


@app.post("/api/active-cell")
async def set_active_cell(body: ActiveCellIn):
    rmap: RadioMap = app.state.rmap
    try:
        rmap.set_active_cell(body.cell_id)
    except KeyError as e:
        raise HTTPException(404, str(e))
    _bump(app)
    return {"ok": True, "active_cell": rmap.active_cell}


@app.post("/api/reshape")
async def reshape(body: ReshapeIn):
    rmap: RadioMap = app.state.rmap
    rmap.reshape(body.rows, body.cols)
    _bump(app)
    return {"ok": True, "rows": rmap.rows, "cols": rmap.cols}


@app.post("/api/reset")
async def reset():
    rmap: RadioMap = app.state.rmap
    rmap.reset()
    _bump(app)
    return {"ok": True}


@app.get("/api/snapshot")
async def snapshot():
    return build_snapshot(app.state.rmap)


# ------------------------------------------------------ sniffer-demo routes
#
# Independent of the fingerprinting routes above. Same broadcast pattern.


@app.post("/api/probe")
async def post_probe(body: ProbeIn):
    sniffer: SnifferState = app.state.sniffer
    sniffer.ingest_probe(
        mac=body.mac, rssi=body.rssi, ts=body.ts, ssid=body.ssid
    )
    _bump_sniffer(app)
    return {"ok": True}


@app.post("/api/probe/batch")
async def post_probe_batch(body: ProbeBatchIn):
    sniffer: SnifferState = app.state.sniffer
    n = sniffer.ingest_batch([f.model_dump() for f in body.frames])
    _bump_sniffer(app)
    return {"ok": True, "n": n}


@app.post("/api/sniffer/calibrate")
async def sniffer_calibrate(body: CalibrateIn):
    sniffer: SnifferState = app.state.sniffer
    if not sniffer.calibrate(body.mac, body.rssi_at_1m):
        raise HTTPException(404, f"unknown mac {body.mac}")
    _bump_sniffer(app)
    return {"ok": True}


@app.post("/api/sniffer/pin")
async def sniffer_pin(body: PinIn):
    sniffer: SnifferState = app.state.sniffer
    if not sniffer.pin(body.mac, body.pinned):
        raise HTTPException(404, f"unknown mac {body.mac}")
    _bump_sniffer(app)
    return {"ok": True}


@app.post("/api/sniffer/reset")
async def sniffer_reset():
    sniffer: SnifferState = app.state.sniffer
    sniffer.reset()
    _bump_sniffer(app)
    return {"ok": True}


@app.get("/api/sniffer/snapshot")
async def sniffer_snapshot():
    return app.state.sniffer.snapshot()


@app.websocket("/ws/sniffer")
async def ws_sniffer(ws: WebSocket):
    hub: Hub = app.state.sniffer_hub
    sniffer: SnifferState = app.state.sniffer
    await hub.join(ws)
    try:
        await ws.send_text(json.dumps(sniffer.snapshot()))
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await hub.leave(ws)


@app.websocket("/ws")
async def ws(ws: WebSocket):
    hub: Hub = app.state.hub
    await hub.join(ws)
    try:
        # Send an immediate snapshot so new peers don't wait for an event.
        await ws.send_text(json.dumps(build_snapshot(app.state.rmap)))
        while True:
            # We don't expect client messages; just keep the socket alive.
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await hub.leave(ws)


# ----------------------------------------------------------------------- static

if FRONTEND_DIR.exists():
    app.mount(
        "/static",
        StaticFiles(directory=FRONTEND_DIR / "static"),
        name="static",
    )

    @app.get("/")
    async def index():
        return FileResponse(FRONTEND_DIR / "index.html")

    @app.get("/sniffer")
    async def sniffer_page():
        return FileResponse(FRONTEND_DIR / "sniffer.html")


# ----------------------------------------------------------------------- entry

if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    uvicorn.run("wlandemo.app:app", host="0.0.0.0", port=8000, reload=False)
