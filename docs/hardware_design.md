\# OxyGuard AI – Hardware Design



\## 1. Proposed Hardware Components



| Component | Interface / Communication | Function |

|---|---|---|

| ESP32 | Wi-Fi, GPIO | Main controller |

| Oxygen concentration sensor | To be confirmed | Oxygen concentration monitoring |

| Pressure sensor | To be confirmed | Pressure monitoring |

| Flow sensor | To be confirmed | Flow monitoring |

| Temperature sensor | To be confirmed | Temperature monitoring |

| OLED display | I2C (subject to compatibility) | Local readings |

| Buzzer | GPIO (subject to compatibility) | Audible alerts |

| LEDs | GPIO (subject to compatibility) | Visual alerts |



\## 2. Proposed Hardware Data Flow



Sensors → ESP32 → Wi-Fi → Flask Backend → AI/ML Module



AI/ML Module → Dashboard



ESP32 → OLED Display and Buzzer



\## 3. Proposed Operation



1\. Sensors measure the selected parameters in a controlled test setup.

2\. ESP32 collects the sensor readings.

3\. ESP32 transmits readings to the Flask backend using Wi-Fi.

4\. Flask validates and stores the readings.

5\. The AI module analyses the readings for unusual patterns.

6\. The dashboard displays readings and system status.

7\. Local and dashboard alerts indicate detected abnormal conditions.



\## 4. Hardware Development Status



\- ESP32 selection: Pending final approval.

\- Sensor model selection: Pending.

\- Circuit connections: Pending component datasheets and compatibility checks.

\- Firmware sensor drivers: Preliminary; sensor drivers not configured.

\- Physical assembly: Pending procurement.

\- Hardware testing: Pending.



\## 5. Safety Considerations



\- Use a safe, controlled simulated test setup.

\- Do not connect to hospital oxygen pipelines or cylinders.

\- Do not use the prototype for patient monitoring or medical decisions.

\- All component interfaces and electrical requirements must be verified before assembly.

