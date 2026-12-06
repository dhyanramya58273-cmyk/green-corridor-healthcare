/**
 * =============================================================================
 * PROJECT: Green Corridor (Healthcare) — Team Shadow Stack
 * MODULE:  Dedicated Vehicle GPS Tracker Firmware (ESP32 + u-blox NEO-M8N)
 * PHASE:   Phase 3 — Dedicated Vehicle GPS Telemetry Only
 * =============================================================================
 * - Reads real GNSS coordinates, ground speed, heading, HDOP, and fix validity.
 * - Never fabricates coordinates, speed, or accuracy_m from HDOP.
 * - Never makes emergency activation decisions (handled by Driver App).
 * - Authenticates via HMAC-SHA256 v2 (X-Device-Id, X-Signature, X-Signature-Format: v2)
 *   over HTTPS with root CA certificate verification (SERVER_ROOT_CA_PEM).
 */

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <HardwareSerial.h>
#include <TinyGPSPlus.h>
#include <mbedtls/md.h>
#include <time.h>
#include "secrets.h"

#define FIRMWARE_VERSION      "gc-hc-esp32-3.0.0"

// Hardware UART2 pinout for ESP32-WROOM-32 <-> NEO-M8N (3.3V logic)
#define GPS_RX_PIN            16
#define GPS_TX_PIN            17
#define GPS_BAUD_RATE         9600
#define STATUS_LED_PIN        2

TinyGPSPlus gps;
HardwareSerial gpsSerial(2);

unsigned long lastBroadcastMs = 0;
const unsigned long BROADCAST_INTERVAL_MS = 2000;
const time_t MIN_VALID_EPOCH = 1700000000;
const double MAX_ACCEPTABLE_HDOP = 4.5;
const unsigned long MAX_FIX_AGE_MS = 4000UL;

unsigned long sequenceNumber = 0;

String computeHmacSha256(const String &data, const char* key) {
  byte hmacResult[32];
  mbedtls_md_context_t ctx;
  mbedtls_md_init(&ctx);
  mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1);
  mbedtls_md_hmac_starts(&ctx, (const unsigned char*)key, strlen(key));
  mbedtls_md_hmac_update(&ctx, (const unsigned char*)data.c_str(), data.length());
  mbedtls_md_hmac_finish(&ctx, hmacResult);
  mbedtls_md_free(&ctx);

  char hexBuffer[65];
  for (int i = 0; i < 32; i++) {
    sprintf(hexBuffer + (i * 2), "%02x", hmacResult[i]);
  }
  hexBuffer[64] = '\0';
  return String(hexBuffer);
}

String formatUtcIso8601(time_t epochSec) {
  struct tm utcTm;
  gmtime_r(&epochSec, &utcTm);
  char buf[32];
  strftime(buf, sizeof(buf), "%Y-%m-%dT%H:%M:%S+00:00", &utcTm);
  return String(buf);
}

void ensureWifiAndNtp() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.disconnect(true);
  WiFi.begin(WIFI_SSID_SECRET, WIFI_PASSWORD_SECRET);

  int tries = 0;
  while (WiFi.status() != WL_CONNECTED && tries < 20) {
    delay(400);
    digitalWrite(STATUS_LED_PIN, !digitalRead(STATUS_LED_PIN));
    tries++;
  }
  if (WiFi.status() == WL_CONNECTED) {
    digitalWrite(STATUS_LED_PIN, HIGH);
    configTime(0, 0, "pool.ntp.org", "time.google.com");
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(STATUS_LED_PIN, OUTPUT);
  gpsSerial.begin(GPS_BAUD_RATE, SERIAL_8N1, GPS_RX_PIN, GPS_TX_PIN);
  ensureWifiAndNtp();
}

void sendTelemetry(double lat, double lon, bool hasSpeed, double speedKmh, bool hasHeading, double headingDeg, double hdop, time_t nowEpoch) {
  sequenceNumber++;
  String recordedAt = formatUtcIso8601(nowEpoch);
  String spdStr = hasSpeed ? String(speedKmh, 1) : "NA";
  String hdgStr = hasHeading ? String(headingDeg, 1) : "NA";

  String canonical = String(DEVICE_ID_SECRET) + "|" +
                     String(lat, 6) + "|" +
                     String(lon, 6) + "|" +
                     spdStr + "|" +
                     hdgStr + "|1|" +
                     recordedAt + "|" +
                     String(sequenceNumber);

  String sig = computeHmacSha256(canonical, DEVICE_HMAC_SECRET);

  String jsonBody = "{";
  jsonBody += "\"device_id\":\"" + String(DEVICE_ID_SECRET) + "\",";
  jsonBody += "\"latitude\":" + String(lat, 6) + ",";
  jsonBody += "\"longitude\":" + String(lon, 6) + ",";
  if (hasSpeed) jsonBody += "\"speed_kmh\":" + String(speedKmh, 1) + ",";
  if (hasHeading) jsonBody += "\"heading\":" + String(headingDeg, 1) + ",";
  jsonBody += "\"fix_valid\":true,";
  jsonBody += "\"hdop\":" + String(hdop, 2) + ",";
  jsonBody += "\"recorded_at\":\"" + recordedAt + "\",";
  jsonBody += "\"sequence_number\":" + String(sequenceNumber) + ",";
  jsonBody += "\"firmware_version\":\"" + String(FIRMWARE_VERSION) + "\"";
  jsonBody += "}";

  String endpoint = String(SERVER_BASE_URL) + "/api/v1/devices/telemetry";
  const unsigned long backoffMs[3] = {200, 500, 1200};

  for (int attempt = 0; attempt < 3; attempt++) {
    HTTPClient http;
    WiFiClientSecure tlsClient;
    WiFiClient plainClient;
    bool started = false;

    if (endpoint.startsWith("https://")) {
      tlsClient.setCACert(SERVER_ROOT_CA_PEM);
      started = http.begin(tlsClient, endpoint);
    } else {
      started = http.begin(plainClient, endpoint);
    }

    if (!started) continue;
    http.setTimeout(3000);
    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-Device-Id", DEVICE_ID_SECRET);
    http.addHeader("X-Signature", sig);
    http.addHeader("X-Signature-Format", "v2");

    int code = http.POST(jsonBody);
    http.end();
    if (code > 0 && code < 500) return;
    if (attempt < 2) delay(backoffMs[attempt]);
  }
}

void loop() {
  while (gpsSerial.available() > 0) {
    gps.encode(gpsSerial.read());
  }

  unsigned long nowMs = millis();
  if (nowMs - lastBroadcastMs < BROADCAST_INTERVAL_MS) return;
  lastBroadcastMs = nowMs;

  ensureWifiAndNtp();
  if (WiFi.status() != WL_CONNECTED) return;

  time_t nowClock = time(nullptr);
  if (nowClock <= MIN_VALID_EPOCH) return;

  if (!gps.location.isValid() || gps.location.age() > MAX_FIX_AGE_MS) {
    Serial.println("[GPS] GNSS fix unavailable or stale.");
    return;
  }

  double hdop = gps.hdop.isValid() ? gps.hdop.hdop() : 99.0;
  if (hdop > MAX_ACCEPTABLE_HDOP) {
    Serial.println("[GPS] HDOP exceeds threshold; withholding transmission.");
    return;
  }

  sendTelemetry(
    gps.location.lat(),
    gps.location.lng(),
    gps.speed.isValid(),
    gps.speed.kmph(),
    gps.course.isValid(),
    gps.course.deg(),
    hdop,
    nowClock
  );
}
