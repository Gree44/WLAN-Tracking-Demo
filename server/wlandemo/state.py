"""In-memory radio-map state + fingerprinting math.

Designed for one demo at a time. No persistence. Everything dies with the
process — that's a feature, not a bug.
"""
from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass, field
from threading import RLock
from typing import Iterable

import numpy as np

# How many recent scans we keep per cell while training (we mean them).
SCANS_PER_CELL = 32

# How many scans we keep on the live-inference ring buffer (mean over them).
LIVE_WINDOW = 5

# RSSI value we substitute when an AP wasn't heard in a scan. The actual
# noise floor of consumer Wi-Fi is around −95 dBm; we use −100 to leave
# headroom and have a stable "missing" sentinel.
MISSING_RSSI = -100.0


@dataclass
class Scan:
    """One Wi-Fi scan result from the phone."""

    ts: float
    aps: dict[str, float]  # bssid -> rssi (dBm)
    ssids: dict[str, str] = field(default_factory=dict)  # bssid -> ssid
    cell_id: str | None = None  # set during training, None during inference


@dataclass
class Cell:
    """One grid cell in the room (e.g. row 2 / seat 3)."""

    cell_id: str
    label: str
    row: int
    col: int
    scans: deque[Scan] = field(default_factory=lambda: deque(maxlen=SCANS_PER_CELL))

    @property
    def n_scans(self) -> int:
        return len(self.scans)

    def fingerprint(self, bssids: list[str]) -> np.ndarray:
        """Mean RSSI per BSSID. Missing -> MISSING_RSSI."""
        if not self.scans:
            return np.full(len(bssids), MISSING_RSSI, dtype=np.float32)
        rows = []
        for s in self.scans:
            row = [s.aps.get(b, MISSING_RSSI) for b in bssids]
            rows.append(row)
        return np.mean(rows, axis=0).astype(np.float32)


