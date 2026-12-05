# OxyGuard AI — Hardware Interface & ESP32 Wiring Design

> **Safety Notice:** Perform all Phase II validation using `SIMULATION_MODE = 1` or a safe non-medical benchtop test rig (e.g., low-pressure air flow / ambient environment). Do not tap into active hospital oxygen pipelines.

---

## 1. Microcontroller & Electrical Constraints

- **Controller:** ESP32 DevKit (3.3 V logic, 12-bit ADC: `0–4095`).
- **Critical Wi-Fi / ADC2 Constraint:** On the ESP32, **ADC2 channels (`GPIO0, 2, 4, 12–15, 25–27`) cannot be read reliably while Wi-Fi is active**. Therefore, every analog sensor channel is mapped strictly to **ADC1 (`GPIO32–GPIO39`)**.
- **3.3 V Input Limit:** ESP32 GPIOs are **not 5 V tolerant**. Any 5 V analog sensor (such as a `0.5–4.5 V` pressure transducer) **must** pass through a calibrated resistor voltage divider (e.g., `10 kΩ / 20 kΩ` scaling `4.5 V` down to `3.0 V`) before reaching an ADC1 pin.

---

## 2. Pin Assignment Table

Defined in `firmware/esp32_oxyguard/config.h`:

| Pin | ESP32 Function | Assigned Role | Sensor / Hardware Status | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `GPIO4` | Digital I/O | `PIN_DHT22` | **DHT22** (Confirmed) | 1-Wire data; add `10 kΩ` pull-up to `3.3 V` if using bare 4-pin module |
| `GPIO34` | `ADC1_CH6` (Input only) | `PIN_OXYGEN_ADC` | O2 Concentration (Model TBD) | Analog HAL option; no internal pull-up |
| `GPIO35` | `ADC1_CH7` (Input only) | `PIN_PRESSURE_ADC` | Pressure Sensor (Model TBD) | Analog HAL option; use voltage divider if > 3.3 V |
| `GPIO27` | Digital ISR | `PIN_FLOW_PULSE` | Flow Sensor (Model TBD) | Pulse-counting Hall-effect HAL option (`IRAM_ATTR`) |
| `GPIO32` | `ADC1_CH4` | `PIN_FLOW_ADC` | Flow Sensor (Model TBD) | Alternative analog flow HAL option |
| `GPIO21` | `I2C SDA` | `PIN_I2C_SDA` | Shared I2C Bus | Available for I2C O2 / pressure / mass-flow sensors |
| `GPIO22` | `I2C SCL` | `PIN_I2C_SCL` | Shared I2C Bus | Pull-up resistors (`4.7 kΩ`) if not on breakout |
| `GPIO25` | Digital Out | `PIN_BUZZER` | Local Safety Buzzer | Active during `Critical` local/server state |
| `GPIO2` | Digital Out | `PIN_STATUS_LED` | Built-in Status LED | Solid = Normal, Blink = Warning/Critical/Offline |

---

## 3. Sensor Abstraction Layer (HAL)

Implemented in `firmware/esp32_oxyguard/sensors.h` and `sensors.cpp`:

- **Temperature & Humidity (`ITemperatureSensor`):**
  - `SimulatedDht22Sensor` when `SIMULATION_MODE == 1`.
  - `HardwareDht22Sensor` when `SIMULATION_MODE == 0` and `ENABLE_DHT22_HARDWARE == 1` (validates `isnan()` and physical range `-40°C..80°C`, `0%..100%`).
- **Oxygen Concentration (`IOxygenSensor`):**
  - Model intentionally unassumed. `HardwareOxygenSensorStub` returns `SENSOR_NOT_CONFIGURED` until the physical sensor (analog electrochemical, I2C, or UART) is selected and its transfer curve is calibrated.
- **Line Pressure (`IPressureSensor`):**
  - Model intentionally unassumed. `HardwarePressureSensorStub` isolates ADC/I2C conversion so swapping transducers requires editing only `HardwarePressureSensorStub::readBar()`.
- **Flow Rate (`IFlowSensor`):**
  - Model intentionally unassumed. `HardwareFlowSensorStub` supports either pulse-per-liter ISR calibration or analog/I2C flow conversion.

---

## 4. Safe Simulation & Bench Testing Modes

1. **Compile-Time Simulation (`SIMULATION_MODE = 1`):**
   - Enabled by default in `config.h`.
   - Compiles cleanly in Arduino IDE without external libraries (`ENABLE_DHT22_HARDWARE = 0`, `USE_ARDUINOJSON = 0`).
2. **Interactive Fault Injection via USB Serial (`115200` baud):**
   - Send `s:normal` — Baseline nominal ward readings (`O2 ~95.6%`, `P ~7.9 bar`, `Flow ~390 L/m`, `T ~23.4°C`)
   - Send `s:leak` — Simulates pressure drop (`~3.1 bar`) + elevated flow
   - Send `s:purity` — Simulates oxygen purity drop (`~87.5%`)
   - Send `s:surge` — Simulates high ward flow demand (`~540 L/m`) + pressure dip
   - Send `s:overheat` — Simulates elevated ambient/line temperature (`~41.8°C`)
3. **Enabling Physical DHT22 Later:**
   - Install `DHT sensor library` + `Adafruit Unified Sensor` in Arduino IDE.
   - Set `SIMULATION_MODE 0` and `ENABLE_DHT22_HARDWARE 1` in `config.h`.
