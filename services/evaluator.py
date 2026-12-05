"""Deterministic prototype safety rule & sensor-fault evaluator (Stage 2A)."""

from __future__ import annotations

from dataclasses import dataclass

import config
from services.validation import ValidatedTelemetry

STATUS_NORMAL = "Normal"
STATUS_WARNING = "Warning"
STATUS_CRITICAL = "Critical"
STATUS_INSUFFICIENT = "Insufficient Sensor Data"

HEALTH_HEALTHY = "Healthy"
HEALTH_SENSOR_FAULT = "Sensor Fault"
HEALTH_ALL_FAULTED = "All Sensors Faulted"

_SEVERITY_RANK = {
    STATUS_NORMAL: 0,
    STATUS_WARNING: 1,
    STATUS_CRITICAL: 2,
}


@dataclass(frozen=True)
class EvaluationResult:
    """Separated operational status, sensor health, and generated alerts."""

    operational_status: str
    sensor_health: str
    faulted_or_unconfigured: list[str]
    alerts: list[dict[str, str]]


def _escalate(current: str, candidate: str) -> str:
    return candidate if _SEVERITY_RANK[candidate] > _SEVERITY_RANK[current] else current


def evaluate_telemetry(reading: ValidatedTelemetry) -> EvaluationResult:
    """Evaluate sensor hardware health separately from operational safety status.

    - All thresholds are configurable prototype demonstration values.
    - Sensor faults are reported in `sensor_health` + `category='sensor_fault'` alerts.
    - If ALL essential sensors are faulted or unconfigured, operational_status is
      'Insufficient Sensor Data' (never 'Normal').
    """
    unavailable = list(
        dict.fromkeys(reading.faulted_channels + reading.unconfigured_channels)
    )
    unavailable_set = set(unavailable)

    valid_essential: list[str] = []
    for ch in config.ESSENTIAL_SENSORS:
        val = getattr(reading, ch)
        if val is not None and ch not in unavailable_set:
            valid_essential.append(ch)

    alerts: list[dict[str, str]] = []

    if not valid_essential:
        alerts.append(
            {
                "severity": STATUS_CRITICAL,
                "category": "sensor_fault",
                "message": (
                    f"{reading.ward_name} ({reading.device_id}): All essential sensors "
                    "are faulted or unconfigured; operational status unavailable."
                ),
            }
        )
        return EvaluationResult(
            operational_status=STATUS_INSUFFICIENT,
            sensor_health=HEALTH_ALL_FAULTED,
            faulted_or_unconfigured=unavailable,
            alerts=alerts,
        )

    sensor_health = HEALTH_SENSOR_FAULT if unavailable else HEALTH_HEALTHY
    if unavailable:
        alerts.append(
            {
                "severity": STATUS_WARNING,
                "category": "sensor_fault",
                "message": (
                    f"{reading.ward_name} ({reading.device_id}): Sensor fault/unconfigured "
                    f"channel(s): {', '.join(unavailable)}."
                ),
            }
        )

    status = STATUS_NORMAL
    thresholds = config.SAFETY_THRESHOLDS

    if reading.oxygen_percent is not None and "oxygen_percent" not in unavailable_set:
        o2 = reading.oxygen_percent
        if o2 < thresholds["oxygen_percent"]["min_critical"]:
            status = _escalate(status, STATUS_CRITICAL)
            alerts.append(
                {
                    "severity": STATUS_CRITICAL,
                    "category": "threshold",
                    "message": (
                        f"{reading.ward_name}: Oxygen concentration critically low "
                        f"({o2:.1f}% < {thresholds['oxygen_percent']['min_critical']:.1f}%)."
                    ),
                }
            )
        elif o2 < thresholds["oxygen_percent"]["min_warning"]:
            status = _escalate(status, STATUS_WARNING)
            alerts.append(
                {
                    "severity": STATUS_WARNING,
                    "category": "threshold",
                    "message": (
                        f"{reading.ward_name}: Oxygen concentration below prototype warning "
                        f"limit ({o2:.1f}% < {thresholds['oxygen_percent']['min_warning']:.1f}%)."
                    ),
                }
            )

    if reading.pressure_bar is not None and "pressure_bar" not in unavailable_set:
        p = reading.pressure_bar
        if p < thresholds["pressure_bar"]["min_critical"]:
            status = _escalate(status, STATUS_CRITICAL)
            alerts.append(
                {
                    "severity": STATUS_CRITICAL,
                    "category": "threshold",
                    "message": (
                        f"{reading.ward_name}: Line pressure critically low "
                        f"({p:.2f} bar < {thresholds['pressure_bar']['min_critical']:.2f} bar)."
                    ),
                }
            )
        elif p > thresholds["pressure_bar"]["max_critical"]:
            status = _escalate(status, STATUS_CRITICAL)
            alerts.append(
                {
                    "severity": STATUS_CRITICAL,
                    "category": "threshold",
                    "message": (
                        f"{reading.ward_name}: Line pressure critically high "
                        f"({p:.2f} bar > {thresholds['pressure_bar']['max_critical']:.2f} bar)."
                    ),
                }
            )
        elif p < thresholds["pressure_bar"]["min_warning"]:
            status = _escalate(status, STATUS_WARNING)
            alerts.append(
                {
                    "severity": STATUS_WARNING,
                    "category": "threshold",
                    "message": (
                        f"{reading.ward_name}: Line pressure below prototype warning "
                        f"limit ({p:.2f} bar < {thresholds['pressure_bar']['min_warning']:.2f} bar)."
                    ),
                }
            )

    if reading.flow_lpm is not None and "flow_lpm" not in unavailable_set:
        flow = reading.flow_lpm
        if flow > thresholds["flow_lpm"]["max_critical"]:
            status = _escalate(status, STATUS_CRITICAL)
            alerts.append(
                {
                    "severity": STATUS_CRITICAL,
                    "category": "threshold",
                    "message": (
                        f"{reading.ward_name}: Flow rate critically high "
                        f"({flow:.1f} L/min > {thresholds['flow_lpm']['max_critical']:.1f} L/min)."
                    ),
                }
            )
        elif flow > thresholds["flow_lpm"]["max_warning"]:
            status = _escalate(status, STATUS_WARNING)
            alerts.append(
                {
                    "severity": STATUS_WARNING,
                    "category": "threshold",
                    "message": (
                        f"{reading.ward_name}: High flow demand detected "
                        f"({flow:.1f} L/min > {thresholds['flow_lpm']['max_warning']:.1f} L/min)."
                    ),
                }
            )

    if reading.temperature_c is not None and "temperature_c" not in unavailable_set:
        temp = reading.temperature_c
        if temp > thresholds["temperature_c"]["max_critical"]:
            status = _escalate(status, STATUS_CRITICAL)
            alerts.append(
                {
                    "severity": STATUS_CRITICAL,
                    "category": "threshold",
                    "message": (
                        f"{reading.ward_name}: Temperature critically high "
                        f"({temp:.1f}°C > {thresholds['temperature_c']['max_critical']:.1f}°C)."
                    ),
                }
            )
        elif temp > thresholds["temperature_c"]["max_warning"]:
            status = _escalate(status, STATUS_WARNING)
            alerts.append(
                {
                    "severity": STATUS_WARNING,
                    "category": "threshold",
                    "message": (
                        f"{reading.ward_name}: Elevated temperature warning "
                        f"({temp:.1f}°C > {thresholds['temperature_c']['max_warning']:.1f}°C)."
                    ),
                }
            )

    return EvaluationResult(
        operational_status=status,
        sensor_health=sensor_health,
        faulted_or_unconfigured=unavailable,
        alerts=alerts,
    )
