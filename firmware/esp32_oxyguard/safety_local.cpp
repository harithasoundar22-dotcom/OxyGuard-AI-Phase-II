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
    // If all 4 essential channels are unavailable/faulted, never report Normal
    if (isnan(r.oxygenPercent) && isnan(r.pressureBar) &&
        isnan(r.flowLpm) && isnan(r.temperatureC)) {
        localSeverity_ = LOCAL_INSUFFICIENT_DATA;
        return LOCAL_INSUFFICIENT_DATA;
    }

    LocalSeverity sev = LOCAL_NORMAL;

    // Any partial sensor fault (simulated or hardware) escalates at least to Warning
    if (r.faultMask != FAULT_NONE) {
        sev = LOCAL_WARNING;
    }

    if (!isnan(r.oxygenPercent)) {
        if (r.oxygenPercent < THRESH_OXYGEN_MIN_CRITICAL) {
            sev = LOCAL_CRITICAL;
        } else if (r.oxygenPercent < THRESH_OXYGEN_MIN_WARNING && sev < LOCAL_WARNING) {
            sev = LOCAL_WARNING;
        }
    }

    if (!isnan(r.pressureBar)) {
        if (r.pressureBar < THRESH_PRESSURE_MIN_CRITICAL ||
            r.pressureBar > THRESH_PRESSURE_MAX_CRITICAL) {
            sev = LOCAL_CRITICAL;
        } else if (r.pressureBar < THRESH_PRESSURE_MIN_WARNING && sev < LOCAL_WARNING) {
            sev = LOCAL_WARNING;
        }
    }

    if (!isnan(r.temperatureC)) {
        if (r.temperatureC > THRESH_TEMP_MAX_CRITICAL) {
            sev = LOCAL_CRITICAL;
        } else if (r.temperatureC > THRESH_TEMP_MAX_WARNING && sev < LOCAL_WARNING) {
            sev = LOCAL_WARNING;
        }
    }

    if (!isnan(r.flowLpm)) {
        if (r.flowLpm > THRESH_FLOW_MAX_CRITICAL) {
            sev = LOCAL_CRITICAL;
        } else if (r.flowLpm > THRESH_FLOW_MAX_WARNING && sev < LOCAL_WARNING) {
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
    LocalSeverity effective = (localSeverity_ > serverSeverity_) ? localSeverity_ : serverSeverity_;
    unsigned long now = millis();

    if (effective == LOCAL_CRITICAL) {
        // Fast blink + intermittent buzzer alert
        if (now - lastToggleMs_ >= 200UL) {
            lastToggleMs_ = now;
            ledState_ = !ledState_;
            digitalWrite(PIN_STATUS_LED, ledState_ ? HIGH : LOW);
            digitalWrite(PIN_BUZZER, ledState_ ? HIGH : LOW);
        }
    } else if (effective == LOCAL_INSUFFICIENT_DATA) {
        // Distinct rapid fault blink (350ms), buzzer silent (sensor unavailable)
        digitalWrite(PIN_BUZZER, LOW);
        if (now - lastToggleMs_ >= 350UL) {
            lastToggleMs_ = now;
            ledState_ = !ledState_;
            digitalWrite(PIN_STATUS_LED, ledState_ ? HIGH : LOW);
        }
    } else if (effective == LOCAL_WARNING) {
        // Medium blink, buzzer silent
        digitalWrite(PIN_BUZZER, LOW);
        if (now - lastToggleMs_ >= 600UL) {
            lastToggleMs_ = now;
            ledState_ = !ledState_;
            digitalWrite(PIN_STATUS_LED, ledState_ ? HIGH : LOW);
        }
    } else if (!backendOnline_) {
        // Slow heartbeat blink indicating offline buffering
        digitalWrite(PIN_BUZZER, LOW);
        if (now - lastToggleMs_ >= 1500UL) {
            lastToggleMs_ = now;
            ledState_ = !ledState_;
            digitalWrite(PIN_STATUS_LED, ledState_ ? HIGH : LOW);
        }
    } else {
        digitalWrite(PIN_BUZZER, LOW);
        digitalWrite(PIN_STATUS_LED, HIGH);
    }
}

const char* LocalSafetyController::severityLabel(LocalSeverity sev) const {
    switch (sev) {
        case LOCAL_INSUFFICIENT_DATA: return "Insufficient Sensor Data";
        case LOCAL_CRITICAL:          return "Critical";
        case LOCAL_WARNING:           return "Warning";
        default:                      return "Normal";
    }
}
