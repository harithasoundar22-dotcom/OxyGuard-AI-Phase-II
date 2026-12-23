
#include "safety_local.h"
#include "config.h"
#include <math.h>

void LocalSafetyController::begin() {
    pinMode(PIN_STATUS_LED, OUTPUT);
    pinMode(PIN_BUZZER, OUTPUT);

    digitalWrite(PIN_STATUS_LED, LOW);
    digitalWrite(PIN_BUZZER, LOW);
}

LocalSeverity LocalSafetyController::evaluate(const SensorReading &r) {

    // All four essential sensors unavailable
    if (isnan(r.oxygenPercent) &&
        isnan(r.pressureBar) &&
        isnan(r.flowLpm) &&
        isnan(r.temperatureC)) {

        localSeverity_ = LOCAL_INSUFFICIENT_DATA;
        return LOCAL_INSUFFICIENT_DATA;
    }

    LocalSeverity sev = LOCAL_NORMAL;

    // Partial sensor fault
    if (r.faultMask != FAULT_NONE) {
        sev = LOCAL_WARNING;
    }

    // Oxygen safety evaluation
    if (!isnan(r.oxygenPercent)) {
        if (r.oxygenPercent < THRESH_OXYGEN_MIN_CRITICAL) {
            sev = LOCAL_CRITICAL;
        }
        else if (r.oxygenPercent < THRESH_OXYGEN_MIN_WARNING &&
                 sev < LOCAL_WARNING) {
            sev = LOCAL_WARNING;
        }
    }

    // Pressure safety evaluation
    if (!isnan(r.pressureBar)) {
        if (r.pressureBar < THRESH_PRESSURE_MIN_CRITICAL ||
            r.pressureBar > THRESH_PRESSURE_MAX_CRITICAL) {

            sev = LOCAL_CRITICAL;
        }
        else if (r.pressureBar < THRESH_PRESSURE_MIN_WARNING &&
                 sev < LOCAL_WARNING) {
            sev = LOCAL_WARNING;
        }
    }

    // Temperature safety evaluation
    if (!isnan(r.temperatureC)) {
        if (r.temperatureC > THRESH_TEMP_MAX_CRITICAL) {
            sev = LOCAL_CRITICAL;
        }
        else if (r.temperatureC > THRESH_TEMP_MAX_WARNING &&
                 sev < LOCAL_WARNING) {
            sev = LOCAL_WARNING;
        }
    }

    // Flow safety evaluation
    if (!isnan(r.flowLpm)) {
        if (r.flowLpm > THRESH_FLOW_MAX_CRITICAL) {
            sev = LOCAL_CRITICAL;
        }
        else if (r.flowLpm > THRESH_FLOW_MAX_WARNING &&
                 sev < LOCAL_WARNING) {
            sev = LOCAL_WARNING;
        }
    }

    localSeverity_ = sev;
    return sev;
}

void LocalSafetyController::setBackendOnline(bool online) {
    backendOnline_ = online;
}

void LocalSafetyController::setServerSeverityOverride(LocalSeverity severity) {
    serverSeverity_ = severity;
}

void LocalSafetyController::updateIndicators() {

    // Use the more severe status from local and backend evaluation
    LocalSeverity effective =
        (localSeverity_ > serverSeverity_)
        ? localSeverity_
        : serverSeverity_;

    unsigned long now = millis();

    if (effective == LOCAL_CRITICAL) {

        // Critical alert: intermittent buzzer and flashing LED
        if (now - lastToggleMs_ >= 200UL) {

            lastToggleMs_ = now;
            ledState_ = !ledState_;

            digitalWrite(
                PIN_STATUS_LED,
                ledState_ ? HIGH : LOW
            );

            if (ledState_) {
                tone(PIN_BUZZER, 2000);
            }
            else {
                noTone(PIN_BUZZER);
            }
        }
    }

    else if (effective == LOCAL_INSUFFICIENT_DATA) {

        // Insufficient sensor data: buzzer remains silent
        noTone(PIN_BUZZER);

        if (now - lastToggleMs_ >= 350UL) {

            lastToggleMs_ = now;
            ledState_ = !ledState_;

            digitalWrite(
                PIN_STATUS_LED,
                ledState_ ? HIGH : LOW
            );
        }
    }

    else if (effective == LOCAL_WARNING) {

        // Warning: LED flashes, buzzer remains silent
        noTone(PIN_BUZZER);

        if (now - lastToggleMs_ >= 600UL) {

            lastToggleMs_ = now;
            ledState_ = !ledState_;

            digitalWrite(
                PIN_STATUS_LED,
                ledState_ ? HIGH : LOW
            );
        }
    }

    else if (!backendOnline_) {

        // Backend offline: slow LED heartbeat
        noTone(PIN_BUZZER);

        if (now - lastToggleMs_ >= 1500UL) {

            lastToggleMs_ = now;
            ledState_ = !ledState_;

            digitalWrite(
                PIN_STATUS_LED,
                ledState_ ? HIGH : LOW
            );
        }
    }

    else {

        // Normal operation
        noTone(PIN_BUZZER);
        digitalWrite(PIN_STATUS_LED, HIGH);
    }
}

const char* LocalSafetyController::severityLabel(LocalSeverity sev) const {

    switch (sev) {

        case LOCAL_INSUFFICIENT_DATA:
            return "Insufficient Sensor Data";

        case LOCAL_CRITICAL:
            return "Critical";

        case LOCAL_WARNING:
            return "Warning";

        default:
            return "Normal";
    }
}
