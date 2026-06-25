"""Fake scanner — simulates a phone walking around a room.

Useful for testing the server / frontend without an Android device.

Models ~12 stationary APs at fixed positions inside or outside the grid;
the simulated RSSI follows a log-distance path-loss model with Gaussian
noise. Set the active cell from the frontend (or this script), the fake
phone will spray realistic RSSI values for that cell.

    python fake_scanner.py --server http://localhost:8000
"""
from __future__ import annotations

import argparse
import math
import random
import time
from dataclasses import dataclass

import urllib.request
import urllib.error
import json


@dataclass
class FakeAp:
    bssid: str
    ssid: str
    x: float
    y: float
    tx: float = -25.0  # dBm at 1 m
    n: float = 2.6     # path-loss exponent


# A handful of plausible APs across and beyond the room.
APS: list[FakeAp] = [
    FakeAp("aa:bb:cc:00:00:01", "eduroam",          0.5,  -0.4),
    FakeAp("aa:bb:cc:00:00:02", "eduroam",          4.5,  -0.4),
    FakeAp("aa:bb:cc:00:00:03", "eduroam",          2.5,   3.6),
    FakeAp("aa:bb:cc:00:00:04", "DHBW-Verwaltung",  6.0,   1.0),
    FakeAp("aa:bb:cc:00:00:05", "DHBW-Verwaltung", -1.5,   2.0),
    FakeAp("aa:bb:cc:00:00:06", "FRITZ!Box 7530",  -2.0,  -2.0),
    FakeAp("aa:bb:cc:00:00:07", "Telekom_FON",      7.0,  -2.0),
    FakeAp("aa:bb:cc:00:00:08", "iPhone Jan",       1.0,   1.5),
    FakeAp("aa:bb:cc:00:00:09", "Vodafone Hotspot", 5.0,   5.0),
    FakeAp("aa:bb:cc:00:00:0a", "guest-wifi",       3.0,   1.5),
    FakeAp("aa:bb:cc:00:00:0b", "(hidden)",         2.0,   0.5, tx=-30),
    FakeAp("aa:bb:cc:00:00:0c", "android-AP",       4.0,   2.5, tx=-35),
]


def rssi_at(ap: FakeAp, x: float, y: float) -> float:
    d = math.hypot(ap.x - x, ap.y - y)
    d = max(d, 0.4)
    return ap.tx - 10 * ap.n * math.log10(d) + random.gauss(0, 1.5)


def post(url: str, payload: dict) -> int:
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0) as r:
            return r.status
    except urllib.error.URLError:
        return -1


def get_status(base: str) -> dict | None:
    try:
        with urllib.request.urlopen(base + "/api/snapshot", timeout=2.0) as r:
            return json.loads(r.read())
    except Exception:
        return None


def cell_position(row: int, col: int, rows: int, cols: int) -> tuple[float, float]:
    # Map cell indices to metric coordinates in a 5x4 m-ish room.
    width, depth = 5.0, 4.0
    x = (col + 0.5) * width / cols
    y = (row + 0.5) * depth / rows
    return x, y


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--server", default="http://localhost:8000")
    p.add_argument("--interval", type=float, default=0.8)
    p.add_argument(
        "--auto-walk",
        action="store_true",
        help="ignore active_cell, walk all cells once for training",
    )
    p.add_argument(
        "--dwell", type=float, default=4.0,
        help="seconds per cell in auto-walk mode",
    )
    args = p.parse_args()

    print(f"▶ fake-scanner → {args.server}")
    print(f"  interval {args.interval}s   auto-walk {args.auto_walk}")

    if args.auto_walk:
        # Sweep every cell once, then keep emitting scans from the last
        # known position (so the live inference also gets fed).
        snap = get_status(args.server)
        if not snap:
            raise SystemExit("server not reachable for snapshot")
        rows = snap["status"]["rows"]
        cols = snap["status"]["cols"]
        for r in range(rows):
            for c in range(cols):
                cell_id = f"{r}-{c}"
                post(args.server, {"cell_id": cell_id})  # not used; harmless
                # Tell server which cell is active.
                _set_active(args.server, cell_id)
                x, y = cell_position(r, c, rows, cols)
                print(f"  training {cell_id} at ({x:.2f},{y:.2f})")
                t0 = time.time()
                while time.time() - t0 < args.dwell:
                    send_scan(args.server, x, y)
                    time.sleep(args.interval)
        _set_active(args.server, None)
        print("✓ training sweep complete — now feeding live inference.")
        # Park near the middle of the room.
        while True:
            rows = snap["status"]["rows"]
            cols = snap["status"]["cols"]
            x, y = cell_position(rows // 2, cols // 2, rows, cols)
            send_scan(args.server, x + random.uniform(-0.2, 0.2), y + random.uniform(-0.2, 0.2))
            time.sleep(args.interval)
    else:
        # Driven by the frontend: read active_cell from snapshot,
        # simulate scans for that location.
        while True:
            snap = get_status(args.server) or {}
            status = snap.get("status", {})
            rows = status.get("rows", 4)
            cols = status.get("cols", 5)
            cid = status.get("active_cell")
            if cid:
                r, c = map(int, cid.split("-"))
            else:
                # No active cell → simulate "person sits at the centre".
                r, c = rows // 2, cols // 2
            x, y = cell_position(r, c, rows, cols)
            x += random.uniform(-0.1, 0.1)
            y += random.uniform(-0.1, 0.1)
            send_scan(args.server, x, y)
            time.sleep(args.interval)


def send_scan(base: str, x: float, y: float) -> None:
    aps = []
    for ap in APS:
        rssi = rssi_at(ap, x, y)
        if rssi < -92:
            continue  # not heard
        aps.append({"bssid": ap.bssid, "rssi": rssi, "ssid": ap.ssid})
    post(base + "/api/scan", {"ts": time.time(), "aps": aps})


def _set_active(base: str, cell_id: str | None) -> None:
    post(base + "/api/active-cell", {"cell_id": cell_id})


if __name__ == "__main__":
    main()
