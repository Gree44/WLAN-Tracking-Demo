# Sniffer-Demo · Runbook

Die zweite, „gruseligere" Demo neben dem RSSI-Fingerprinting:
**Passives Mithören** von WLAN-Probe-Requests aus dem Raum.
Ohne App, ohne Mitwirkung des Ziels, ohne WLAN-Verbindung.

Story der Demo (~3 Minuten):
1. Geräteliste füllt sich nach wenigen Sekunden auf 10–40 Phones.
2. Eigenes Handy pinnen, einmal auf 1 m kalibrieren.
3. Vom Beamer weglaufen und zurück → der Balken pulsiert sichtbar.
4. Hinweis auf MAC-Randomisierung & Kapitel 4 der Seminararbeit.
5. Reset-Button → alles weg.

---

## Hardware

- **MacBook** (Demo-Rechner, fährt Server + Browser)
- **ESP32-DevKit** (z. B. ESP32-WROOM, ESP32-S3, Wemos D1 Mini ESP32 — egal welcher Chip aus der ESP32-Familie, der Sketch läuft auf allen)
- **USB-Kabel** zum Verbinden (USB-A↔Micro-USB oder USB-A↔USB-C, je nach Board)

Keine zusätzliche WLAN-Karte. Keine Treiber. Kein `sudo`. Das MacBook bleibt während der Demo normal im WLAN.

---

## Einmalige Vorbereitung

### 1. Arduino-IDE installieren + ESP32-Board-Support

1. Arduino IDE 2.x runterladen: <https://www.arduino.cc/en/software>
2. Öffnen → **Arduino → Settings…** → bei „Zusätzliche Boardverwalter-URLs":
   ```
   https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json
   ```
3. **Tools → Board → Boards Manager** → „esp32" suchen → „esp32 by Espressif Systems" installieren.

### 2. Sketch flashen

1. ESP32 per USB anstecken.
2. Sketch öffnen: `scanner/esp32_sniffer/esp32_sniffer.ino`
3. **Tools → Board** → passenden Eintrag wählen:
   - ESP32-DevKit / WROOM → „ESP32 Dev Module"
   - ESP32-S3 → „ESP32S3 Dev Module" + `Tools → USB CDC On Boot: Enabled`
   - ESP32-S2 → analog „ESP32S2 Dev Module" + CDC on Boot
   - ESP32-C3 → „ESP32C3 Dev Module"
4. **Tools → Port** → den neu auftauchenden Port wählen (auf macOS meist `/dev/cu.usbserial-*`, `/dev/cu.wchusbserial*` oder `/dev/cu.usbmodem*`).
5. **Sketch → Upload** klicken. Bei einigen Boards muss man die `BOOT`-Taste während des Uploads gedrückt halten.
6. **Tools → Serial Monitor** öffnen, Baudrate `921600`. Es sollten innerhalb von Sekunden Zeilen wie
   ```
   {"mac":"aa:bb:cc:dd:ee:ff","rssi":-58,"ch":6,"ssid":"eduroam","t":12345}
   ```
   erscheinen. Wenn ja: Hardware-Teil fertig. Serial Monitor schließen — sonst blockiert er den Port.

### 3. Python-Bridge vorbereiten

In das bestehende Projekt-`venv` (das schon `fastapi` etc. hat) `pyserial` installieren:

```bash
cd WLAN-Tracking-Demo/server
source .venv/bin/activate
pip install pyserial
```

---

## Am Demo-Tag (~3 min Vorbereitung)

### 1. Server starten

```bash
cd WLAN-Tracking-Demo/server
source .venv/bin/activate
python -m wlandemo.app
```

### 2. Browser öffnen

<http://localhost:8000/sniffer>

Oben rechts steht zum Cross-Linken auch ein `→ Fingerprinting-Modus`-Knopf.

### 3. ESP32 anschließen + Bridge starten

```bash
cd WLAN-Tracking-Demo
python3 scanner/esp32_bridge.py
```

Die Bridge erkennt den Port meist von alleine. Falls nicht, explizit:

```bash
python3 scanner/esp32_bridge.py --port /dev/cu.usbserial-XXXX
```