class RadioMap:
    """The central state. Thread-safe enough for our single-server demo."""

    def __init__(self, rows: int = 4, cols: int = 5) -> None:
        self._lock = RLock()
        self.rows = rows
        self.cols = cols
        self.cells: dict[str, Cell] = {}
        self._build_grid()
        # Per-AP discovery: keeps every BSSID we've ever seen, with metadata.
        self.bssid_meta: dict[str, dict] = {}
        # Currently active training cell (None = inference / idle).
        self.active_cell: str | None = None
        # Live inference ring buffer.
        self.live: deque[Scan] = deque(maxlen=LIVE_WINDOW)

    def _build_grid(self) -> None:
        for r in range(self.rows):
            for c in range(self.cols):
                cid = f"{r}-{c}"
                self.cells[cid] = Cell(
                    cell_id=cid,
                    label=f"R{r + 1} P{c + 1}",
                    row=r,
                    col=c,
                )

    # ------------------------------------------------------------------ config

    def reshape(self, rows: int, cols: int) -> None:
        with self._lock:
            self.rows = rows
            self.cols = cols
            self.cells.clear()
            self._build_grid()
            self.bssid_meta.clear()
            self.active_cell = None
            self.live.clear()

    def reset(self) -> None:
        """Wipe everything. The dramatic moment at the end of the demo."""
        with self._lock:
            for cell in self.cells.values():
                cell.scans.clear()
            self.bssid_meta.clear()
            self.active_cell = None
            self.live.clear()

    def set_active_cell(self, cell_id: str | None) -> None:
        with self._lock:
            if cell_id is not None and cell_id not in self.cells:
                raise KeyError(f"unknown cell {cell_id}")
            self.active_cell = cell_id

    # ------------------------------------------------------------------- ingest

    def ingest(self, scan: Scan) -> None:
        with self._lock:
            # Register / update BSSID metadata.
            for bssid, rssi in scan.aps.items():
                meta = self.bssid_meta.setdefault(
                    bssid,
                    {
                        "bssid": bssid,
                        "ssid": scan.ssids.get(bssid, ""),
                        "seen": 0,
                        "rssi_max": rssi,
                    },
                )
                meta["seen"] += 1
                if not meta["ssid"] and scan.ssids.get(bssid):
                    meta["ssid"] = scan.ssids[bssid]
                if rssi > meta["rssi_max"]:
                    meta["rssi_max"] = rssi

            # Route to active training cell or to live buffer.
            target = scan.cell_id or self.active_cell
            if target is not None and target in self.cells:
                scan.cell_id = target
                self.cells[target].scans.append(scan)
            else:
                self.live.append(scan)

    # --------------------------------------------------------------- snapshots

    def stable_bssids(self, min_seen: int = 3) -> list[str]:
        """BSSIDs seen at least `min_seen` times — used as feature axis."""
        with self._lock:
            return sorted(
                b for b, m in self.bssid_meta.items() if m["seen"] >= min_seen
            )

    def fingerprint_matrix(
        self, bssids: list[str] | None = None
    ) -> tuple[list[str], list[str], np.ndarray]:
        """Return (cell_ids, bssids, matrix[cell, bssid]) of mean RSSI."""
        with self._lock:
            if bssids is None:
                bssids = self.stable_bssids()
            cell_ids = sorted(self.cells.keys())
            if not bssids:
                return cell_ids, [], np.zeros((len(cell_ids), 0), dtype=np.float32)
            mat = np.stack([self.cells[c].fingerprint(bssids) for c in cell_ids])
            return cell_ids, bssids, mat

    def distinctness(self) -> dict[str, float]:
        """Per-cell separability score (mean L2-distance to neighbour cells)."""
        with self._lock:
            cell_ids, bssids, mat = self.fingerprint_matrix()
            if not bssids:
                return {cid: 0.0 for cid in cell_ids}
            scores: dict[str, float] = {}
            idx = {cid: i for i, cid in enumerate(cell_ids)}
            for cid, cell in self.cells.items():
                if cell.n_scans == 0:
                    scores[cid] = 0.0
                    continue
                me = mat[idx[cid]]
                dists = []
                for other_cid, other in self.cells.items():
                    if other_cid == cid or other.n_scans == 0:
                        continue
                    if abs(other.row - cell.row) + abs(other.col - cell.col) <= 2:
                        dists.append(float(np.linalg.norm(me - mat[idx[other_cid]])))
                scores[cid] = float(np.mean(dists)) if dists else 0.0
            return scores

    # ---------------------------------------------------------------- inference

    def infer(self) -> dict:
        """Return probability per cell given the live ring buffer."""
        with self._lock:
            cell_ids, bssids, mat = self.fingerprint_matrix()
            trained = [
                cid for cid in cell_ids if self.cells[cid].n_scans > 0
            ]
            if not bssids or not trained or not self.live:
                uniform = 1.0 / max(len(cell_ids), 1)
                return {
                    "probabilities": {cid: uniform for cid in cell_ids},
                    "best_cell": None,
                    "scans_used": len(self.live),
                }

            # Mean live RSSI vector over the recent window.
            live_rows = []
            for s in self.live:
                live_rows.append([s.aps.get(b, MISSING_RSSI) for b in bssids])
            live_vec = np.mean(live_rows, axis=0).astype(np.float32)

            # Distances over only the trained cells.
            idx = {cid: i for i, cid in enumerate(cell_ids)}
            dists = np.full(len(cell_ids), np.inf, dtype=np.float32)
            for cid in trained:
                dists[idx[cid]] = float(
                    np.linalg.norm(mat[idx[cid]] - live_vec)
                )

            # Softmax over negative distances (temperature tuned for ~20 cells).
            temp = 4.0
            logits = -dists / temp
            logits -= np.nanmax(logits[np.isfinite(logits)])
            probs = np.exp(logits)
            probs[~np.isfinite(probs)] = 0.0
            total = probs.sum()
            if total <= 0:
                uniform = 1.0 / len(cell_ids)
                return {
                    "probabilities": {cid: uniform for cid in cell_ids},
                    "best_cell": None,
                    "scans_used": len(self.live),
                }
            probs = probs / total

            best = cell_ids[int(np.argmax(probs))]
            return {
                "probabilities": {
                    cid: float(p) for cid, p in zip(cell_ids, probs)
                },
                "best_cell": best,
                "scans_used": len(self.live),
            }

    def status(self) -> dict:
        with self._lock:
            return {
                "rows": self.rows,
                "cols": self.cols,
                "active_cell": self.active_cell,
                "cells": [
                    {
                        "cell_id": c.cell_id,
                        "label": c.label,
                        "row": c.row,
                        "col": c.col,
                        "n_scans": c.n_scans,
                    }
                    for c in self.cells.values()
                ],
                "n_bssids_seen": len(self.bssid_meta),
                "n_bssids_stable": len(self.stable_bssids()),
                "live_buffer": len(self.live),
            }


def cell_id(row: int, col: int) -> str:
    return f"{row}-{col}"


def parse_cell_id(cid: str) -> tuple[int, int]:
    r, c = cid.split("-", 1)
    return int(r), int(c)
