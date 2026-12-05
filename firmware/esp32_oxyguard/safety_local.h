#ifndef OXYGUARD_SAFETY_LOCAL_H
#define OXYGUARD_SAFETY_LOCAL_H

#include "sensors.h"

enum LocalSeverity : uint8_t {
    LOCAL_NORMAL = 0,
    LOCAL_WARNING = 1,
    LOCAL_CRITICAL = 2,
    LOCAL_INSUFFICIENT_DATA = 3
};

class LocalSafetyController {
public:
    void begin();
    LocalSeverity evaluate(const SensorReading &reading);
    void setBackendOnline(bool online);
    void setServerSeverityOverride(LocalSeverity severity);
    void updateIndicators(); // Non-blocking LED & buzzer update
    const char* severityLabel(LocalSeverity sev) const;

private:
    LocalSeverity localSeverity_ = LOCAL_NORMAL;
    LocalSeverity serverSeverity_ = LOCAL_NORMAL;
    bool backendOnline_ = false;
    unsigned long lastToggleMs_ = 0;
    bool ledState_ = false;
};

#endif // OXYGUARD_SAFETY_LOCAL_H
