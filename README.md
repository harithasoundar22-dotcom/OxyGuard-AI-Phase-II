# AI-Powered IoT-Based Hospital Oxygen Monitoring and Safety System – OxyGuard AI

## Problem Statement
Hospitals depend on a continuous and reliable oxygen supply for patient care. Changes in oxygen purity, pressure, flow rate and temperature can create safety concerns. Manual monitoring may delay the identification of abnormal conditions. Therefore, an automated monitoring and alert system is needed to improve oxygen supply monitoring.

## Description
OxyGuard AI is an AI-powered IoT-based hospital oxygen monitoring and safety system. It monitors important oxygen-related parameters, identifies abnormal conditions and provides alerts through a monitoring dashboard.

The system uses ESP32-based firmware, sensor interfaces, a Flask backend and AI/ML models to process and evaluate sensor data. The Phase II development includes simulated sensor readings and firmware integration. Physical hardware implementation and testing are pending.

## Key Features
- Monitoring oxygen purity, pressure, flow rate and temperature.
- ESP32-based firmware development.
- Sensor data simulation.
- Real-time telemetry communication with the Flask backend.
- AI/ML-based abnormal condition detection.
- Warning and critical alerts.
- Dashboard for monitoring system status.
- Offline telemetry buffering.

## Technologies Used
- Python
- Flask
- C++
- HTML
- CSS
- JavaScript
- ESP32
- Machine Learning

## Tools Used
- Visual Studio Code
- Arduino IDE
- Git
- GitHub
- Pytest

## Team Members

| Name | Roll Number | Role |
|---|---|---|
| Haritha S R | 7376252IT177 | Team Leader |
| Akilesh C A | 7376252IT109 | Team Member |
| Lakshatra R | 7376252IT224 | Team Member |
| Guru Athanish L | 7376252IT169 | Team Member |
| Gowthamraj M P | 7376252BT129 | Team Member |
| Samyuka S | 7376252BT192 | Team Member |

## How to Run
1. Clone the GitHub repository.
2. Install Python and the required dependencies using `pip install -r requirements.txt`.
3. Start the Flask application using `python app.py`.
4. Run the ESP32 simulator using:

   `python -m simulator.esp32_sim --url http://127.0.0.1:5000 --cycles 10 --interval 3 --scenario normal --ward ICU`

5. Open the monitoring dashboard in your browser at `http://127.0.0.1:5000`.

**Note:** Sensor inputs are simulated during software testing. Physical hardware integration and validation are pending.
