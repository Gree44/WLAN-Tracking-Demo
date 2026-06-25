#!/data/data/com.termux/files/usr/bin/bash
# WLAN-Tracking demo — Android scanner.
#
# Usage on the phone (in Termux):
#   pkg install -y termux-api jq curl
#   SERVER=http://192.168.x.y:8000 bash phone_scanner.sh
#
# Required app permission: Termux:API → grant Location access (Wi-Fi scans
# need it on Android 9+). Wi-Fi must be on. Mobile data is fine alongside.
#
# Each loop iteration:
#   1. termux-wifi-scaninfo → JSON list of visible APs
#   2. convert to the {aps:[{bssid,rssi,ssid}, …]} schema the server wants
#   3. POST to $SERVER/api/scan
#
# The server decides whether the scan goes to a training cell or to the
# live-inference buffer (set the active cell from the frontend / over HTTP).
set -euo pipefail

SERVER="${SERVER:-http://localhost:8000}"
INTERVAL="${INTERVAL:-1.0}"   # seconds between scans

# Sanity checks ----------------------------------------------------------------
command -v termux-wifi-scaninfo >/dev/null \
  || { echo "missing termux-wifi-scaninfo. run: pkg install termux-api"; exit 1; }
command -v jq >/dev/null \
  || { echo "missing jq. run: pkg install jq"; exit 1; }
command -v curl >/dev/null \
  || { echo "missing curl. run: pkg install curl"; exit 1; }

echo "▶ scanner started"
echo "  target server: $SERVER"
echo "  interval:      ${INTERVAL}s"
echo "  hit Ctrl+C to stop"

# trap to leave the line clean on Ctrl+C
trap 'echo; echo "■ scanner stopped"; exit 0' INT TERM

while true; do
  raw="$(termux-wifi-scaninfo 2>/dev/null || true)"
  if [ -z "$raw" ] || [ "$(echo "$raw" | jq 'length' 2>/dev/null || echo 0)" -eq 0 ]; then
    echo -ne "\r⚠ no scan results (Location / Wi-Fi off?)            "
    sleep "$INTERVAL"
    continue
  fi

  # termux-wifi-scaninfo returns fields:
  #   bssid, ssid, rssi, frequency_mhz, channel_bandwidth_mhz, timestamp
  body="$(echo "$raw" | jq '{
    ts: (now),
    aps: [
      .[] | {
        bssid: (.bssid // ""),
        rssi: (.rssi // -100),
        ssid: (.ssid // "")
      } | select(.bssid != "")
    ]
  }')"

  n="$(echo "$body" | jq '.aps | length')"
  http_code="$(curl -s -o /tmp/scanresp -w '%{http_code}' \
      -H 'Content-Type: application/json' \
      -X POST --data "$body" \
      "$SERVER/api/scan" || echo 000)"
  echo -ne "\r✓ ${n} APs → ${http_code}    "

  sleep "$INTERVAL"
done
