# OxyGuard AI — Hardware Interface, Component Selection & Test Plan

> **Safety & Procurement Notice:**
> - All prototype thresholds listed below are **PROTOTYPE DEMONSTRATION VALUES — NOT CLINICALLY VALIDATED**.
> - Candidate sensors listed below are **PROPOSED / NOT PURCHASED** unless explicitly marked.
> - Use **low-voltage (3.3 V / 5 V USB) educational simulation only** (`SIMULATION_MODE = 1` or non-medical ambient/compressed-air bench setup). **Never connect prototype hardware to hospital medical oxygen infrastructure.**

---

## 1. Microcontroller & Electrical Constraints

- **Controller:** ESP32 DevKit (3.3 V GPIO logic, 12-bit ADC `0–4095`, Wi-Fi 802.11 b/g/n).
- **ADC1 vs. ADC2 Wi-Fi Rule:** ESP32 **ADC2 pins (`GPIO0, 2, 4, 12–15, 25–27`) cannot be read reliably while Wi-Fi is active**. All analog sensor channels are mapped strictly to **ADC1 (`GPIO32–GPIO39`)**.
- **3.3 V Protection Rule:** ESP32 inputs are **not 5 V tolerant**. Any 5 V analog output (`0.5–4.5 V`) must be scaled to `<= 3.3 V` via a resistor voltage divider (e.g., `10 kΩ` top / `20 kΩ` bottom → `3.0 V` max) before connecting to an ADC1 pin.

---

## 2. Pin Assignment Table (`firmware/esp32_oxyguard/config.h`)

| Pin | ESP32 Function | Constant | Assigned Role | Status |
| :--- | :--- | :--- | :--- | :--- |
| `GPIO4` | Digital I/O | `PIN_DHT22` | **DHT22** 1-Wire Temperature & Humidity | Selected prototype sensor (`ENABLE_DHT22_HARDWARE=0` while simulated) |
| `GPIO34` | `ADC1_CH6` (Input only) | `PIN_OXYGEN_ADC` | O2 Concentration analog HAL | Model TBD (no internal pull-up) |
| `GPIO35` | `ADC1_CH7` (Input only) | `PIN_PRESSURE_ADC` | Line Pressure analog HAL | Model TBD (voltage divider if > 3.3 V) |
| `GPIO27` | Digital ISR | `PIN_FLOW_PULSE` | Flow pulse-counter HAL | Model TBD (`IRAM_ATTR` interrupt) |
| `GPIO32` | `ADC1_CH4` | `PIN_FLOW_ADC` | Flow analog HAL (alternative) | Model TBD |
| `GPIO21` | `I2C SDA` | `PIN_I2C_SDA` | Shared I2C data bus | Available for I2C O2/pressure/flow sensors |
| `GPIO22` | `I2C SCL` | `PIN_I2C_SCL` | Shared I2C clock bus | `4.7 kΩ` pull-ups if not on breakout |
| `GPIO25` | Digital Out | `PIN_BUZZER` | Local audible safety buzzer | Active only on `Critical` state |
| `GPIO2` | Digital Out | `PIN_STATUS_LED` | Onboard status indicator | Solid/blink patterns per state |

---

## 3. Component Selection Comparison (Unpurchased Candidates)

