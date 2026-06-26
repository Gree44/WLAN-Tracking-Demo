"""Fake probe sniffer — simulates a room full of phones for the demo.

Useful for working on the frontend without an ESP32. Spawns ~10 virtual
devices at varying distances; the distance random-walks a bit so the
ranking and bar widths visibly shift over time.

    python fake_probe_sniffer.py --server http://localhost:8000

Same payload as the real ESP32 bridge → identical /api/probe/batch path.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

# Path-loss model for the simulation. We pretend each device transmits at
# the same baseline so a closer phone has stronger RSSI. Numbers chosen to
# match what a phone radio looks like indoors.
TX_AT_1M = -38.0      # dBm at 1 m (typical for a phone probe)
PATH_LOSS_N = 2.4     # exponent, indoors


@dataclass
class FakeDevice:
    mac: str
    # ssids the phone "remembers" (often broadcast in probes, but modern
    # phones rarely include them — keep mostly empty to be realistic).
    ssids: list[str] = field(default_factory=list)
    # Current distance in metres + random-walk velocity.
    distance: float = 5.0
    velocity: float = 0.0
    # Probe burst pattern — phones don't probe at a constant rate, they
    # come in bursts of 3-4 frames every few seconds when awake.
    next_burst_at: float = 0.0
    burst_remaining: int = 0


def random_mac() -> str:
    """Locally-administered, unicast MAC (the kind a randomising phone uses)."""
    first = (random.randint(0, 0xFE) & 0xFE) | 0x02
    rest = [random.randint(0, 0xFF) for _ in range(5)]
    return ":".join(f"{b:02x}" for b in [first, *rest])


def make_devices(n: int) -> list[FakeDevice]:
    sample_ssids = [
        "eduroam", "DHBW-Verwaltung", "FRITZ!Box 7530", "Telekom_FON",
        "iPhone Jan", "Vodafone Hotspot", "AndroidAP_5G",
    ]
    devs: list[FakeDevice] = []
    for i in range(n):
        ssids = []
        # ~30 % of phones leak an SSID, the rest probe blank.
        if random.random() < 0.3:
            ssids = random.sample(sample_ssids, k=random.randint(1, 2))
        devs.append(
            FakeDevice(
                mac=random_mac(),
                ssids=ssids,
                distance=random.uniform(0.8, 15.0),
                velocity=random.uniform(-0.3, 0.3),
            )
        )
    return devs


def rssi_at(distance: float) -> float:
    d = max(distance, 0.3)
    return TX_AT_1M - 10.0 * PATH_LOSS_N * math.log10(d) + random.gauss(0, 1.8)


def step_devices(devs: list[FakeDevice], dt: float, now: float) -> list[dict]:
    """Random-walk each device + emit any probe frames this tick."""
    out: list[dict] = []
    for d in devs:
        # tiny acceleration noise → slow drift
        d.velocity += random.gauss(0, 0.15) * dt
        d.velocity = max(-0.6, min(0.6, d.velocity))
        d.distance = max(0.4, min(20.0, d.distance + d.velocity * dt))

        # Bursty probing: when not in a burst, wait 2-6s for the next.
        if d.burst_remaining == 0 and now >= d.next_burst_at:
            d.burst_remaining = random.randint(2, 5)
            d.next_burst_at = now + random.uniform(2.0, 6.0)
        if d.burst_remaining > 0 and random.random() < 0.5 * dt * 30:
            d.burst_remaining -= 1
            out.append({
                "mac": d.mac,
                "rssi": rssi_at(d.distance),
                "ts": now,
                "ssid": random.choice(d.ssids) if d.ssids and random.random() < 0.5 else None,
            })
    return out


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


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--server", default="http://localhost:8000")
    p.add_argument("--devices", type=int, default=10)
    p.add_argument("--interval", type=float, default=0.5,
                   help="seconds between POST batches")
    args = p.parse_args()

    devs = make_devices(args.devices)
    print(f"▶ fake probe sniffer → {args.server}")
    print(f"  {len(devs)} virtual devices, batch every {args.interval}s")
    for d in devs[:5]:
        print(f"    {d.mac}  d≈{d.distance:.1f} m  ssids={d.ssids}")
    if len(devs) > 5:
        print(f"    … and {len(devs) - 5} more")

    last_tick = time.time()
    pending: list[dict] = []
    while True:
        now = time.time()
        dt = now - last_tick
        last_tick = now
        pending.extend(step_devices(devs, dt, now))
        if pending and (now % args.interval) < 0.05 or len(pending) >= 25:
            code = post(args.server + "/api/probe/batch", {"frames": pending})
            print(f"\r  sent {len(pending):3d} frames → {code}  "
                  f"({sum(1 for _ in devs)} devs)   ", end="", flush=True)
            pending = []
        time.sleep(0.05)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n■ stopped")
