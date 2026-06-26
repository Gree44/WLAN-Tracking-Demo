"""In-memory state for the passive probe-request sniffer demo.

One sniffer = one antenna = one RSSI per heard device. No room layout,
no fingerprinting math. Stronger signal ≈ closer; that's the whole story.

Lives next to RadioMap (state.py) but doesn't share state. Both can run
in the same FastAPI app side-by-side.
"""
from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass, field
from threading import RLock

# How many recent RSSI samples we keep per device for the sparkline.
RSSI_WINDOW = 60

# EWMA factor for the smoothed RSSI (alpha=0.3 → ~3 samples worth of memory).
EWMA_ALPHA = 0.3

# Devices we haven't heard from in this many seconds get dropped.
STALE_AFTER_S = 30.0

# Default path-loss exponent for the calibrated distance estimate.
# 2.0 = free space, 3-4 = indoors with walls. 2.5 is a fair middle.
DEFAULT_PATH_LOSS_N = 2.5

# Bucket thresholds (dBm) used when no calibration is set.
# Empirical-ish for a phone within a small lecture room.
BUCKETS = [
    (-45.0, "sehr nah"),
    (-60.0, "nah"),
    (-72.0, "mittel"),
    (-82.0, "fern"),
    (-200.0, "sehr fern"),
]


@dataclass
class Device:
    mac: str
    first_seen: float
    last_seen: float
    rssi_smoothed: float
    n_frames: int = 0
    rssi_recent: deque = field(default_factory=lambda: deque(maxlen=RSSI_WINDOW))
    ssids: set[str] = field(default_factory=set)
    calibrated_rssi_1m: float | None = None  # dBm at 1 m, set by /calibrate
    pinned: bool = False


def _bucket_for(rssi: float) -> str:
    for threshold, label in BUCKETS:
        if rssi >= threshold:
            return label
    return BUCKETS[-1][1]


def _distance_estimate(rssi: float, rssi_1m: float, n: float = DEFAULT_PATH_LOSS_N) -> float:
    """Log-distance path loss inversion.

    rssi = rssi_1m - 10 * n * log10(d)   →   d = 10 ^ ((rssi_1m - rssi) / (10n))

    Clamped to [0.1, 100] m so weird inputs don't blow up the UI.
    """
    if n <= 0:
        return float("nan")
    exp = (rssi_1m - rssi) / (10.0 * n)
    d = math.pow(10.0, exp)
    return max(0.1, min(d, 100.0))


