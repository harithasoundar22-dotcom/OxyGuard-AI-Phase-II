"""Pre-storage and pre-AI validation for incoming ESP32/simulator telemetry."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import config


class TelemetryValidationError(ValueError):
    """Raised when an incoming telemetry payload fails schema or plausibility checks."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


@dataclass(frozen=True)
class ValidatedTelemetry:
    """Normalized, validated telemetry ready for persistence and evaluation."""

    device_id: str
    ward_name: str
    firmware_version: str | None
    is_simulated: bool
    fault_mask: int
    faulted_channels: list[str]
    unconfigured_channels: list[str]
    oxygen_percent: float | None
    pressure_bar: float | None
    flow_lpm: float | None
    temperature_c: float | None
    humidity_percent: float | None
    consumption_lph: float | None


def _parse_channel_list(
    raw: Any, field_name: str, errors: list[str]
) -> list[str]:
    """Validate an optional list of sensor channel names."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        errors.append(f"{field_name} must be a list of sensor channel names.")
        return []

    valid_names = set(config.ALL_SENSOR_CHANNELS)
    parsed: list[str] = []
    for item in raw:
        if not isinstance(item, str) or item not in valid_names:
            errors.append(
                f"{field_name} contains unknown sensor channel '{item}'."
            )
        elif item not in parsed:
            parsed.append(item)
    return parsed


def _validate_numeric_field(
    value: Any,
    field_name: str,
    allow_null: bool,
    errors: list[str],
) -> float | None:
    """Validate a sensor measurement against type, finiteness, and plausibility bounds."""
    if value is None:
        if allow_null:
            return None
        errors.append(
            f"{field_name} cannot be null unless explicitly marked faulted or unconfigured."
        )
        return None

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{field_name} must be a finite number.")
        return None

    numeric = float(value)
    if not math.isfinite(numeric):
        errors.append(f"{field_name} must be finite (NaN/Infinity rejected).")
        return None

    low, high = config.PLAUSIBILITY_BOUNDS[field_name]
    if numeric < low or numeric > high:
        errors.append(
            f"{field_name}={numeric} is outside plausible bounds [{low}, {high}]."
        )
        return None

    return numeric


def validate_telemetry_payload(payload: Any) -> ValidatedTelemetry:
    """Validate and normalize a raw JSON telemetry payload.

    Rules:
    - NULL/omitted essential sensors are permitted ONLY when explicitly declared
      in fault_mask, faulted_channels, or unconfigured_channels.
    - Non-finite values (NaN/Inf), wrong types, and out-of-bounds readings are rejected.
    """
    if not isinstance(payload, dict):
        raise TelemetryValidationError(["Payload must be a JSON object."])

    errors: list[str] = []

    raw_device = payload.get("device_id")
    device_id = raw_device.strip() if isinstance(raw_device, str) else ""
    if not device_id:
        errors.append("device_id must be a non-empty string.")

    raw_ward = payload.get("ward")
    ward_name = raw_ward.strip() if isinstance(raw_ward, str) else ""
    if not ward_name:
        errors.append("ward must be a non-empty string.")

    firmware_version = payload.get("firmware_version")
    if firmware_version is not None and not isinstance(firmware_version, str):
        errors.append("firmware_version must be a string when provided.")

    is_simulated_raw = payload.get("is_simulated", config.SIMULATION_MODE)
    if not isinstance(is_simulated_raw, bool):
        errors.append("is_simulated must be a boolean.")
    is_simulated = bool(is_simulated_raw) if isinstance(is_simulated_raw, bool) else True

    fault_mask_raw = payload.get("fault_mask", 0)
    if (
        isinstance(fault_mask_raw, bool)
        or not isinstance(fault_mask_raw, int)
        or fault_mask_raw < 0
        or fault_mask_raw > 15
    ):
        errors.append("fault_mask must be an integer between 0 and 15.")
        fault_mask = 0
    else:
        fault_mask = fault_mask_raw

    faulted_list = _parse_channel_list(
        payload.get("faulted_channels"), "faulted_channels", errors
    )
    unconfigured_list = _parse_channel_list(
        payload.get("unconfigured_channels"), "unconfigured_channels", errors
    )

    mask_channels = [
        name for bit, name in config.FAULT_MASK_BITS.items() if fault_mask & bit
    ]
    combined_faulted = list(dict.fromkeys(mask_channels + faulted_list))
    declared_unavailable = set(combined_faulted) | set(unconfigured_list)

    # DHT22 fault bit covers humidity_percent alongside temperature_c.
    humidity_allow_null = (
        "humidity_percent" in declared_unavailable
        or "temperature_c" in declared_unavailable
    )

    parsed_values: dict[str, float | None] = {}
    for channel in config.ESSENTIAL_SENSORS:
        parsed_values[channel] = _validate_numeric_field(
            payload.get(channel),
            channel,
            allow_null=(channel in declared_unavailable),
            errors=errors,
        )

    if "humidity_percent" in payload:
        parsed_values["humidity_percent"] = _validate_numeric_field(
            payload.get("humidity_percent"),
            "humidity_percent",
            allow_null=humidity_allow_null,
            errors=errors,
        )
    else:
        parsed_values["humidity_percent"] = None

    # Consumption (L/hr): optional; derived from flow_lpm if omitted and flow is valid.
    consumption_raw = payload.get("consumption_lph")
    consumption_lph: float | None
    if consumption_raw is None:
        flow_val = parsed_values["flow_lpm"]
        consumption_lph = round(flow_val * 0.92, 2) if flow_val is not None else None
    elif (
        isinstance(consumption_raw, bool)
        or not isinstance(consumption_raw, (int, float))
        or not math.isfinite(float(consumption_raw))
        or float(consumption_raw) < 0.0
    ):
        errors.append("consumption_lph must be a non-negative finite number.")
        consumption_lph = None
    else:
        consumption_lph = float(consumption_raw)

    if errors:
        raise TelemetryValidationError(errors)

    return ValidatedTelemetry(
        device_id=device_id,
        ward_name=ward_name,
        firmware_version=firmware_version,
        is_simulated=is_simulated,
        fault_mask=fault_mask,
        faulted_channels=combined_faulted,
        unconfigured_channels=unconfigured_list,
        oxygen_percent=parsed_values["oxygen_percent"],
        pressure_bar=parsed_values["pressure_bar"],
        flow_lpm=parsed_values["flow_lpm"],
        temperature_c=parsed_values["temperature_c"],
        humidity_percent=parsed_values["humidity_percent"],
        consumption_lph=consumption_lph,
    )