| Measurement | Candidate Technologies | Interface | Pros | Cons / Integration Notes | Decision Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Oxygen Concentration (%)** | **A. Galvanic / Electrochemical O2 Breakout** | Analog (`GPIO34`) or I2C (`GPIO21/22`) | Low cost, simple voltage/I2C read | Limited cell life (~1–2 yrs), slower response (~10–15 s), needs 2-point air calibration | Model TBD |
| | **B. Optical / Fluorescence O2 Sensor** | UART2 (`GPIO16/17`) / I2C | Fast response, no consumable electrolyte | Higher cost, digital frame parsing required | Model TBD |
| | **C. Ultrasonic Binary Gas Sensor** | UART2 (`GPIO16/17`) | Measures O2% + flow simultaneously | Higher cost, strict gas-mixture calibration | Model TBD |
| **Line Pressure (bar)** | **A. 5 V Ratiometric Piezoresistive (`0.5–4.5 V`)** | Analog (`GPIO35`) | Affordable, wide range (`0–10 bar`) | Requires `10 kΩ / 20 kΩ` divider to protect 3.3 V ADC1 | Model TBD |
| | **B. 3.3 V Digital I2C Pressure Sensor** | I2C (`GPIO21/22`) | Direct 3.3 V logic, low noise | Limited high-pressure fittings on hobby breakouts | Model TBD |
| **Flow Rate (L/min)** | **A. Hall-Effect Turbine Pulse Sensor** | Digital ISR (`GPIO27`) | Very low cost, ideal for safe air-pump bench demo | Moving rotor, less accurate at very low flow | Model TBD |
| | **B. Thermal Mass Flow Sensor** | I2C (`GPIO21/22`) or Analog (`GPIO32`) | High sensitivity, no moving parts | Higher unit cost | Model TBD |
| **Temperature (°C)** | **A. DHT22 (AM2302)** | 1-Wire (`GPIO4`) | Low cost, includes humidity, easy Arduino library | `>= 2 s` minimum sampling period | **Selected for prototype** |
| | **B. DS18B20 / BME280** | 1-Wire / I2C | Waterproof probe (DS18B20) or faster I2C (BME280) | Not needed for initial ambient bench prototype | Alternative |

---

## 4. Preliminary Bill of Materials (BOM — Proposed / Not Purchased)

| # | Item | Qty | Purpose | Purchase Status |
| :--- | :--- | :---: | :--- | :--- |
| 1 | ESP32 DevKitC / DevKit V1 (30/38-pin) | 1 | Main Wi-Fi MCU & edge safety controller | Proposed / Not Purchased |
| 2 | DHT22 Temperature & Humidity Module | 1 | Prototype ambient/bench temperature monitoring (`GPIO4`) | Selected Candidate / Not Purchased |
| 3 | Oxygen Concentration Sensor Module (TBD) | 1 | O2% monitoring via `IOxygenSensor` HAL | Model TBD / Not Purchased |
| 4 | Pressure Sensor Transducer (TBD) | 1 | Line pressure monitoring via `IPressureSensor` HAL | Model TBD / Not Purchased |
| 5 | Gas/Air Flow Sensor (TBD) | 1 | Flow rate monitoring via `IFlowSensor` HAL | Model TBD / Not Purchased |
| 6 | Active 3.3 V Piezo Buzzer + 2N2222 / Resistor | 1 | Local audible critical alarm (`GPIO25`) | Proposed / Not Purchased |
| 7 | Breadboard, Jumper Wires, Resistor Kit (`1k, 4.7k, 10k, 20k Ω`) | 1 set | Voltage dividers, I2C/DHT22 pull-ups, prototyping | Proposed / Not Purchased |
| 8 | 5 V USB Bench Power Supply + Micro-USB/USB-C Cable | 1 | Low-voltage power & Serial debugging | Proposed / Not Purchased |
| 9 | Manual Air Bulb / Low-Pressure Aquarium Air Pump + Tubing | 1 | Safe non-medical benchtop flow/pressure demo rig | Proposed / Not Purchased |

---

## 5. Sensor Interface Requirements

| Channel | Signal Range (Model-Agnostic) | Min Sampling Period | Plausibility Bounds (Backend) | Fault & Unconfigured Handling |
| :--- | :--- | :--- | :--- | :--- |
| `oxygen_percent` | `0–3.3 V` ADC1 or I2C/UART frame → `0.0–100.0%` | `2000 ms` | `[0.0, 100.0]` % | Unconfigured/NaN sets `FAULT_OXYGEN (0x01)`, emits `null`, never `0.0` |
| `pressure_bar` | `0.33–3.0 V` scaled ADC1 or I2C → `0.0–25.0 bar` | `2000 ms` | `[0.0, 25.0]` bar | Unconfigured/NaN sets `FAULT_PRESSURE (0x02)`, emits `null`, never `0.0` |
| `flow_lpm` | Pulse ISR (`GPIO27`) or `0–3.3 V` ADC1/I2C → `0.0–2500.0 L/min` | `2000 ms` | `[0.0, 2500.0]` L/min | Unconfigured/NaN sets `FAULT_FLOW (0x04)`, emits `null`; `consumption_lph` also stays `null` |
| `temperature_c` / `humidity_percent` | DHT22 1-Wire (`GPIO4`, `3.3 V`) | `>= 2000 ms` (DHT22 hardware limit) | `[-40.0, 85.0]` °C, `[0.0, 100.0]` % | `isnan()` or range check sets `FAULT_TEMP (0x08)`, emits `null` |

