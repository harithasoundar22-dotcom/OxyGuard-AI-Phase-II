"""Tests for telemetry validation, sensor-fault separation, and simulator payloads."""

from __future__ import annotations

import random
import unittest

from services.evaluator import (
    HEALTH_ALL_FAULTED,
    HEALTH_HEALTHY,
    HEALTH_SENSOR_FAULT,
    STATUS_CRITICAL,
    STATUS_INSUFFICIENT,
    STATUS_NORMAL,
    STATUS_WARNING,
    evaluate_telemetry,
)
from services.validation import TelemetryValidationError, validate_telemetry_payload
from simulator.esp32_sim import generate_telemetry_payload


def _base_payload(**overrides):
    data = {
        "device_id": "ESP32-ICU-01",
        "ward": "ICU",
        "firmware_version": "0.2.0-phase2",
        "is_simulated": True,
        "fault_mask": 0,
        "oxygen_percent": 95.5,
        "pressure_bar": 7.8,
        "flow_lpm": 185.0,
        "temperature_c": 23.4,
        "humidity_percent": 48.0,
    }
    data.update(overrides)
    return data


class TestValidationAndFaults(unittest.TestCase):
    def test_valid_payload_evaluates_normal_and_healthy(self) -> None:
        validated = validate_telemetry_payload(_base_payload())
        result = evaluate_telemetry(validated)
        self.assertEqual(result.operational_status, STATUS_NORMAL)
        self.assertEqual(result.sensor_health, HEALTH_HEALTHY)
        self.assertEqual(result.alerts, [])

    def test_null_rejected_when_not_declared_faulted_or_unconfigured(self) -> None:
        with self.assertRaises(TelemetryValidationError) as ctx:
            validate_telemetry_payload(_base_payload(oxygen_percent=None, fault_mask=0))
        self.assertTrue(any("oxygen_percent" in msg for msg in ctx.exception.errors))

    def test_null_allowed_when_explicitly_faulted_via_mask(self) -> None:
        validated = validate_telemetry_payload(_base_payload(oxygen_percent=None, fault_mask=1))
        self.assertIsNone(validated.oxygen_percent)
        self.assertEqual(validated.faulted_channels, ["oxygen_percent"])

        result = evaluate_telemetry(validated)
        self.assertEqual(result.sensor_health, HEALTH_SENSOR_FAULT)
        self.assertEqual(result.operational_status, STATUS_NORMAL)
        self.assertEqual(result.alerts[0]["category"], "sensor_fault")

    def test_null_allowed_when_explicitly_unconfigured(self) -> None:
        validated = validate_telemetry_payload(
            _base_payload(
                pressure_bar=None,
                flow_lpm=None,
                unconfigured_channels=["pressure_bar", "flow_lpm"],
            )
        )
        result = evaluate_telemetry(validated)
        self.assertEqual(result.sensor_health, HEALTH_SENSOR_FAULT)
        self.assertEqual(result.operational_status, STATUS_NORMAL)

    def test_all_essential_sensors_faulted_returns_insufficient_never_normal(self) -> None:
        validated = validate_telemetry_payload(
            _base_payload(
                oxygen_percent=None,
                pressure_bar=None,
                flow_lpm=None,
                temperature_c=None,
                humidity_percent=None,
                fault_mask=15,
            )
        )
        result = evaluate_telemetry(validated)
        self.assertNotEqual(result.operational_status, STATUS_NORMAL)
        self.assertEqual(result.operational_status, STATUS_INSUFFICIENT)
        self.assertEqual(result.sensor_health, HEALTH_ALL_FAULTED)
        self.assertEqual(result.alerts[0]["category"], "sensor_fault")
        self.assertEqual(result.alerts[0]["severity"], STATUS_CRITICAL)

    def test_nan_inf_bool_and_out_of_bounds_rejected(self) -> None:
        for bad_payload in (
            _base_payload(oxygen_percent=float("nan")),
            _base_payload(pressure_bar=float("inf")),
            _base_payload(flow_lpm=True),
            _base_payload(oxygen_percent=120.0),
            _base_payload(pressure_bar=-1.0),
            _base_payload(temperature_c=99.0),
        ):
            with self.assertRaises(TelemetryValidationError):
                validate_telemetry_payload(bad_payload)

    def test_simulator_scenarios_validate_and_trigger_expected_statuses(self) -> None:
        rng = random.Random(42)
        expected = {
            "normal": (STATUS_NORMAL, HEALTH_HEALTHY),
            "leak": (STATUS_CRITICAL, HEALTH_HEALTHY),
            "purity_drop": (STATUS_CRITICAL, HEALTH_HEALTHY),
            "demand_surge": (STATUS_WARNING, HEALTH_HEALTHY),
            "overheat": (STATUS_CRITICAL, HEALTH_HEALTHY),
            "sensor_fault": (STATUS_NORMAL, HEALTH_SENSOR_FAULT),
            "all_faulted": (STATUS_INSUFFICIENT, HEALTH_ALL_FAULTED),
        }
        for scenario, (exp_status, exp_health) in expected.items():
            payload = generate_telemetry_payload("ICU", scenario=scenario, step=1, rng=rng)
            validated = validate_telemetry_payload(payload)
            result = evaluate_telemetry(validated)
            self.assertEqual(result.operational_status, exp_status, msg=scenario)
            self.assertEqual(result.sensor_health, exp_health, msg=scenario)


if __name__ == "__main__":
    unittest.main()
