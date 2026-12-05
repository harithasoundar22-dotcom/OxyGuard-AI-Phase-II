\# OxyGuard AI – Phase II



\## AI-Powered IoT-Based Hospital Oxygen Monitoring and Safety System



\### 1. Project Overview



OxyGuard AI is an academic prototype designed to monitor oxygen-related parameters, identify abnormal operating conditions, and generate alerts through an intelligent monitoring dashboard.



The current software uses simulated sensor telemetry, rule-based evaluation, and machine-learning-based anomaly detection to demonstrate an IoT oxygen monitoring workflow.



\*\*Current status:\*\* Software prototype and simulation developed. Physical hardware integration is pending.



\### 2. Project Objectives



\- Monitor oxygen concentration, pressure, flow rate, and temperature.

\- Identify abnormal readings using rule-based checks and machine learning.

\- Classify operating conditions as Normal, Warning, or Critical.

\- Display monitoring information through a web dashboard.

\- Prepare the system architecture for future ESP32-based hardware integration.



\### 3. System Architecture



```text

Simulated Oxygen Source

&#x20;         |

&#x20;         v

Sensor Data Simulation

&#x20;         |

&#x20;         v

ESP32 Firmware Design

&#x20;         |

&#x20;         v

Flask Backend and API

&#x20;         |

&#x20;         v

AI Anomaly Detection

&#x20;         |

&#x20;         v

Database and Alert Engine

&#x20;         |

&#x20;         v

Web Dashboard

```



\### 4. Technology Stack



| Component | Technology |

|---|---|

| Backend | Python, Flask |

| Database | SQLite |

| Machine Learning | Scikit-learn, Isolation Forest |

| Optional ML | XGBoost |

| Frontend | HTML, CSS, JavaScript, Chart.js |

| Firmware Design | ESP32, Arduino/C++ |

| Testing | Pytest |

| Simulation | Python |



\### 5. Implemented Features



\- Flask application and telemetry API.

\- SQLite-based telemetry and alert storage.

\- Simulated sensor data generation.

\- Multiple simulated operating scenarios.

\- Rule-based status evaluation.

\- Isolation Forest anomaly detection.

\- Sensor fault identification and handling.

\- AI-assisted alert generation.

\- Web dashboard with monitoring charts.

\- Alert acknowledgement and tank refill API endpoints.

\- Automated software tests.



\### 6. Simulation Scenarios



The simulator supports:



\- Normal operation

\- Leak simulation

\- Oxygen purity drop

\- Demand surge

\- Overheating

\- Sensor fault

\- All sensors faulted



These scenarios are software simulations, not physical oxygen-system tests.



\### 7. Machine Learning



The current implementation uses an Isolation Forest model for anomaly detection.



The generated dataset is synthetic and intended for development and demonstration.



Recorded synthetic evaluation results:



\- Precision: 0.8049

\- Recall: 0.5351

\- F1-score: 0.6429



These results do not establish real-world hospital accuracy or clinical performance.



\### 8. Proposed Hardware Components



| Component | Purpose | Status |

|---|---|---|

| ESP32 development board | Sensor connectivity | Proposed |

| Oxygen concentration sensor | Oxygen measurement | Proposed |

| Pressure sensor | Pressure monitoring | Proposed |

| Flow sensor | Flow monitoring | Proposed |

| Temperature sensor | Temperature monitoring | Proposed |

| OLED/LCD display | Local status display | Proposed |

| Buzzer and LED | Local alerts | Proposed |



\*\*Hardware status:\*\* Components have not yet been purchased, assembled, or physically tested. Firmware and hardware interface designs are preliminary.



\### 9. Running the Software



Install dependencies:



```bash

pip install -r requirements.txt

```



Start the application:



```bash

python app.py

```



Open the dashboard:



```text

http://127.0.0.1:5000

```



In a second terminal, run the simulator:



```bash

python -m simulator.esp32\_sim --url http://127.0.0.1:5000 --cycles 10 --interval 3 --scenario normal --ward ICU

```



Other supported scenarios can be selected using the simulator.



\### 10. Software Testing



Run the automated test suite:



```bash

python -m pytest -v

```



Latest recorded result: \*\*30 tests passed\*\*.



These are software-level automated tests. They do not establish physical hardware functionality.



\### 11. Phase II – Design and Development



The objective of Phase II is to move from idea validation to system design, development, and an initial working proof of concept.



\#### A. System Design

\- Finalize the hardware-integrated project title.

\- Prepare the complete system architecture.

\- Identify the three major system submodules.

\- Finalize component selection and the Bill of Materials (BoM).

\- Identify suitable simulation tools.

\- Prepare hardware interface and communication designs.



\#### B. Hardware Development

\- Select and procure the required hardware components.

\- Develop the ESP32-based sensor interfacing design.

\- Integrate oxygen concentration, pressure, flow, and temperature sensing.

\- Develop firmware for sensor data acquisition and communication.

\- Design local monitoring and alert mechanisms.



\#### C. Software and AI Development

\- Develop the backend and telemetry APIs.

\- Integrate the AI-based anomaly detection module.

\- Develop the web-based monitoring dashboard.

\- Implement alert generation and sensor fault identification.

\- Establish communication between the hardware and software modules.



\#### D. Dataset Preparation

\- Generate and use simulated datasets during software development.

\- Collect real-time sensor data after hardware integration.

\- Document the dataset collection process with genuine photographs.

\- Prepare data for model training and evaluation.



\#### E. Simulation and Testing

\- Identify and use appropriate simulation tools.

\- Test individual software modules.

\- Conduct preliminary hardware and software integration testing.

\- Evaluate system functionality and document actual results.



\#### F. Phase II Deliverables

\- Finalized hardware-integrated project title.

\- System architecture and design documentation.

\- Hardware component selection and BoM.

\- CAD modelling and design documentation.

\- Developed software and firmware modules.

\- Dataset and genuine dataset collection photographs.

\- Initial working hardware-integrated proof of concept.

\- Preliminary testing and performance results.

\### 12. Safety and Limitations



\- This project is an academic prototype.

\- Current sensor readings are simulated.

\- Thresholds are for demonstration only and are not clinical reference values.

\- The system has not been clinically validated or certified as a medical device.

\- It must not be connected to live hospital oxygen infrastructure or used for patient care.

\- Physical hardware integration and validation remain future work.



\### 13. Project Status



| Area | Status |

|---|---|

| Backend and API | Implemented |

| Database | Implemented |

| AI anomaly detection | Implemented with synthetic data |

| Dashboard | Implemented |

| Software simulator | Implemented |

| Firmware design | Preliminary |

| Physical hardware integration | Pending |

| Real sensor dataset collection | Pending |

| Physical prototype validation | Pending |



\---



\*\*Project:\*\* OxyGuard AI – Phase II  

\*\*Domain:\*\* IoT, Artificial Intelligence, Healthcare Technology  

\*\*Purpose:\*\* Academic research and prototype development

