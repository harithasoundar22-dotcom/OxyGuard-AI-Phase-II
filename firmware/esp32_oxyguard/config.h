#ifndef OXYGUARD_CONFIG_H
#define OXYGUARD_CONFIG_H

// ============================================================================
// OxyGuard AI - ESP32 Firmware Configuration (Phase II)
// SAFETY NOTICE: Keep SIMULATION_MODE = 1 for benchtop / dry testing.
// Never connect prototype hardware directly to hospital medical oxygen lines.
// ============================================================================

// --- Operating Mode ---
// 1 = Simulated sensor waveforms (safe default before physical sensors are wired)
// 0 = Physical sensor drivers via Hardware Abstraction Layer (HAL)
#define SIMULATION_MODE 1

// Set to 1 once Adafruit "DHT sensor library" is installed and DHT22 is wired
#define ENABLE_DHT22_HARDWARE 0

// Set to 1 to use ArduinoJson library; 0 uses built-in snprintf/lightweight parser
#define USE_ARDUINOJSON 0

// --- Device Identity ---
#define DEVICE_ID        "ESP32-ICU-01"
#define WARD_NAME        "ICU"
#define FIRMWARE_VERSION "0.2.0-phase2"

// --- Wi-Fi Credentials (replace before flashing hardware) ---
#define WIFI_SSID        "YOUR_WIFI_SSID"
#define WIFI_PASSWORD    "YOUR_WIFI_PASSWORD"
#define WIFI_TIMEOUT_MS  15000UL

// --- Flask Backend Endpoint ---
#define SERVER_BASE_URL     "http://192.168.1.100:5000"
#define TELEMETRY_ENDPOINT  "/api/telemetry"
#define DEVICE_API_KEY      "dev-oxyguard-key-change-me"
#define HTTP_TIMEOUT_MS     5000UL

// --- Sampling & Transmission Intervals ---
#define SENSOR_SAMPLE_INTERVAL_MS   2000UL
#define TELEMETRY_POST_INTERVAL_MS  5000UL
#define WIFI_RECONNECT_INTERVAL_MS  10000UL

// --- Offline Ring Buffer ---
#define OFFLINE_BUFFER_CAPACITY 24

// --- ESP32 Pin Assignments ---
// NOTE: ADC2 pins cannot be used reliably while Wi-Fi is active.
// All analog inputs MUST use ADC1 pins (GPIO32 - GPIO39).
#define PIN_DHT22         4    // Digital 1-Wire (10k pull-up to 3.3V if bare sensor)
#define PIN_OXYGEN_ADC    34   // ADC1_CH6 (input-only) - O2 sensor HAL placeholder
#define PIN_PRESSURE_ADC  35   // ADC1_CH7 (input-only) - Pressure sensor HAL placeholder
#define PIN_FLOW_PULSE    27   // Digital ISR / pulse pin - Flow sensor HAL placeholder
#define PIN_FLOW_ADC      32   // ADC1_CH4 - Alternative analog flow HAL placeholder
#define PIN_I2C_SDA       21   // Shared I2C SDA (for future I2C O2/pressure/flow models)
#define PIN_I2C_SCL       22   // Shared I2C SCL
#define PIN_BUZZER        25   // Local safety buzzer (active high / PWM)
#define PIN_STATUS_LED    2    // Built-in status LED on most ESP32 DevKit boards

// --- Local Edge Safety Thresholds (Fallback when backend is unreachable) ---
// NOTE: PROTOTYPE DEMONSTRATION VALUES - NOT CLINICALLY VALIDATED.
#define THRESH_OXYGEN_MIN_CRITICAL    90.0f  // % O2
#define THRESH_OXYGEN_MIN_WARNING     93.0f  // % O2
#define THRESH_PRESSURE_MIN_CRITICAL   3.5f  // bar
#define THRESH_PRESSURE_MIN_WARNING    4.5f  // bar
#define THRESH_PRESSURE_MAX_CRITICAL  15.0f  // bar
#define THRESH_TEMP_MAX_WARNING       35.0f  // deg C
#define THRESH_TEMP_MAX_CRITICAL      40.0f  // deg C
#define THRESH_FLOW_MAX_WARNING      500.0f  // L/min
#define THRESH_FLOW_MAX_CRITICAL     700.0f  // L/min

#endif // OXYGUARD_CONFIG_H
