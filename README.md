# WLAN-Tracking-Demo

Live-Demo zur Seminararbeit **T-05 WLAN Tracking** (Jan Müller, DHBW Mannheim).

Zeigt in <5 Minuten, wie aus rein passiv beobachteten WLAN-Signalen
eine **Indoor-Lokalisierungs-Karte** entsteht — ohne Vorwissen über
AP-Standorte, ohne Grundriss-Daten, ohne Spezialhardware.

Methode: **RSSI-Fingerprinting** mit Tischreihen-Raster.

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
| [server/](server/) | FastAPI-Backend (Scan-Ingest, Fingerprint-DB, kNN-Inferenz, WebSocket-Broadcast) |
| [frontend/](frontend/) | Dark-Mode-Dashboard mit Plotly: Live-Heatmaps, Eindeutigkeits-Karte, Inferenz-Wolke |
| [scanner/](scanner/) | Termux-Skript für Android (sendet WLAN-Scans an Server) + Fake-Scanner für Tests |
| [docs/](docs/) | Demo-Drehbuch, Setup-Schritte, Troubleshooting |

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

## Hardware

- 1× MacBook (Server + Beamer-Ausgang)
- 1× Android-Handy mit Termux (Scanner)
- *Optional:* 2. MacBook als zusätzliche Anzeige / Backup-Sniffer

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
