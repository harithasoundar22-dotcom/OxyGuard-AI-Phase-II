# OxyGuard AI — Phase II System Architecture

> **Safety & Prototype Boundary:** OxyGuard AI Phase II is a **low-voltage educational and research prototype**. All testing must use simulated sensor waveforms (`SIMULATION_MODE = 1`) or a safe non-medical benchtop air setup. **Never connect prototype hardware to live hospital medical oxygen infrastructure.** All safety thresholds are **PROTOTYPE DEMONSTRATION VALUES — NOT CLINICALLY VALIDATED**.

---

## 1. End-to-End Architecture (Current Stage & Planned Integration)

```mermaid
flowchart LR
    subgraph Edge["Edge Node (ESP32 - Arduino IDE C++) [SIMULATION_MODE=1]"]
        S1["DHT22 Driver / Sim (GPIO4)"]
        S2["O2 Concentration HAL (TBD / Sim)"]
        S3["Pressure HAL (TBD / Sim)"]
        S4["Flow HAL (TBD / Sim)"]
        HAL["SensorManager HAL"]
        SAFE["LocalSafetyController (LED GPIO2 / Buzzer GPIO25)"]
        BUF["24-Slot Offline Ring Buffer"]
        S1 --> HAL
        S2 --> HAL
        S3 --> HAL
        S4 --> HAL
        HAL --> SAFE
        HAL --> BUF
    end

    subgraph Backend["Flask Backend (Python 3.14 + SQLite)"]
        API["Ingestion Blueprint (POST /api/telemetry, GET /api/devices, GET /api/alerts)"]
        VAL["Pre-Storage Validation (NaN/Bounds/Explicit NULL Faults)"]
        EVAL["Rule & Fault Evaluator (Stage 2A Active: rule_fallback_stage2a)"]
        AI["Planned Stage 2B AI: Isolation Forest + XGBoost"]
        DB[("SQLite (oxyguard.db)")]
        API --> VAL
        VAL --> EVAL
        EVAL -. "Stage 2B" .-> AI
        EVAL --> DB
    end

    subgraph Dashboard["Dashboard (Phase I Prototype / Stage 2B Live Integration)"]
        UI["app.py + templates/index.html (Chart.js)"]
    end

    BUF -- "HTTP POST /api/telemetry + X-API-Key" --> API
    API -- "201 operational_status + sensor_health" --> SAFE
    DB -. "Stage 2B Live Sync" .-> UI
```

---

## 2. Finalized Proposed Hardware Architecture

- **Controller:** ESP32 DevKit (3.3 V logic, 2.4 GHz Wi-Fi STA, 12-bit ADC1 `GPIO32–GPIO39`).
- **Power Supply:** Regulated 5 V USB bench supply feeding the ESP32 onboard 3.3 V LDO (`>= 500 mA` peak capability during Wi-Fi bursts). Any 5 V candidate sensor uses a common ground and resistor voltage divider so no ESP32 GPIO ever exceeds `3.3 V`.
- **Wi-Fi / ADC2 Isolation:** Analog sensor placeholders are assigned exclusively to **ADC1** (`GPIO34`, `GPIO35`, `GPIO32`) because ESP32 ADC2 pins conflict with Wi-Fi.
- **Sensor Abstraction (HAL):** Physical O2, pressure, and flow models remain unassumed (`Hardware*Stub` returning `NAN` + `SENSOR_NOT_CONFIGURED`) while `SIMULATION_MODE = 1` enables end-to-end telemetry testing without assuming purchased hardware.
- **Data Provenance Distinction:** Every firmware and simulator payload carries `"is_simulated": true` (or `false` when `SIMULATION_MODE == 0`), `"fault_mask"`, and `"faulted_channels"`, persisted alongside readings in SQLite so simulated data is always distinguishable from hardware data.

---

## 3. Core Components

| Layer | Directory / File | Current Status | Responsibility |
| :--- | :--- | :--- | :--- |
| **Edge Firmware** | `firmware/esp32_oxyguard/` | Implemented (`SIMULATION_MODE=1`) | Samples DHT22/HAL or 7 simulation scenarios, enforces local LED/buzzer safety indicators, buffers offline, and posts JSON via HTTP REST. |
| **Configuration** | `config.py` | Implemented | Central prototype thresholds (`NOT CLINICALLY VALIDATED`), plausibility bounds, API keys, and `SIMULATION_MODE` flag. |
| **Database Layer** | `db/` | Implemented (SQLite) | Stores `wards`, `devices`, `sensor_readings` (preserving `NULL` on faulted channels), `alerts`, and `tank_state`. |
| **Validation & Rules** | `services/` | Implemented (Stage 2A) | Validates bounds/types/`NULL` fault rules and separates `sensor_health` (`Healthy`, `Sensor Fault`, `All Sensors Faulted`) from `operational_status` (`Normal`, `Warning`, `Critical`, `Insufficient Sensor Data`). |
| **Ingestion API** | `routes/telemetry.py` | Implemented (`telemetry_bp`) | `POST /api/telemetry`, `GET /api/devices`, `GET /api/alerts`. |
| **Simulator** | `simulator/esp32_sim.py` | Implemented | Multi-ward Python telemetry & fault-injection client. |
| **AI / ML Engine** | `ml/` | Planned (Stage 2B) | Isolation Forest anomaly detection + XGBoost classification + synthetic-only metric disclaimers. |
| **Dashboard** | `app.py` + `templates/index.html` | Phase I intact | Preserved until Stage 2B live integration. |

---

## 4. Operational Status vs. Sensor Fault Separation

1. **Invalid / Unmarked Data:** Rejected with `400 Bad Request` before database storage (`NaN`, `Inf`, out-of-bounds, or `null` without an explicit fault/unconfigured declaration).
2. **Partial Sensor Fault:** Faulted channels are stored as `NULL` (never coerced to `0`), a `category='sensor_fault'` alert is logged, and `operational_status` evaluates only remaining valid channels.
3. **All Essential Sensors Faulted / Unavailable:** Both ESP32 `LocalSafetyController` and backend `evaluate_telemetry()` report **`Insufficient Sensor Data`** (never `"Normal"` or `0`).