---

## 6. Firmware Simulation Mode & Serial Commands

With `SIMULATION_MODE 1` in `firmware/esp32_oxyguard/config.h`:
- All JSON payloads set `"is_simulated": true` and Serial output prefixes `[SAMPLE][SIM:<scenario>]`.
- Switching `SIMULATION_MODE 0` sets `"is_simulated": false` (`[SAMPLE][HW:HAL]`) and uses `Hardware*` drivers.
- **USB Serial Commands (`115200` baud):**
  - `s:normal` — Nominal ICU baseline (`O2 ~95.6%`, `P ~7.9 bar`, `Flow ~185 L/m`, `T ~23.4°C`)
  - `s:leak` — Pressure drop (`~3.1 bar`) + elevated flow (`~405 L/m`)
  - `s:purity` — Oxygen purity drop (`~87.5%`)
  - `s:surge` — High demand flow (`~540 L/m`) + warning pressure dip (`~4.3 bar`)
  - `s:overheat` — Elevated temperature (`~41.8°C`)
  - `s:fault` — Single simulated O2 fault (`oxygen_percent: null`, `fault_mask: 1`, `faulted_channels: ["oxygen_percent"]`)
  - `s:allfault` — All essential channels faulted (`null`, `fault_mask: 15`, all 4 channels in `faulted_channels`)

---

## 7. Hardware & Telemetry Test Cases (Expected Outputs)

| ID | Scenario / Condition | Firmware Local State (`LocalSafetyController`) | LED (`GPIO2`) / Buzzer (`GPIO25`) | Flask `POST /api/telemetry` Expected Response |
| :--- | :--- | :--- | :--- | :--- |
| **TC-HW-01** | `s:normal` (`SIMULATION_MODE=1`) | `Normal` | LED Solid ON / Buzzer OFF | `201`, `operational_status: "Normal"`, `sensor_health: "Healthy"`, `is_simulated: true` |
| **TC-HW-02** | `s:surge` (Flow > 500, P ~4.3) | `Warning` | LED 600 ms blink / Buzzer OFF | `201`, `operational_status: "Warning"`, threshold alert logged |
| **TC-HW-03** | `s:leak` (P < 3.5 bar) | `Critical` | LED 200 ms blink / Buzzer ON | `201`, `operational_status: "Critical"`, critical threshold alert logged |
| **TC-HW-04** | `s:purity` (O2 < 90%) | `Critical` | LED 200 ms blink / Buzzer ON | `201`, `operational_status: "Critical"`, critical O2 alert logged |
| **TC-HW-05** | `s:overheat` (Temp > 40°C) | `Critical` | LED 200 ms blink / Buzzer ON | `201`, `operational_status: "Critical"`, critical temperature alert logged |
| **TC-HW-06** | `s:fault` (O2 `null`, `fault_mask=1`) | `Warning` | LED 600 ms blink / Buzzer OFF | `201`, `operational_status: "Normal"`, `sensor_health: "Sensor Fault"`, `oxygen_percent` stored as `NULL`, `sensor_fault` alert logged |
| **TC-HW-07** | `s:allfault` (All `null`, `fault_mask=15`) | `Insufficient Sensor Data` | LED 350 ms fault blink / Buzzer OFF | `201`, `operational_status: "Insufficient Sensor Data"` (never `Normal`), `sensor_health: "All Sensors Faulted"`, critical `sensor_fault` alert logged |
| **TC-HW-08** | Invalid unmarked `null` or `NaN` | N/A (validation guard) | N/A | `400 Bad Request`, nothing persisted to SQLite |
| **TC-HW-09** | Wi-Fi / Backend Offline | Local evaluation continues | LED 1500 ms slow blink (if Normal); local buzzer active if Critical | Buffered in 24-slot ring buffer; flushed via `flushOfflineBuffer()` upon reconnect |