Innerhalb von ~5 s müssen die ersten Geräte im Browser auftauchen.

---

## Drehbuch (3 min)

| min | Aktion | Was sagen |
|---|---|---|
| 0:00 | ESP32 + Bridge starten | „Das hier ist ein 8-Euro-Chip. Mehr brauche ich nicht." |
| 0:15 | Liste füllt sich | „Jedes WLAN-fähige Gerät im Raum schickt Probe Requests in die Luft, um nach bekannten Netzen zu suchen — auch wenn es mit keinem Netz verbunden ist." |
| 0:45 | Auf eigenes Handy zeigen, MAC pinnen, 1 m vom ESP32 entfernt „Hier kalibrieren" drücken | „Das hier ist mein Handy. Jetzt weiß der Sniffer, wie laut es auf 1 Meter Abstand ist." |
| 1:15 | Ein paar Schritte vom ESP32 weggehen | „Der Balken schrumpft." — Distanz in Metern beobachten |
| 1:45 | Wieder zurück | „Nah." |
| 2:00 | Auf die Liste zeigen: „Sehen Sie, da gibt es ein Gerät, das nach 'eduroam' sucht — das wurde irgendwann hier auf dem Campus mal eingeloggt." | (falls SSID-IE da ist) |
| 2:20 | Stichwort MAC-Randomisierung | „iOS 14+ und Android 10+ randomisieren die MAC. Deshalb sehen Sie viele MACs, die alle paar Minuten wechseln. Die Industrie umgeht das mit Fingerprints aus Information-Elements — wir machen das hier nicht." |
| 2:50 | „Alles löschen" drücken | „Alle Daten waren nur im RAM. Jetzt — weg." |

---

## Was die Demo *nicht* zeigt (für die Reflexion in der Seminararbeit)

- **Nicht** Raum-Lokalisierung. Ein Sniffer = ein RSSI = 1D-Distanz. Für 2D bräuchte man drei Sniffer und TDoA-/RSSI-Trilateration.
- **Nicht** Langzeit-Tracking randomisierter Phones. Das ist genau der nächste Schritt, den große Anbieter (Cisco, Aruba) durch IE-Fingerprinting machen, und der Punkt, an dem das DSGVO-relevant wird.
- **Nicht** Deauth/aktive Frames. Wir hören nur Broadcast-Probes mit. Das verändert das Funkfeld nicht und ist rechtlich unbedenklicher als Mitschneiden verschlüsselter Inhalte.

---

## Troubleshooting

| Problem | Ursache / Fix |
|---|---|
| Bridge findet keinen Port | `ls /dev/cu.*` — der ESP32 muss als `usbserial-*`, `wchusbserial*` oder `usbmodem*` auftauchen. Sonst USB-Kabel tauschen (manche sind „Charge-only"). |
| Bridge öffnet Port, aber keine Frames | Serial Monitor in der Arduino-IDE noch offen? Schließen. |
| Liste bleibt leer | ESP32 hängt evtl. im Boot. Reset drücken. Bridge zeigt sonst `total 0`. |
| „permission denied" auf Linux beim Port-Öffnen | User in `dialout`-Gruppe? `sudo usermod -aG dialout $USER`, einmal ab- und anmelden. |
| Server-Tab zeigt „getrennt" | Server neu starten. WebSocket reconnected sich danach automatisch. |
| Balken bewegt sich kaum | Phones probe-en nur, wenn Display an oder kurz danach. Screen kurz tippen reicht. |
| Distanz-Schätzung ist Quatsch | Path-Loss-Exponent 2.5 ist Hörsaal-typisch; in Reflexionsumgebungen ±50 % normal. Das ist physikalische Realität, kein Bug. |

---

## Anhang: ohne ESP32

Für reines Frontend-Entwickeln (oder wenn der ESP32 vergessen wurde):

```bash
python3 scanner/fake_probe_sniffer.py --server http://localhost:8000 --devices 12
```

Simuliert ~12 zufällige Geräte mit random-walk-Distanzen. Sieht für die Demo nicht so eindrucksvoll aus (die MACs sind synthetisch), reicht aber für Smoke-Tests.
