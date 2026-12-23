#include "telemetry_client.h"
#include <WiFi.h>
#include <HTTPClient.h>
#include <math.h>

#if USE_ARDUINOJSON
#include <ArduinoJson.h>
#endif

void TelemetryClient::begin() {
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    unsigned long start = millis();
    while (WiFi.status() != WL_CONNECTED && (millis() - start) < WIFI_TIMEOUT_MS) {
        delay(250);
    }
}

void TelemetryClient::ensureWiFi() {
    if (WiFi.status() == WL_CONNECTED) return;

    unsigned long now = millis();
    if (now - lastReconnectAttemptMs_ >= WIFI_RECONNECT_INTERVAL_MS) {
        lastReconnectAttemptMs_ = now;
        WiFi.disconnect();
        WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    }
}

bool TelemetryClient::isWiFiConnected() const {
    return WiFi.status() == WL_CONNECTED;
}

size_t TelemetryClient::bufferedCount() const {
    return count_;
}

String TelemetryClient::buildJsonPayload(const SensorReading &r) const {
    auto fmtFloat = [](float val, uint8_t decimals) -> String {
        if (isnan(val)) return String("null");
        return String(val, static_cast<unsigned int>(decimals));
    };

    auto buildFaultChannelsJson = [](uint8_t mask) -> String {
        String arr = "[";
        bool first = true;
        auto appendIf = [&](uint8_t bit, const char *name) {
            if (mask & bit) {
                if (!first) arr += ",";
                arr += "\"";
                arr += name;
                arr += "\"";
                first = false;
            }
        };
        appendIf(FAULT_OXYGEN, "oxygen_percent");
        appendIf(FAULT_PRESSURE, "pressure_bar");
        appendIf(FAULT_FLOW, "flow_lpm");
        appendIf(FAULT_TEMP, "temperature_c");
        arr += "]";
        return arr;
    };

#if USE_ARDUINOJSON
    JsonDocument doc;
    doc["device_id"] = DEVICE_ID;
    doc["ward"] = WARD_NAME;
    doc["firmware_version"] = FIRMWARE_VERSION;
    doc["uptime_ms"] = r.uptimeMs;
    doc["is_simulated"] = r.isSimulated;
    doc["fault_mask"] = r.faultMask;
    JsonArray fc = doc["faulted_channels"].to<JsonArray>();
    if (r.faultMask & FAULT_OXYGEN)   fc.add("oxygen_percent");
    if (r.faultMask & FAULT_PRESSURE) fc.add("pressure_bar");
    if (r.faultMask & FAULT_FLOW)     fc.add("flow_lpm");
    if (r.faultMask & FAULT_TEMP)     fc.add("temperature_c");
    auto setNullableFloat = [&](const char *key, float val) {
        if (isnan(val)) {
            doc[key] = nullptr;
        } else {
            doc[key] = val;
        }
    };
    setNullableFloat("oxygen_percent", r.oxygenPercent);
    setNullableFloat("pressure_bar", r.pressureBar);
    setNullableFloat("flow_lpm", r.flowLpm);
    setNullableFloat("temperature_c", r.temperatureC);
    setNullableFloat("humidity_percent", r.humidityPercent);
    setNullableFloat("consumption_lph", r.consumptionLph);

    String out;
    serializeJson(doc, out);
    return out;
#else
    String faultChannels = buildFaultChannelsJson(r.faultMask);
    char buf[576];
    snprintf(
        buf,
        sizeof(buf),
        "{\"device_id\":\"%s\",\"ward\":\"%s\",\"firmware_version\":\"%s\","
        "\"uptime_ms\":%lu,\"is_simulated\":%s,\"fault_mask\":%u,"
        "\"faulted_channels\":%s,"
        "\"oxygen_percent\":%s,\"pressure_bar\":%s,\"flow_lpm\":%s,"
        "\"temperature_c\":%s,\"humidity_percent\":%s,\"consumption_lph\":%s}",
        DEVICE_ID,
        WARD_NAME,
        FIRMWARE_VERSION,
        r.uptimeMs,
        r.isSimulated ? "true" : "false",
        r.faultMask,
        faultChannels.c_str(),
        fmtFloat(r.oxygenPercent, 2).c_str(),
        fmtFloat(r.pressureBar, 2).c_str(),
        fmtFloat(r.flowLpm, 2).c_str(),
        fmtFloat(r.temperatureC, 2).c_str(),
        fmtFloat(r.humidityPercent, 1).c_str(),
        fmtFloat(r.consumptionLph, 2).c_str()
    );
    return String(buf);
#endif
}

