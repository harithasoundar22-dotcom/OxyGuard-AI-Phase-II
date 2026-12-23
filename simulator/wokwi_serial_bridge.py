
import re
import time
import serial
import requests

SERIAL_URL = "rfc2217://localhost:4000"
BAUD_RATE = 115200
FLASK_URL = "http://127.0.0.1:5000/api/virtual-device/send"

PATTERN = re.compile(
    r"\[SAMPLE\]\[SIM:[^\]]+\]\s+"
    r"O2=([\d.]+)%\s+"
    r"P=([\d.]+)bar\s+"
    r"Flow=([\d.]+)L/m\s+"
    r"T=([\d.]+)C\s+"
    r"Fault=0x([0-9a-fA-F]+)"
)

def main():
    print("OxyGuard AI - Wokwi Serial Bridge")
    print("Connecting to Wokwi...")

    while True:
        try:
            with serial.serial_for_url(
                SERIAL_URL,
                baudrate=BAUD_RATE,
                timeout=2
            ) as esp32:

                print("Connected to Wokwi!")
                print("Forwarding telemetry to Flask...")

                while True:
                    line = esp32.readline().decode(
                        "utf-8", errors="ignore"
                    ).strip()

                    if not line:
                        continue

                    match = PATTERN.search(line)

                    if not match:
                        continue

                    oxygen, pressure, flow, temperature, fault = match.groups()

                    payload = {
                        "device_id": "ESP32-ICU-01",
                        "ward": "ICU",
                        "oxygen_percent": float(oxygen),
                        "pressure_bar": float(pressure),
                        "flow_lpm": float(flow),
                        "temperature_c": float(temperature),
                        "fault_mask": int(fault, 16)
                    }

                    print("\nSending:", payload)

                    try:
                        response = requests.post(
                            FLASK_URL,
                            json=payload,
                            timeout=5
                        )

                        print("Flask HTTP:", response.status_code)
                        print("Response:", response.text[:500])

                    except requests.RequestException as error:
                        print("Flask connection error:", error)

        except (serial.SerialException, OSError) as error:
            print("Wokwi connection error:", error)
            print("Retrying in 3 seconds...")
            time.sleep(3)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nBridge stopped.")
