# Demo-Runbook

Schritt-für-Schritt für den Vortrag.

## Vorbereitung am Vortag (~30 min)

### 1. Server-Mac startklar machen

```bash
cd WLAN-Tracking-Demo/server
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m wlandemo.app
```

Server hört auf `http://0.0.0.0:8000`. Im Browser öffnen → Dashboard erscheint dunkel.

### 2. MAC-IP für das Handy

```bash
ipconfig getifaddr en0   # WLAN
# oder
ipconfig getifaddr en1   # zweite Schnittstelle
```

Ergebnis notieren, z. B. `192.168.178.42`.

### 3. Android vorbereiten

Auf dem Handy:

1. **Termux** + **Termux:API** installieren (beide vom F-Droid Store, nicht Play Store — die Play-Store-Versionen sind veraltet).
2. Termux öffnen:
   ```bash
   pkg update
   pkg install -y termux-api jq curl
   termux-setup-storage
   ```
3. **Permissions:** Android-Settings → Apps → Termux:API → Berechtigungen → **Standort erlauben** (sonst leere Scan-Ergebnisse).
4. Scanner-Skript aufs Handy bringen (eine von drei Methoden):
   - `scp` vom Mac aus auf das Handy (Termux öffnet `sshd` mit `pkg install openssh && sshd`)
   - Per Cloud (Drive, Nextcloud) auf das Handy laden
   - Skript per Copy-Paste in Termux eintippen (`nano phone_scanner.sh`, einfügen, speichern)

### 4. Verbindungstest

Mac und Handy müssen im **gleichen WLAN** sein (oder Mac-Hotspot, falls das Uni-WLAN Client-Isolation hat).

Auf dem Handy in Termux:
```bash
SERVER=http://192.168.178.42:8000 bash phone_scanner.sh
```

Im Dashboard auf dem Mac sollte links unten der Live-Puffer hochzählen und APs auftauchen.

### 5. Map vorab aufnehmen (Hybrid-Strategie)

Im leeren Hörsaal mit dem Handy durchlaufen:

1. Im Dashboard Raster setzen — typischerweise 4 Reihen × 5 Plätze.
2. Auf Zelle (R1 P1) klicken → wird blau hinterlegt → 5 s stehen bleiben.
3. Auf Zelle (R1 P2) klicken → 5 s stehen bleiben.
4. … alle 20 Zellen durchgehen, ca. **100 Sekunden**.
5. **Esc** drücken oder auf die aktive Zelle erneut klicken, um zu stoppen.

Map ist jetzt im RAM. Server **nicht beenden** bis zur Demo, sonst ist die Map weg. Tipp: Mac an Stromnetz, Energiesparmodus aus.

## Während des Vortrags (~5 min)

### Setup direkt vor der Demo

1. Mac am Beamer, Browser auf <http://localhost:8000> im Vollbild (Cmd-Ctrl-F).
2. Handy entsperren, Termux öffnen, `bash phone_scanner.sh` starten.
3. **Esc** drücken im Dashboard, damit keine Zelle aktiv ist → Live-Modus.

### Drehbuch

**Phase 1 — Vorhang auf (~30 s)**

> *„Was ihr seht, ist ein Dashboard, das passiv WLAN-Signale aus diesem Raum aufzeichnet. Rechts oben: die Karte. Mitte: wie eindeutig jede Sitzposition unterscheidbar ist. Unten: die Heatmap jedes Access Points, sortiert nach Signalstärke."*

**Phase 2 — Wie ist das entstanden? (~60 s)**

Optional: Reset drücken, neu vor Publikum aufnehmen — aber im vollen Hörsaal driftet die Map. Sicherer: die Vorabend-Map zeigen.

> *„Ich bin gestern einmal mit diesem Handy in 100 Sekunden durch den leeren Raum gelaufen. In jeder Tischreihe kurz stehen bleiben, mit dem Dashboard markieren, weiter. Mehr ist nicht passiert. Keine AP-Positionen kalibriert, kein Grundriss eingegeben — das System weiß nur: ich war in Zelle (1,1), dann in Zelle (1,2)."*

Auf eine AP-Heatmap zeigen mit klarem Gradient:

> *„Hier sieht man, wie ein Access Point — wahrscheinlich der an der Decke vorne rechts — den Raum ausleuchtet. Ein anderer AP zeigt einen anderen Gradient. Aus 10 solcher Gradienten zusammen ist jeder Platz im Raum eindeutig fingerprint-fähig."*

**Phase 3 — Live-Lokalisierung (~90 s)**

Volunteer aus dem Publikum holen, Handy übergeben:

> *„Geh bitte irgendwo hin und setz dich. Ich gucke nicht hin."*

Während die Person sich setzt, Wahrscheinlichkeits-Heatmap auf großer Anzeige beobachten — sie sollte sich auf eine Zelle konzentrieren.

> *„Reihe 3, Platz 4. Stimmt das?"*

Falls daneben: Reihen-Granularität betonen (*„zumindest die richtige Reihe"*) — robust gegen Publikums-Drift.

**Phase 4 — Pointe (~45 s)**

> *„Was ihr gerade gesehen habt: Ein voll funktionsfähiges Indoor-Tracking-System, das mit einem Handy in 100 Sekunden Trainingszeit entstanden ist. Genau dieser Algorithmus, exakt dieselbe Mathematik, läuft kommerziell bei Cisco DNA Spaces, Aruba Location Services, Apple Indoor Maps und Google Indoor Positioning. Nur größer skaliert — Flughäfen, Einkaufszentren, Krankenhäuser. Und ihr habt nichts installiert, nichts angeklickt, nichts unterschrieben."*

**Phase 5 — Cleanup (~15 s)**

Im Dashboard auf **Alles löschen** klicken — Heatmaps werden leer.

> *„Wie versprochen: alle Daten waren nur im RAM, jetzt sind sie weg."*

Optional: Im Terminal sichtbar `Ctrl-C` auf den Server → harte Bestätigung.

## Troubleshooting

| Symptom | Ursache | Fix |
|---|---|---|
| Handy sendet, aber Server zeigt keine BSSIDs | Standortberechtigung fehlt | Settings → Termux:API → Standort erlauben |
| Verbindung scheitert | Mac & Phone in unterschiedlichen WLANs | Mac-Hotspot, oder beide in Eduroam |
| Map sieht „matschig" aus | zu wenige Scans pro Zelle | mehr Zeit pro Zelle (10 s statt 5 s) |
| Inferenz springt wild | starke Publikumsänderung | auf Reihen-Granularität argumentieren; oder am Demo-Tag schnell nachkalibrieren |
| Frontend lädt nicht | Plotly-CDN blockiert im Uni-WLAN | Mac-Hotspot nutzen, dann hat Mac eigenes Internet |
| Cmd-Ctrl-F geht nicht ins Vollbild | Browser ohne Berechtigung | F11 in Chrome/Edge, oder Browser via View-Menü |

## Fallback: nur Mac, kein Handy

Falls das Handy versagt — `scanner/fake_scanner.py --server http://localhost:8000 --auto-walk` startet eine vollautomatische Demo. Funktional dasselbe Bild, aber halt eine Simulation. Sag es dem Publikum ehrlich.
