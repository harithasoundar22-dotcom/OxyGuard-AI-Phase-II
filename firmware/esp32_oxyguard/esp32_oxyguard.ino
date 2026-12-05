// ============================================================================
// OxyGuard AI - ESP32 Telemetry & Safety Firmware (Phase II Skeleton)
// Target: ESP32 DevKit (Arduino IDE C++)
// Note: Keep SIMULATION_MODE = 1 in config.h for safe benchtop testing.
// ============================================================================

#include "config.h"
#include "sensors.h"
#include "safety_local.h"
#include "telemetry_client.h"

SensorManager         sensorManager;
LocalSafetyController safetyController;
TelemetryClient       telemetryClient;

SensorReading lastReading{};
unsigned long lastSampleMs = 0;
unsigned long lastPostMs   = 0;

void handleSerialCommands() {
    if (!Serial.available()) return;

    String cmd = Serial.readStringUntil('\n');
    cmd.trim();

    if (cmd == "s:normal") {
        sensorManager.setSimScenario(SIM_NORMAL);
    } else if (cmd == "s:leak") {
        sensorManager.setSimScenario(SIM_LEAK_PRESSURE_DROP);
    } else if (cmd == "s:purity") {
        sensorManager.setSimScenario(SIM_PURITY_DROP);
    } else if (cmd == "s:surge") {
        sensorManager.setSimScenario(SIM_DEMAND_SURGE);
    } else if (cmd == "s:overheat") {
        sensorManager.setSimScenario(SIM_OVERHEAT);
    } else if (cmd == "s:fault") {
        sensorManager.setSimScenario(SIM_SENSOR_FAULT);
    } else if (cmd == "s:allfault") {
        sensorManager.setSimScenario(SIM_ALL_FAULTED);
    } else {
        Serial.println("[CMD] Use: s:normal | s:leak | s:purity | s:surge | s:overheat | s:fault | s:allfault");
        return;
    }

    Serial.print("[SIM] Scenario switched to: ");
    Serial.println(sensorManager.scenarioName());
}

void setup() {
    Serial.begin(115200);
    delay(300);

    Serial.println("\n=== OxyGuard AI ESP32 Firmware (Phase II) ===");
    Serial.print("Device: ");
    Serial.print(DEVICE_ID);
    Serial.print(" | Ward: ");
    Serial.print(WARD_NAME);
    Serial.print(" | Mode: ");
    Serial.println(SIMULATION_MODE ? "SIMULATION" : "HARDWARE_HAL");

    sensorManager.begin();
    safetyController.begin();
    telemetryClient.begin();

    // Take initial baseline reading before first telemetry interval
    lastReading = sensorManager.readAll();
    safetyController.evaluate(lastReading);
}

static void printFloatOrFault(const char *label, float val, const char *unit) {
    Serial.print(label);
    if (isnan(val)) {
        Serial.print("FAULT/NULL ");
    } else {
        Serial.print(val, 2);
        Serial.print(unit);
        Serial.print(" ");
    }
}

void loop() {
    unsigned long now = millis();

    handleSerialCommands();
    telemetryClient.ensureWiFi();
    safetyController.updateIndicators();

    // 1. Sample sensors & run local safety guardrails
    if (now - lastSampleMs >= SENSOR_SAMPLE_INTERVAL_MS) {
        lastSampleMs = now;
        lastReading = sensorManager.readAll();
        LocalSeverity localSev = safetyController.evaluate(lastReading);

        Serial.print(lastReading.isSimulated ? "[SAMPLE][SIM:" : "[SAMPLE][HW:");
        Serial.print(lastReading.isSimulated ? sensorManager.scenarioName() : "HAL");
        Serial.print("] ");
        printFloatOrFault("O2=", lastReading.oxygenPercent, "%");
        printFloatOrFault("P=", lastReading.pressureBar, "bar");
        printFloatOrFault("Flow=", lastReading.flowLpm, "L/m");
        printFloatOrFault("T=", lastReading.temperatureC, "C");
        Serial.printf(
            "Fault=0x%02X Local=%s\n",
            lastReading.faultMask,
            safetyController.severityLabel(localSev)
        );
    }

    // 2. Transmit telemetry (or buffer offline) & flush backlog when connected
    if (now - lastPostMs >= TELEMETRY_POST_INTERVAL_MS) {
        lastPostMs = now;

        if (telemetryClient.isWiFiConnected()) {
            telemetryClient.flushOfflineBuffer();
        }

        TelemetryResponse resp = telemetryClient.sendOrBuffer(lastReading);
        safetyController.setBackendOnline(resp.success);

        if (resp.success) {
            safetyController.setServerSeverityOverride(resp.serverSeverity);
            Serial.printf(
                "[HTTP] POST %d | Server=%s | Anomaly=%s\n",
                resp.httpCode,
                safetyController.severityLabel(resp.serverSeverity),
                resp.anomalyDetected ? "YES" : "NO"
            );
        } else {
            Serial.printf(
                "[HTTP] Offline/Failed (code=%d). Buffered=%u\n",
                resp.httpCode,
                static_cast<unsigned int>(telemetryClient.bufferedCount())
            );
        }
    }
}
