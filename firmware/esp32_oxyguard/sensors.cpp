#include "sensors.h"
#include "config.h"
#include <math.h>

#if ENABLE_DHT22_HARDWARE
#include <DHT.h>
static DHT dhtSensor(PIN_DHT22, DHT22);
#endif

namespace {

// ----------------------------------------------------------------------------
// Simulated Sensor Drivers (Active when SIMULATION_MODE == 1)
// Generates realistic hospital benchtop test profiles without hardware risk.
// ----------------------------------------------------------------------------

class SimulatedOxygenSensor : public IOxygenSensor {
public:
    explicit SimulatedOxygenSensor(const SimScenario &scenario, const unsigned long &step)
        : scenario_(scenario), step_(step) {}

    bool begin() override { return true; }

    float readPercent(SensorHealth &healthOut) override {
        if (scenario_ == SIM_SENSOR_FAULT || scenario_ == SIM_ALL_FAULTED) {
            healthOut = SENSOR_FAULT_NAN;
            return NAN;
        }
        healthOut = SENSOR_SIMULATED;
        float wave = 0.25f * sinf(step_ * 0.15f);
        if (scenario_ == SIM_PURITY_DROP) {
            return 87.5f + wave; // Triggers Critical purity drop (< 90%)
        }
        return 95.6f + wave;
    }

private:
    const SimScenario &scenario_;
    const unsigned long &step_;
};

class SimulatedPressureSensor : public IPressureSensor {
public:
    explicit SimulatedPressureSensor(const SimScenario &scenario, const unsigned long &step)
        : scenario_(scenario), step_(step) {}

    bool begin() override { return true; }

    float readBar(SensorHealth &healthOut) override {
        if (scenario_ == SIM_ALL_FAULTED) {
            healthOut = SENSOR_FAULT_NAN;
            return NAN;
        }
        healthOut = SENSOR_SIMULATED;
        float wave = 0.08f * cosf(step_ * 0.20f);
        if (scenario_ == SIM_LEAK_PRESSURE_DROP) {
            return 3.1f + wave; // Triggers Critical low pressure (< 3.5 bar)
        }
        if (scenario_ == SIM_DEMAND_SURGE) {
            return 4.3f + wave; // Warning pressure dip under high demand
        }
        return 7.9f + wave;
    }

private:
    const SimScenario &scenario_;
    const unsigned long &step_;
};

class SimulatedFlowSensor : public IFlowSensor {
public:
    explicit SimulatedFlowSensor(const SimScenario &scenario, const unsigned long &step)
        : scenario_(scenario), step_(step) {}

    bool begin() override { return true; }

    float readLpm(SensorHealth &healthOut) override {
        if (scenario_ == SIM_ALL_FAULTED) {
            healthOut = SENSOR_FAULT_NAN;
            return NAN;
        }
        healthOut = SENSOR_SIMULATED;
        float wave = 8.0f * sinf(step_ * 0.12f);
        if (scenario_ == SIM_DEMAND_SURGE) {
            return 540.0f + wave; // High ward surge (> 500 L/min)
        }
        if (scenario_ == SIM_LEAK_PRESSURE_DROP) {
            return 405.0f + wave; // Elevated flow during leak
        }
        return 185.0f + wave; // Matches ICU baseline in config.py / esp32_sim.py
    }

private:
    const SimScenario &scenario_;
    const unsigned long &step_;
};

class SimulatedDht22Sensor : public ITemperatureSensor {
public:
    explicit SimulatedDht22Sensor(const SimScenario &scenario, const unsigned long &step)
        : scenario_(scenario), step_(step) {}

    bool begin() override { return true; }

    bool readTempHumidity(float &tempC, float &humidityPct, SensorHealth &healthOut) override {
        if (scenario_ == SIM_ALL_FAULTED) {
            healthOut = SENSOR_FAULT_NAN;
            tempC = NAN;
            humidityPct = NAN;
            return false;
        }
        healthOut = SENSOR_SIMULATED;
        float wave = 0.3f * sinf(step_ * 0.10f);
        humidityPct = 48.0f + wave * 2.0f;
        if (scenario_ == SIM_OVERHEAT) {
            tempC = 41.8f + wave; // Triggers Critical high temperature (> 40 C)
        } else {
            tempC = 23.4f + wave;
        }
        return true;
    }

private:
    const SimScenario &scenario_;
    const unsigned long &step_;
};

// ----------------------------------------------------------------------------
// Hardware Drivers (Active when SIMULATION_MODE == 0)
// O2, Pressure, and Flow models are intentionally unassumed (TBD stubs).
// ----------------------------------------------------------------------------

class HardwareOxygenSensorStub : public IOxygenSensor {
public:
    bool begin() override {
        // TODO: Initialize chosen O2 sensor interface (ADC1 / I2C / UART2)
        return false;
    }

