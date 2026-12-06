# Phase 3 — Dedicated Vehicle GPS Integration (ESP32 + NEO-M8N)

**Team:** Shadow Stack • **City:** Bengaluru • **Domain:** Healthcare

## 1. Hardware Requirements & Wiring
- **Microcontroller:** ESP32-WROOM-32 (3.3V logic)
- **GNSS Module:** u-blox NEO-M8N (UART, 9600 baud, 3.3V logic)
- **Power Supply:** Regulated 5V/3.3V automotive-grade buck converter (vehicle 12V → 5V/3.3V)
- **Connectivity:** Wi-Fi / Mobile Hotspot with HTTPS (Root CA verified)

| ESP32 Pin | NEO-M8N Pin | Notes |
| :--- | :--- | :--- |
| `3V3` | `VCC` | Verify module voltage regulator before connecting 5V |
| `GND` | `GND` | Common ground |
| `GPIO 16 (RX2)` | `TX` | GNSS NMEA output to ESP32 UART2 RX |
| `GPIO 17 (TX2)` | `RX` | ESP32 UART2 TX to GNSS RX |

## 2. Device-to-Ambulance Mapping
| Driver ID | Ambulance Code | Vehicle Registration | GPS Device ID |
| :--- | :--- | :--- | :--- |
| `109` | `AMB-BLR-01` | `KA-01-G-1081` | `GPS-001` |
| `102` | `AMB-BLR-02` | `KA-01-G-1082` | `GPS-002` |
| `045` | `AMB-BLR-03` | `KA-01-G-1083` | `GPS-003` |
| `105` | `AMB-BLR-04` | `KA-01-G-1084` | `GPS-004` |

## 3. Firmware & Secret Configuration
1. Copy `hardware/secrets.h.example` to `hardware/secrets.h` (excluded from Git).
2. Populate `WIFI_SSID_SECRET`, `WIFI_PASSWORD_SECRET`, `SERVER_BASE_URL`, `DEVICE_ID_SECRET`, `DEVICE_HMAC_SECRET`, and `SERVER_ROOT_CA_PEM`.
3. Add matching device secrets to root `.env` under `GPS_DEVICE_SECRETS={"GPS-001":"..."}`.
4. Flash `hardware/esp32_emergency_gps_tracker.ino` with Arduino IDE / PlatformIO (`TinyGPSPlus` library required).

## 4. Telemetry Endpoint & HMAC v2
- **Endpoint:** `POST /api/v1/devices/telemetry`
- **Headers:** `X-Device-Id`, `X-Signature`, `X-Signature-Format: v2`
- **Canonical String:** `<device_id>|<lat:.6f>|<lng:.6f>|<speed_or_NA>|<heading_or_NA>|<fix_valid:1|0>|<recorded_at_iso>|<sequence_number>`
- **Replay Protection:** Strictly increasing `sequence_number` per device.

## 5. GPS Source Selection Rules
- **Primary:** `DEDICATED_VEHICLE_GPS` (stale threshold: `20s`)
- **Fallback:** `SMARTPHONE_GPS` (stale threshold: `45s`)
- **Recovery:** Requires `2` consecutive valid dedicated GPS fixes before switching back from Smartphone GPS.

## 6. Testing Without Physical Hardware
Run the clearly labelled development test client:
```powershell
python scripts/dev_gps_device_client.py --device-id GPS-003 --secret "<secret>" --seq 1
```

## 7. Known Limitations
- Physical ESP32 + NEO-M8N hardware flashing and road testing have not been executed yet (`NOT VERIFIED`).
- CCTV vehicle detection, YOLO, AI queue prediction, and municipal signal preemption remain deferred to later phases.