class SnifferState:
    """Thread-safe registry of recently-heard devices."""

    def __init__(self) -> None:
        self._lock = RLock()
        self.devices: dict[str, Device] = {}
        self.started_at: float = time.time()
        # Rolling frame-rate counter: list of timestamps for last few seconds.
        self._frame_ts: deque = deque(maxlen=500)
        # Cumulative count across all device evictions (just for stats).
        self.total_frames: int = 0
        self.total_devices_ever: int = 0

    # ------------------------------------------------------------------ ingest

    def ingest_probe(
        self,
        mac: str,
        rssi: float,
        ts: float | None = None,
        ssid: str | None = None,
    ) -> None:
        mac = mac.lower()
        now = ts if ts is not None else time.time()
        with self._lock:
            dev = self.devices.get(mac)
            if dev is None:
                dev = Device(
                    mac=mac,
                    first_seen=now,
                    last_seen=now,
                    rssi_smoothed=float(rssi),
                )
                self.devices[mac] = dev
                self.total_devices_ever += 1
            dev.last_seen = now
            dev.n_frames += 1
            dev.rssi_recent.append((now, float(rssi)))
            # EWMA — but on first frame, just take the raw value.
            if dev.n_frames == 1:
                dev.rssi_smoothed = float(rssi)
            else:
                dev.rssi_smoothed = (
                    EWMA_ALPHA * float(rssi) + (1.0 - EWMA_ALPHA) * dev.rssi_smoothed
                )
            if ssid:
                dev.ssids.add(ssid)
            self._frame_ts.append(now)
            self.total_frames += 1

    def ingest_batch(self, frames: list[dict]) -> int:
        """Convenience for the tshark-batched POST path. Returns count."""
        n = 0
        for f in frames:
            mac = f.get("mac")
            rssi = f.get("rssi")
            if mac is None or rssi is None:
                continue
            try:
                self.ingest_probe(
                    mac=str(mac),
                    rssi=float(rssi),
                    ts=float(f["ts"]) if f.get("ts") else None,
                    ssid=str(f["ssid"]) if f.get("ssid") else None,
                )
                n += 1
            except (TypeError, ValueError):
                continue
        return n

    # ------------------------------------------------------------------ admin

    def reset(self) -> None:
        with self._lock:
            self.devices.clear()
            self._frame_ts.clear()
            self.total_frames = 0
            self.total_devices_ever = 0
            self.started_at = time.time()

    def calibrate(self, mac: str, rssi_at_1m: float | None = None) -> bool:
        """Set the 1 m baseline for a device. If rssi_at_1m is None we take
        the current smoothed RSSI (operator stands at 1 m, presses button)."""
        mac = mac.lower()
        with self._lock:
            dev = self.devices.get(mac)
            if dev is None:
                return False
            dev.calibrated_rssi_1m = (
                float(rssi_at_1m) if rssi_at_1m is not None else dev.rssi_smoothed
            )
            return True

    def pin(self, mac: str, pinned: bool) -> bool:
        mac = mac.lower()
        with self._lock:
            dev = self.devices.get(mac)
            if dev is None:
                return False
            dev.pinned = bool(pinned)
            return True

    def prune_stale(self, max_age_s: float = STALE_AFTER_S) -> int:
        cutoff = time.time() - max_age_s
        with self._lock:
            dead = [m for m, d in self.devices.items() if d.last_seen < cutoff and not d.pinned]
            for m in dead:
                del self.devices[m]
            return len(dead)

    # --------------------------------------------------------------- snapshot

    def _frame_rate(self) -> float:
        """Frames per second over the last ~3 seconds."""
        if not self._frame_ts:
            return 0.0
        now = time.time()
        recent = [t for t in self._frame_ts if t >= now - 3.0]
        if len(recent) < 2:
            return 0.0
        span = max(recent[-1] - recent[0], 1e-3)
        return (len(recent) - 1) / span

    def snapshot(self) -> dict:
        with self._lock:
            now = time.time()
            devs_out = []
            for dev in self.devices.values():
                sparkline = [round(r, 1) for _, r in dev.rssi_recent]
                entry = {
                    "mac": dev.mac,
                    "rssi": round(dev.rssi_smoothed, 1),
                    "rssi_recent": sparkline,
                    "first_seen": dev.first_seen,
                    "last_seen": dev.last_seen,
                    "age_s": round(now - dev.last_seen, 1),
                    "n_frames": dev.n_frames,
                    "ssids": sorted(dev.ssids),
                    "pinned": dev.pinned,
                    "bucket": _bucket_for(dev.rssi_smoothed),
                    "calibrated_rssi_1m": dev.calibrated_rssi_1m,
                    "distance_m": (
                        round(
                            _distance_estimate(dev.rssi_smoothed, dev.calibrated_rssi_1m),
                            2,
                        )
                        if dev.calibrated_rssi_1m is not None
                        else None
                    ),
                }
                devs_out.append(entry)
            # Strongest first — that's the natural reading order for the demo.
            devs_out.sort(key=lambda d: -d["rssi"])
            return {
                "type": "sniffer-snapshot",
                "ts": now,
                "stats": {
                    "n_devices_now": len(self.devices),
                    "n_devices_ever": self.total_devices_ever,
                    "n_frames_total": self.total_frames,
                    "fps": round(self._frame_rate(), 1),
                    "started_at": self.started_at,
                    "uptime_s": round(now - self.started_at, 1),
                },
                "devices": devs_out,
            }