    float readPercent(SensorHealth &healthOut) override {
        // TODO: Implement voltage/I2C/UART conversion for finalized O2 sensor model.
        // Example ADC1 read placeholder: int raw = analogRead(PIN_OXYGEN_ADC);
        healthOut = SENSOR_NOT_CONFIGURED;
        return NAN;
    }
};

class HardwarePressureSensorStub : public IPressureSensor {
public:
    bool begin() override {
        // TODO: Initialize chosen pressure transducer (ADC1 with voltage divider or I2C)
        return false;
    }

    float readBar(SensorHealth &healthOut) override {
        // TODO: Map calibrated transducer output to bar once model is finalized.
        healthOut = SENSOR_NOT_CONFIGURED;
        return NAN;
    }
};

class HardwareFlowSensorStub : public IFlowSensor {
public:
    bool begin() override {
        // TODO: Attach pulse ISR on PIN_FLOW_PULSE or initialize I2C/ADC1 flow sensor
        return false;
    }

    float readLpm(SensorHealth &healthOut) override {
        // TODO: Convert pulse frequency / voltage / I2C register to L/min.
        healthOut = SENSOR_NOT_CONFIGURED;
        return NAN;
    }
};

class HardwareDht22Sensor : public ITemperatureSensor {
public:
    bool begin() override {
#if ENABLE_DHT22_HARDWARE
        dhtSensor.begin();
        return true;
#else
        return false;
#endif
    }

    bool readTempHumidity(float &tempC, float &humidityPct, SensorHealth &healthOut) override {
#if ENABLE_DHT22_HARDWARE
        float t = dhtSensor.readTemperature();
        float h = dhtSensor.readHumidity();
        if (isnan(t) || isnan(h)) {
            healthOut = SENSOR_FAULT_NAN;
            tempC = NAN;
            humidityPct = NAN;
            return false;
        }
        if (t < -40.0f || t > 80.0f || h < 0.0f || h > 100.0f) {
            healthOut = SENSOR_FAULT_RANGE;
            tempC = t;
            humidityPct = h;
            return false;
        }
        tempC = t;
        humidityPct = h;
        healthOut = SENSOR_OK;
        return true;
#else
        healthOut = SENSOR_NOT_CONFIGURED;
        tempC = NAN;
        humidityPct = NAN;
        return false;
#endif
    }
};

} // namespace

// Active driver bindings selected at compile time via SIMULATION_MODE
static SimScenario g_scenario = SIM_NORMAL;
static unsigned long g_simStep = 0;

#if SIMULATION_MODE
static SimulatedOxygenSensor   g_oxygenDriver(g_scenario, g_simStep);
static SimulatedPressureSensor g_pressureDriver(g_scenario, g_simStep);
static SimulatedFlowSensor     g_flowDriver(g_scenario, g_simStep);
static SimulatedDht22Sensor    g_tempDriver(g_scenario, g_simStep);
#else
static HardwareOxygenSensorStub   g_oxygenDriver;
static HardwarePressureSensorStub g_pressureDriver;
static HardwareFlowSensorStub     g_flowDriver;
static HardwareDht22Sensor        g_tempDriver;
#endif

void SensorManager::begin() {
    g_oxygenDriver.begin();
    g_pressureDriver.begin();
    g_flowDriver.begin();
    g_tempDriver.begin();
}

void SensorManager::setSimScenario(SimScenario scenario) {
    currentScenario_ = scenario;
    g_scenario = scenario;
}

SimScenario SensorManager::getSimScenario() const {
    return currentScenario_;
}

const char* SensorManager::scenarioName() const {
    switch (currentScenario_) {
        case SIM_LEAK_PRESSURE_DROP: return "leak";
        case SIM_PURITY_DROP:        return "purity_drop";
        case SIM_DEMAND_SURGE:       return "demand_surge";
        case SIM_OVERHEAT:           return "overheat";
        case SIM_SENSOR_FAULT:       return "sensor_fault";
        case SIM_ALL_FAULTED:        return "all_faulted";
        default:                     return "normal";
    }
}

SensorReading SensorManager::readAll() {
    g_simStep = ++simStep_;

    SensorReading r{};
    r.uptimeMs = millis();
    r.isSimulated = (SIMULATION_MODE == 1);
    r.faultMask = FAULT_NONE;

    r.oxygenPercent = g_oxygenDriver.readPercent(r.oxygenHealth);
    if (r.oxygenHealth >= SENSOR_FAULT_NAN) r.faultMask |= FAULT_OXYGEN;

    r.pressureBar = g_pressureDriver.readBar(r.pressureHealth);
    if (r.pressureHealth >= SENSOR_FAULT_NAN) r.faultMask |= FAULT_PRESSURE;

    r.flowLpm = g_flowDriver.readLpm(r.flowHealth);
    if (r.flowHealth >= SENSOR_FAULT_NAN) r.faultMask |= FAULT_FLOW;

    if (!g_tempDriver.readTempHumidity(r.temperatureC, r.humidityPercent, r.tempHealth)) {
        r.faultMask |= FAULT_TEMP;
    }

    // Derived hourly consumption estimate; keep NAN when flow is unavailable (never coerce to 0)
    r.consumptionLph = isnan(r.flowLpm) ? NAN : (r.flowLpm * 0.92f);
    return r;
}
