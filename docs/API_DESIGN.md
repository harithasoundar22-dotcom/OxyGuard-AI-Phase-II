# OxyGuard AI — Phase II ESP32-to-Flask API Design

## 1. Transport & Authentication

- **Protocol:** HTTP/1.1 REST over local Wi-Fi (`POST /api/telemetry`)
- **Content-Type:** `application/json`
- **Authentication Header:** `X-API-Key: <device_api_key>`
  - Validated by Flask before persisting telemetry. Missing or invalid keys return `401 Unauthorized`.
- **Real-Time Browser Updates:** Server-Sent Events (`GET /api/stream`) paired with initial snapshot (`GET /api/dashboard`).

---

## 2. Telemetry Ingestion Endpoint

### `POST /api/telemetry`

Receives sensor readings from ESP32 nodes (or the Python simulator), stores them in SQLite, runs safety rules + Isolation Forest + XGBoost classification, updates tank supply calculations, and returns the evaluated status so the ESP32 can synchronize local LED/buzzer indicators.

#### Request Payload
```json
{
  "device_id": "ESP32-ICU-01",
  "ward": "ICU",
  "firmware_version": "0.2.0-phase2",
  "uptime_ms": 125400,
  "is_simulated": true,
  "fault_mask": 0,
  "oxygen_percent": 95.62,
  "pressure_bar": 7.91,
  "flow_lpm": 392.40,
  "temperature_c": 23.45,
  "humidity_percent": 48.2,
  "consumption_lph": 361.01
}
```

#### Field Rules & Validation
| Field | Type | Required | Notes |
| :--- | :--- | :--- | :--- |
| `device_id` | string | Yes | Unique ESP32 node identifier |
| `ward` | string | Yes | Ward label (`ICU`, `Emergency`, `OT`, `General Ward`) |
| `oxygen_percent` | float \| null | No* | `0.0–100.0` (% O2); `null` if sensor unconfigured/faulted |
| `pressure_bar` | float \| null | No* | `0.0–20.0` (bar) |
| `flow_lpm` | float \| null | No* | `0.0–2000.0` (L/min) |
| `temperature_c` | float \| null | No* | `-40.0–80.0` (°C from DHT22) |
| `humidity_percent` | float \| null | No | `0.0–100.0` (% RH from DHT22) |
| `consumption_lph` | float | No | Computed server-side if omitted |
| `fault_mask` | int | No | Bitmask: `1=O2`, `2=Pressure`, `4=Flow`, `8=Temp` |
| `is_simulated` | bool | No | `true` for simulator or `SIMULATION_MODE=1` firmware |

*\*At least one sensor measurement must be non-null; out-of-type or invalid JSON returns `400 Bad Request`.*

#### Success Response (`201 Created`)
```json
{
  "status": "ok",
  "reading_id": 482,
  "timestamp": "2026-12-05T12:05:10+05:30",
  "classification": "Normal",
  "confidence": 0.96,
  "anomaly": {
    "is_anomaly": false,
    "score": 0.14
  },
  "alerts_triggered": []
}
```

#### Error Responses
- `400 Bad Request` — Missing `device_id` / `ward`, malformed JSON, or invalid numeric bounds.
- `401 Unauthorized` — Missing or invalid `X-API-Key`.
- `500 Internal Server Error` — Unexpected persistence/inference failure (logged server-side).

---

## 3. Dashboard, Chart, Alert & Device Endpoints

### `GET /api/dashboard`
Returns live KPIs across active wards, latest AI anomaly & XGBoost classification summary, tank depletion forecast, ward status rows, and active alerts.

### `GET /api/chart/<int:hours>`
Queries SQLite `sensor_readings` over the trailing `<hours>` window (`1`, `6`, `24`, `168`) and returns aligned arrays for Chart.js:
- `times`
- `oxygen_percent`
- `pressure_bar`
- `flow_lpm`
- `temperature_c`
- `consumption`

### `GET /api/stream`
Server-Sent Events (`Content-Type: text/event-stream`) emitting `telemetry` and `alert` events whenever `POST /api/telemetry` completes.

### `GET /api/alerts` & `POST /api/alerts/<int:alert_id>/ack`
- `GET /api/alerts` returns active and historical alerts grouped by `critical`, `warning`, and `information`.
- `POST /api/alerts/<id>/ack` marks an alert acknowledged and updates the live alert badge count.

### `GET /api/devices`
Lists registered ESP32 nodes, `ward`, `last_seen` timestamp, `is_simulated`, and derived `online` / `offline` health status.

### `POST /api/tank/refill`
Resets or updates simulated oxygen tank capacity (`available_liters`) for depletion-rate and remaining-time verification.
