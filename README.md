# WLAN-Tracking-Demo

Live-Demo zur Seminararbeit **T-05 WLAN Tracking** (Jan Müller, DHBW Mannheim).

Zwei eigenständige Demos im selben Server + Frontend:

1. **Fingerprinting** — aktiv, mit Mitwirkung des Ziels. Handy scannt
   WLAN-APs, Server lernt eine Indoor-Karte, eine zweite Person wird
   live lokalisiert. <http://localhost:8000>
2. **Probe-Sniffer** — passiv, ohne Zutun des Ziels. Ein ESP32 hört
   Probe-Requests aller Geräte im Raum mit; stärkeres Signal ≈ näher.
   <http://localhost:8000/sniffer>

---

## Was die Demo macht

1. **Training-Phase:** Du läufst mit einem Android-Handy durch den Raum.
   Pro Rasterzelle (z. B. Tischreihe × Platz) ~5 Sekunden stehen bleiben.
   Das Handy scannt durchgängig WLAN-APs (`SSID`, `BSSID`, `RSSI`)
   und sendet die Werte live an einen FastAPI-Server auf dem MacBook.
2. **Inferenz-Phase:** Eine zweite Person setzt sich irgendwo hin.
   Live-Scans werden gegen die Fingerprint-Map gematcht
   → Wahrscheinlichkeitswolke auf dem Beamer zeigt die geschätzte Zelle.
3. **Cleanup:** Alle Daten werden auf Tastendruck gelöscht (sichtbar im Terminal).

---

## Komponenten

| Pfad | Was |
|---|---|
| [server/](server/) | FastAPI-Backend (Scan-Ingest, Fingerprint-DB, kNN-Inferenz, Sniffer-State, WebSocket-Broadcast) |
| [frontend/](frontend/) | Dark-Mode-Dashboard: `/` (Fingerprinting) + `/sniffer` (Probe-Sniffer) |
| [scanner/](scanner/) | Termux-Skript fürs Handy, ESP32-Sketch + Serial-Bridge, Fake-Skripte für beide Demos |
| [docs/](docs/) | Runbooks pro Demo, Setup, Troubleshooting |

---

## Quickstart

```bash
# 1. Backend
cd server
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m wlandemo.app  # läuft auf http://0.0.0.0:8000
```

Frontend ist statisch und wird vom Server ausgeliefert: <http://localhost:8000>

```bash
# 2. Android-Scanner (Termux)
# Auf dem Handy: Termux + Termux:API installieren
pkg install termux-api jq curl
# Datei scanner/phone_scanner.sh auf das Handy kopieren (z. B. via scp/Termux-Storage)
SERVER=http://<mac-ip>:8000 bash phone_scanner.sh
```

Oder ohne Handy für den Trockenlauf:

```bash
# 3. Fake-Scanner (simuliert ein Handy für Smoke-Test)
cd scanner
python3 fake_scanner.py --server http://localhost:8000
```

Vollständiges Demo-Runbook: [docs/RUNBOOK.md](docs/RUNBOOK.md)

---

## Quickstart · Probe-Sniffer-Demo

```bash
# 1. Server läuft schon (siehe oben). Browser auf:
#    http://localhost:8000/sniffer

# 2a. Mit echtem ESP32:
#     - scanner/esp32_sniffer/esp32_sniffer.ino auf den ESP32 flashen
#       (Arduino IDE + esp32-Board-Support, Details im Sniffer-Runbook)
#     - dann auf dem Mac:
pip install pyserial   # einmalig, im server/.venv
python3 scanner/esp32_bridge.py

# 2b. Ohne ESP32 (Smoke-Test):
python3 scanner/fake_probe_sniffer.py --server http://localhost:8000 --devices 12
```

Vollständiges Sniffer-Runbook: [docs/SNIFFER_RUNBOOK.md](docs/SNIFFER_RUNBOOK.md)

---

## Hardware

- 1× MacBook (Server + Beamer-Ausgang)
- 1× Android-Handy mit Termux (Scanner für Fingerprinting-Demo)
- 1× ESP32-Devboard (Sniffer für Probe-Sniffer-Demo, ~10 €)
- *Optional:* 2. MacBook als zusätzliche Anzeige / Backup

---

## Akademischer Kontext

Diese Demo belegt **Kapitel 3.1** (Gerätebasiertes Tracking) und
**Kapitel 4** (Privatsphäre) der Seminararbeit. Das Verfahren ist
identisch mit dem, was kommerzielle Indoor-Positioning-Systeme
(Cisco DNA Spaces, Aruba ALE, Google Indoor Maps) im Produktivbetrieb
einsetzen — nur in Hörsaal-Maßstab.

**Datenschutz:** Alle Daten werden lokal verarbeitet, niemals geschrieben,
und am Demo-Ende sichtbar im Terminal gelöscht.

## Lizenz

MIT (siehe LICENSE im Hauptrepo).
