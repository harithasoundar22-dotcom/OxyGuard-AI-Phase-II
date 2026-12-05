#ifndef OXYGUARD_TELEMETRY_CLIENT_H
#define OXYGUARD_TELEMETRY_CLIENT_H

#include "config.h"
#include "sensors.h"
#include "safety_local.h"

struct TelemetryResponse {
    bool success;
    int httpCode;
    LocalSeverity serverSeverity;
    bool anomalyDetected;
};

class TelemetryClient {
public:
    void begin();
    void ensureWiFi();
    bool isWiFiConnected() const;
    TelemetryResponse sendOrBuffer(const SensorReading &reading);
    void flushOfflineBuffer();
    size_t bufferedCount() const;

private:
    bool postReading(const SensorReading &reading, TelemetryResponse &resp);
    void enqueueOffline(const SensorReading &reading);
    String buildJsonPayload(const SensorReading &reading) const;
    LocalSeverity parseClassification(const String &body) const;

    SensorReading buffer_[OFFLINE_BUFFER_CAPACITY]{};
    size_t head_ = 0;
    size_t count_ = 0;
    unsigned long lastReconnectAttemptMs_ = 0;
};

#endif // OXYGUARD_TELEMETRY_CLIENT_H