LocalSeverity TelemetryClient::parseClassification(const String &body) const {
    if (body.indexOf("\"operational_status\":\"Insufficient Sensor Data\"") >= 0 ||
        body.indexOf("\"operational_status\": \"Insufficient Sensor Data\"") >= 0 ||
        body.indexOf("\"Unavailable\"") >= 0) {
        return LOCAL_INSUFFICIENT_DATA;
    }
    if (body.indexOf("\"operational_status\":\"Critical\"") >= 0 ||
        body.indexOf("\"operational_status\": \"Critical\"") >= 0) {
        return LOCAL_CRITICAL;
    }
    if (body.indexOf("\"operational_status\":\"Warning\"") >= 0 ||
        body.indexOf("\"operational_status\": \"Warning\"") >= 0) {
        return LOCAL_WARNING;
    }
    if (body.indexOf("\"operational_status\":\"Normal\"") >= 0 ||
        body.indexOf("\"operational_status\": \"Normal\"") >= 0) {
        return LOCAL_NORMAL;
    }
    // Never default an unrecognized status to Normal
    return LOCAL_INSUFFICIENT_DATA;
}

bool TelemetryClient::postReading(const SensorReading &reading, TelemetryResponse &resp) {
    resp = {false, -1, LOCAL_NORMAL, false};
    if (!isWiFiConnected()) return false;

    HTTPClient http;
    String url = String(SERVER_BASE_URL) + String(TELEMETRY_ENDPOINT);
    http.setTimeout(HTTP_TIMEOUT_MS);

    if (!http.begin(url)) {
        return false;
    }

    http.addHeader("Content-Type", "application/json");
    http.addHeader("X-API-Key", DEVICE_API_KEY);

    String payload = buildJsonPayload(reading);
    int code = http.POST(payload);
    resp.httpCode = code;

    if (code >= 200 && code < 300) {
        String body = http.getString();
        resp.success = true;
        resp.serverSeverity = parseClassification(body);
        resp.anomalyDetected = (body.indexOf("\"is_anomaly\":true") >= 0) ||
                               (body.indexOf("\"is_anomaly\": true") >= 0);
    }

    http.end();
    return resp.success;
}

void TelemetryClient::enqueueOffline(const SensorReading &reading) {
    size_t writeIdx = (head_ + count_) % OFFLINE_BUFFER_CAPACITY;
    if (count_ == OFFLINE_BUFFER_CAPACITY) {
        // Overwrite oldest sample when ring buffer is full
        head_ = (head_ + 1) % OFFLINE_BUFFER_CAPACITY;
    } else {
        ++count_;
    }
    buffer_[writeIdx] = reading;
}

void TelemetryClient::flushOfflineBuffer() {
    if (!isWiFiConnected() || count_ == 0) return;

    // Drain up to 4 buffered items per cycle to avoid blocking the main loop
    size_t sent = 0;
    while (count_ > 0 && sent < 4) {
        TelemetryResponse resp{};
        if (!postReading(buffer_[head_], resp)) {
            break;
        }
        head_ = (head_ + 1) % OFFLINE_BUFFER_CAPACITY;
        --count_;
        ++sent;
    }
}

TelemetryResponse TelemetryClient::sendOrBuffer(const SensorReading &reading) {
    TelemetryResponse resp{};
    if (!postReading(reading, resp)) {
        enqueueOffline(reading);
    }
    return resp;
}
