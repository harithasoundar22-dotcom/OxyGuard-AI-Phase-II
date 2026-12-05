\# OxyGuard AI – System Architecture



\## Project Title

AI-Powered IoT-Based Hospital Oxygen Monitoring and Safety System



\## 1. System Overview

OxyGuard AI is an AI-assisted IoT prototype designed to monitor oxygen-related parameters and identify abnormal conditions. The system combines sensor monitoring, ESP32 communication, machine learning, a Flask backend and a web dashboard.



\## 2. System Architecture



Oxygen Parameter Sensors

\- Oxygen concentration

\- Pressure

\- Flow rate

\- Temperature



↓



ESP32 Controller

\- Collects sensor readings

\- Processes sensor data

\- Communicates through Wi-Fi



↓



Flask Backend

\- Receives sensor telemetry

\- Validates incoming data

\- Stores readings in the database



↓



AI/ML Module

\- Detects unusual patterns

\- Identifies abnormal conditions

\- Classifies system status



↓



Output

\- OLED display

\- Buzzer and LED alerts

\- Web-based IoT dashboard



\## 3. Major Submodules



\### Module 1: Hardware and Sensor Monitoring

Proposed ESP32 controller and sensors for monitoring oxygen concentration, pressure, flow rate and temperature.



\### Module 2: AI-Based Anomaly Detection

Machine learning-based anomaly detection to identify unusual sensor readings and generate warning classifications.



\### Module 3: Backend and IoT Dashboard

Flask backend, database, Wi-Fi communication and dashboard for monitoring readings and alerts.



\## 4. Communication

The proposed ESP32 controller communicates with the Flask backend over Wi-Fi using an API.



\## 5. Current Implementation Status

\- Backend: Implemented

\- Database: Implemented

\- AI/ML: Implemented using synthetic data

\- Dashboard: Implemented

\- Sensor simulation: Implemented

\- Physical sensor integration: Pending

\- Hardware prototype: Pending



\## 6. Safety

The prototype is intended only for safe, controlled demonstration testing. It will not connect to actual hospital oxygen infrastructure or be used for patient care. It is not a clinically validated medical device.

