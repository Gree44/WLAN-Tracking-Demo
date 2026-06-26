"""ESP32 → demo-server bridge.

Reads JSON-lines from the ESP32's serial port and forwards them in batches
to /api/probe/batch. The ESP32 sketch is in scanner/esp32_sniffer/.

Usage:
    pip install pyserial
    python3 esp32_bridge.py --port /dev/cu.usbserial-XXXX --server http://localhost:8000

Find the port:
    ls /dev/cu.usbserial-* /dev/cu.SLAB_USBtoUART* /dev/cu.wchusbserial*
    # or, on Linux:
    ls /dev/ttyUSB* /dev/ttyACM*

If you don't pass --port, the bridge tries to autodetect a single ESP-looking
device. Set --batch-interval to tune the POST cadence (default 0.5s).

The bridge is intentionally dumb: parse → buffer → POST. All state, smoothing,
and ranking happen on the server.
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
import time
import urllib.error
import urllib.request

try:
    import serial  # type: ignore
except ImportError:
    print("error: pyserial not installed. run: pip install pyserial", file=sys.stderr)
    raise SystemExit(1)


PORT_GLOBS = [
    "/dev/cu.usbserial-*",        # FTDI / CP210x on macOS
    "/dev/cu.SLAB_USBtoUART*",    # CP210x on macOS (legacy driver)
    "/dev/cu.wchusbserial*",      # WCH CH340 on macOS
    "/dev/cu.usbmodem*",          # native USB-CDC (ESP32-S2/S3 boot)
    "/dev/ttyUSB*",               # Linux FTDI/CP210x
    "/dev/ttyACM*",               # Linux native USB-CDC
]


def autodetect_port() -> str | None:
    for pattern in PORT_GLOBS:
        hits = sorted(glob.glob(pattern))
        if hits:
            return hits[0]
    return None


def post(url: str, payload: dict) -> int:
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=2.0) as r:
            return r.status
    except urllib.error.URLError as e:
        return -1


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--port", help="serial port (autodetected if omitted)")
    p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--server", default="http://localhost:8000")
    p.add_argument("--batch-interval", type=float, default=0.5,
                   help="seconds between POST batches")
    p.add_argument("--max-batch", type=int, default=200,
                   help="flush early if this many frames buffered")
    p.add_argument("--quiet", action="store_true",
                   help="don't echo each batch to stdout")
    args = p.parse_args()

    port = args.port or autodetect_port()
    if not port:
        print("error: no ESP32-looking serial port found.", file=sys.stderr)
        print("       checked:", ", ".join(PORT_GLOBS), file=sys.stderr)
        print("       pass --port /dev/cu.xxx explicitly.", file=sys.stderr)
        raise SystemExit(2)

    print(f"▶ esp32 bridge")
    print(f"  serial: {port} @ {args.baud}")
    print(f"  server: {args.server}")
    print(f"  batch every {args.batch_interval}s (or {args.max_batch} frames)")

    try:
        ser = serial.Serial(port, args.baud, timeout=0.2)
    except serial.SerialException as e:
        print(f"error: cannot open {port}: {e}", file=sys.stderr)
        raise SystemExit(3)

    buf: list[dict] = []
    last_post = time.time()
    n_total = 0
    n_dropped = 0

    while True:
        try:
            line = ser.readline()
        except serial.SerialException as e:
            print(f"\n! serial error: {e}; reconnecting in 2 s", file=sys.stderr)
            time.sleep(2.0)
            try:
                ser.close()
            except Exception:
                pass
            try:
                ser = serial.Serial(port, args.baud, timeout=0.2)
            except serial.SerialException:
                continue
            continue

        if line:
            # Sketch outputs ASCII JSON; strip and skip comments/empty.
            try:
                text = line.decode("utf-8", errors="replace").strip()
            except Exception:
                text = ""
            if text and text.startswith("{"):
                try:
                    frame = json.loads(text)
                    # ESP fields → server fields. We drop "ch" and "t"
                    # (server doesn't need them; could add as metadata later).
                    buf.append({
                        "mac": frame["mac"],
                        "rssi": float(frame["rssi"]),
                        "ssid": frame.get("ssid") or None,
                    })
                except (json.JSONDecodeError, KeyError, ValueError):
                    n_dropped += 1

        now = time.time()
        should_flush = (
            buf and (now - last_post >= args.batch_interval
                     or len(buf) >= args.max_batch)
        )
        if should_flush:
            code = post(args.server + "/api/probe/batch", {"frames": buf})
            n_total += len(buf)
            if not args.quiet:
                print(f"\r  sent {len(buf):3d} frames → {code}  "
                      f"(total {n_total}, dropped {n_dropped})    ",
                      end="", flush=True)
            buf.clear()
            last_post = now


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n■ stopped")
