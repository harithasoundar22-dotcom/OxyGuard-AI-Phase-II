#ifndef OXYGUARD_SENSORS_H
#define OXYGUARD_SENSORS_H

#include <Arduino.h>

// Health state per sensor channel
enum SensorHealth : uint8_t {
    SENSOR_OK = 0,
    SENSOR_SIMULATED = 1,
    SENSOR_FAULT_NAN = 2,
    SENSOR_FAULT_RANGE = 3,
    SENSOR_NOT_CONFIGURED = 4
};

// Bitmask flags for quick payload diagnostics
enum FaultMaskBits : uint8_t {
    FAULT_NONE     = 0,
    FAULT_OXYGEN   = (1 << 0),
    FAULT_PRESSURE = (1 << 1),
    FAULT_FLOW     = (1 << 2),
    FAULT_TEMP     = (1 << 3)
};

// Simulation scenario selector for safe benchtop / serial-triggered fault testing
enum SimScenario : uint8_t {
    SIM_NORMAL = 0,
    SIM_LEAK_PRESSURE_DROP = 1,
    SIM_PURITY_DROP = 2,
    SIM_DEMAND_SURGE = 3,
    SIM_OVERHEAT = 4,
    SIM_SENSOR_FAULT = 5,
    SIM_ALL_FAULTED = 6
};

// Unified telemetry reading produced by either physical HAL drivers or simulator
struct SensorReading {
    float oxygenPercent;
    float pressureBar;
    float flowLpm;
    float temperatureC;
    float humidityPercent;
    float consumptionLph;
    unsigned long uptimeMs;
    bool isSimulated;
    uint8_t faultMask;
    SensorHealth oxygenHealth;
    SensorHealth pressureHealth;
    SensorHealth flowHealth;
    SensorHealth tempHealth;
};

// ----------------------------------------------------------------------------
// Model-Agnostic Sensor Abstraction Interfaces (HAL)
// Concrete implementations for O2, pressure, and flow will be bound once
// physical sensor models are finalized.
// ----------------------------------------------------------------------------

class IOxygenSensor {
public:
    virtual ~IOxygenSensor() = default;
    virtual bool begin() = 0;
    virtual float readPercent(SensorHealth &healthOut) = 0;
};

class IPressureSensor {
public:
    virtual ~IPressureSensor() = default;
    virtual bool begin() = 0;
    virtual float readBar(SensorHealth &healthOut) = 0;
};

class IFlowSensor {
public:
    virtual ~IFlowSensor() = default;
    virtual bool begin() = 0;
    virtual float readLpm(SensorHealth &healthOut) = 0;
};

class ITemperatureSensor {
public:
    virtual ~ITemperatureSensor() = default;
    virtual bool begin() = 0;
    virtual bool readTempHumidity(float &tempC, float &humidityPct, SensorHealth &healthOut) = 0;
};

// Facade managing active drivers + simulation mode
class SensorManager {
public:
    void begin();
    SensorReading readAll();
    void setSimScenario(SimScenario scenario);
    SimScenario getSimScenario() const;
    const char* scenarioName() const;

private:
    SimScenario currentScenario_ = SIM_NORMAL;
    unsigned long simStep_ = 0;
};

#endif // OXYGUARD_SENSORS_H
