// ESP32 Probe-Request Sniffer
// =============================================================================
// Listens passively for IEEE 802.11 probe requests, prints one JSON line per
// frame to USB serial. A small Python bridge on the laptop reads these lines
// and forwards them to the WLAN-Tracking-Demo server.
//
// Works on all current ESP32 families: classic ESP32, S2, S3, C3. Only uses
// public ESP-IDF Wi-Fi APIs that the Arduino-ESP32 core exposes.
//
// Build
//   • Arduino IDE: install board package "esp32 by Espressif Systems"
//   • Board: pick the one matching your dev kit
//   • Tools → Upload Speed: 921600 (or whatever your board likes)
//   • Tools → USB CDC On Boot: enabled (only on S2/S3, harmless elsewhere)
//   • Upload, then open Serial Monitor at 921600 baud
//
// Output format: one JSON object per line, e.g.
//   {"mac":"aa:bb:cc:dd:ee:ff","rssi":-58,"ch":6,"ssid":"eduroam","t":12345}
//
// Channel hopping: cycles through 2.4 GHz channels 1..13 at HOP_INTERVAL_MS.
//
// =============================================================================

#include <Arduino.h>
#include "WiFi.h"
#include "esp_wifi.h"

static const uint32_t HOP_INTERVAL_MS = 300;   // ~3 channels/s; full sweep ~4s
static const uint8_t  CHANNELS[]      = {1, 6, 11, 2, 7, 12, 3, 8, 13, 4, 9, 5, 10};
static const size_t   N_CHANNELS      = sizeof(CHANNELS) / sizeof(CHANNELS[0]);

// 802.11 probe-request subtype (management frame, subtype 0b0100).
static const uint8_t  PROBE_REQ_TYPE_SUBTYPE = 0x40; // type=0, subtype=4

// We mostly care about probe requests, but accept other management frames
// from active devices too (could extend later — keep narrow for now).
static volatile size_t hopIndex = 0;
static volatile uint32_t lastHopMs = 0;

// -------------------------------------------------------- promiscuous callback

// Manually decode the smallest interesting bits of an 802.11 mgmt frame.
// Layout (after radiotap, which the ESP doesn't expose; we get the 802.11
// MAC header directly):
//   bytes  0   : frame control byte 0 (type/subtype)
//   bytes  1   : frame control byte 1 (flags)
//   bytes  2-3 : duration
//   bytes  4-9 : addr1 (receiver)        — broadcast for probe req
//   bytes 10-15: addr2 (transmitter/SA)  — the device we want
//   bytes 16-21: addr3 (BSSID)
//   bytes 22-23: seq ctrl
// Then for probe requests: SSID IE (id=0, len, bytes), then more IEs.
static void IRAM_ATTR sniffer_cb(void *buf, wifi_promiscuous_pkt_type_t type) {
  if (type != WIFI_PKT_MGMT) return;
  wifi_promiscuous_pkt_t *pkt = (wifi_promiscuous_pkt_t *)buf;
  const uint8_t *payload = pkt->payload;
  if (pkt->rx_ctrl.sig_len < 24) return;

  uint8_t fc0 = payload[0];
  if (fc0 != PROBE_REQ_TYPE_SUBTYPE) return;

  // Transmitter MAC (the device probing).
  const uint8_t *sa = payload + 10;

  // Parse SSID IE if present (id=0, immediately after fixed header at offset 24).
  char ssid[33] = {0};
  if (pkt->rx_ctrl.sig_len >= 26) {
    uint8_t ie_id  = payload[24];
    uint8_t ie_len = payload[25];
    if (ie_id == 0 && ie_len > 0 && ie_len <= 32
        && pkt->rx_ctrl.sig_len >= 26u + ie_len) {
      for (uint8_t i = 0; i < ie_len; i++) {
        uint8_t c = payload[26 + i];
        // Printable ASCII only; strip the rest so JSON stays valid.
        ssid[i] = (c >= 32 && c < 127 && c != '"' && c != '\\') ? c : '?';
      }
      ssid[ie_len] = 0;
    }
  }

  // Emit one JSON line. Compact, no whitespace — the bridge parses fast.
  Serial.printf(
    "{\"mac\":\"%02x:%02x:%02x:%02x:%02x:%02x\","
    "\"rssi\":%d,"
    "\"ch\":%u,"
    "\"ssid\":\"%s\","
    "\"t\":%lu}\n",
    sa[0], sa[1], sa[2], sa[3], sa[4], sa[5],
    pkt->rx_ctrl.rssi,
    (unsigned)pkt->rx_ctrl.channel,
    ssid,
    (unsigned long)millis()
  );
}

// --------------------------------------------------------------------- setup

void setup() {
  Serial.begin(921600);
  delay(800);
  Serial.println("# esp32 probe sniffer ready");

  // Initialise the radio without actually connecting anywhere.
  wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
  esp_wifi_init(&cfg);
  esp_wifi_set_storage(WIFI_STORAGE_RAM);
  esp_wifi_set_mode(WIFI_MODE_NULL);
  esp_wifi_start();

  // Only management frames — saves a lot of CPU.
  wifi_promiscuous_filter_t filt = { .filter_mask = WIFI_PROMIS_FILTER_MASK_MGMT };
  esp_wifi_set_promiscuous_filter(&filt);

  esp_wifi_set_promiscuous(true);
  esp_wifi_set_promiscuous_rx_cb(&sniffer_cb);
  esp_wifi_set_channel(CHANNELS[0], WIFI_SECOND_CHAN_NONE);
  lastHopMs = millis();
}

// --------------------------------------------------------------------- loop

void loop() {
  uint32_t now = millis();
  if (now - lastHopMs >= HOP_INTERVAL_MS) {
    hopIndex = (hopIndex + 1) % N_CHANNELS;
    esp_wifi_set_channel(CHANNELS[hopIndex], WIFI_SECOND_CHAN_NONE);
    lastHopMs = now;
  }
  delay(20);
}
