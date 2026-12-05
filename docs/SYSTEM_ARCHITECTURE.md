# OxyGuard AI — Phase II System Architecture

> **Safety Boundary:** OxyGuard AI Phase II is a monitoring and decision-support prototype. All physical demonstrations must use simulated sensor waveforms or a safe benchtop test setup (e.g., regulated compressed air / controlled ambient air). **Never connect prototype hardware directly to hospital medical oxygen infrastructure.**

---

## 1. End-to-End Architecture

```mermaid
flowchart LR
    subgraph Edge["Edge Node (ESP32 - Arduino C++)"]
        S1["DHT22 (Temp / Humidity)"]
        S2["O2 Concentration HAL (TBD)"]
        S3["Pressure HAL (TBD)"]
        S4["Flow HAL (TBD)"]
        SIM["Benchtop Simulator (SIMULATION_MODE=1)"]
        HAL["SensorManager HAL"]
        SAFE["LocalSafetyController (LED / Buzzer)"]
        BUF["Offline Ring Buffer"]
        S1 --> HAL
        S2 --> HAL
        S3 --> HAL
        S4 --> HAL
        SIM --> HAL
        HAL --> SAFE
        HAL --> BUF
    end

    subgraph Backend["Flask Backend (Python 3.14 + SQLite)"]
        API["REST API (POST /api/telemetry, GET /api/*)"]
        RULES["Clinical & Safety Rule Engine"]
        IF["Isolation Forest (Anomaly Detection)"]
        XGB["XGBoost (Normal / Warning / Critical)"]
        DB[("SQLite (oxyguard.db)")]
        SSE["SSE Stream (/api/stream)"]
        API --> RULES
        RULES --> IF
        IF --> XGB
        XGB --> DB
        XGB --> SSE
    end

    subgraph UI["Real-Time Dashboard"]
        DASH["Chart.js + Live KPIs + Alerts"]
    end

    BUF -- "HTTP POST /api/telemetry" --> API
    API -- "201 Classification + Anomaly Flag" --> SAFE
    SSE --> DASH
    DB --> API
```

---

## 2. Core Components

| Layer | Directory / File | Responsibility |
| :--- | :--- | :--- |
| **Edge Firmware** | `firmware/esp32_oxyguard/` | Samples DHT22 + O2/pressure/flow HAL (or simulator), enforces local fail-safe indicators, buffers readings offline, and posts JSON over HTTP REST. |
| **Database Layer** | `db/` | SQLite schema and data access for `wards`, `devices`, `sensor_readings`, `alerts`, and `tank_state`. |
| **AI / ML Engine** | `ml/` | Hybrid inference pipeline: deterministic safety thresholds + `IsolationForest` anomaly scoring + `XGBoost` `Normal` / `Warning` / `Critical` classifier. |
| **Backend Routes** | `routes/` + `app.py` | HTTP ingestion (`/api/telemetry`), dashboard aggregation (`/api/dashboard`), historical queries (`/api/chart/<hours>`), alert acknowledgement, and SSE streaming. |
| **Simulator** | `simulator/` | Python multi-ward ESP32 simulator with fault injection (`leak`, `purity_drop`, `demand_surge`, `overheat`) for testing without hardware. |
| **Tests** | `tests/` | `pytest` unit and integration suite covering ingestion validation, DB persistence, safety rules, and ML outputs. |
| **Frontend** | `templates/index.html` | Real-time hospital monitoring dashboard with multi-sensor charts, AI anomaly/forecast panels, and alert controls. |

---

## 3. Hybrid AI & Safety Decision Pipeline

Every incoming telemetry payload passes through three sequential stages before an alert or classification is returned:

1. **Deterministic Safety Guardrails (Hard Rules):**
   - Evaluates immediate clinical/equipment thresholds (`oxygen_percent < 90%`, `pressure_bar < 3.5 bar`, `temperature_c > 40°C`, or active hardware fault flags).
   - Forces `Critical` classification immediately even if ML models have low confidence.
2. **Unsupervised Anomaly Detection (Isolation Forest):**
   - Inspects multi-sensor feature vectors (`oxygen_percent`, `pressure_bar`, `flow_lpm`, `temperature_c`, rolling deltas) to flag unexpected behavior such as gradual leaks, off-hour ICU spikes, or sensor drift.
3. **Supervised Severity Classification (XGBoost):**
   - Classifies system state into `Normal`, `Warning`, or `Critical` with probability confidence, driving dashboard risk badges, ward status, and ESP32 local LED/buzzer synchronization.
