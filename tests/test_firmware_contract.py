"""Firmware-to-Flask telemetry contract and communication failure tests."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import requests
from flask import Flask

from db.database import init_db
from db.models import get_alerts, get_devices, get_recent_readings
from routes.telemetry import telemetry_bp
from simulator.esp32_sim import run_simulation


def _firmware_json_payload(
    *,
    device_id: str = "ESP32-ICU-01",
    ward: str = "ICU",
    firmware_version: str = "0.2.0-phase2",
    uptime_ms: int = 5000,
    is_simulated: bool = True,
    fault_mask: int = 0,
    faulted_channels: list[str] | None = None,
    oxygen_percent: float | None = 95.6,
    pressure_bar: float | None = 7.9,
    flow_lpm: float | None = 185.0,
    temperature_c: float | None = 23.4,
    humidity_percent: float | None = 48.0,
    consumption_lph: float | None = 170.2,
) -> dict:
    """Mirror the exact JSON object produced by TelemetryClient::buildJsonPayload."""
    return {
        "device_id": device_id,
        "ward": ward,
        "firmware_version": firmware_version,
        "uptime_ms": uptime_ms,
        "is_simulated": is_simulated,
        "fault_mask": fault_mask,
        "faulted_channels": faulted_channels if faulted_channels is not None else [],
        "oxygen_percent": oxygen_percent,
        "pressure_bar": pressure_bar,
        "flow_lpm": flow_lpm,
        "temperature_c": temperature_c,
        "humidity_percent": humidity_percent,
        "consumption_lph": consumption_lph,
    }


class TestFirmwareFlaskContract(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.db_path = self._tmp.name
        init_db(self.db_path)

        app = Flask(__name__)
        app.config["TESTING"] = True
        app.config["DB_PATH"] = self.db_path
        app.config["VALID_API_KEYS"] = frozenset({"dev-oxyguard-key-change-me"})
        app.register_blueprint(telemetry_bp)
        self.client = app.test_client()
        self.headers = {
            "Content-Type": "application/json",
            "X-API-Key": "dev-oxyguard-key-change-me",
        }

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_tc_hw_01_normal_simulated_firmware_payload(self) -> None:
        raw = json.dumps(_firmware_json_payload())
        resp = self.client.post("/api/telemetry", data=raw, headers=self.headers)
        self.assertEqual(resp.status_code, 201)
        body = resp.get_json()
        self.assertEqual(body["operational_status"], "Normal")
        self.assertEqual(body["classification"], "Normal")
        self.assertEqual(body["sensor_health"], "Healthy")
        self.assertTrue(body["is_simulated"])
        self.assertIn("NOT CLINICALLY VALIDATED", body["threshold_notice"])

    def test_tc_hw_02_through_05_warning_and_critical_scenarios(self) -> None:
        cases = [
            ("surge", {"flow_lpm": 540.0, "pressure_bar": 4.3, "consumption_lph": 496.8}, "Warning"),
            ("leak", {"pressure_bar": 3.1, "flow_lpm": 405.0, "consumption_lph": 372.6}, "Critical"),
            ("purity_drop", {"oxygen_percent": 87.5}, "Critical"),
            ("overheat", {"temperature_c": 41.8}, "Critical"),
        ]
        for label, overrides, expected_status in cases:
            payload = _firmware_json_payload(**overrides)
            resp = self.client.post(
                "/api/telemetry", data=json.dumps(payload), headers=self.headers
            )
            self.assertEqual(resp.status_code, 201, msg=label)
            body = resp.get_json()
            self.assertEqual(body["operational_status"], expected_status, msg=label)
            self.assertGreaterEqual(len(body["alerts_triggered"]), 1, msg=label)

    def test_tc_hw_06_single_fault_preserves_null_and_distinguishes_simulated_vs_hw(self) -> None:
        # Simulated single fault
        sim_fault = _firmware_json_payload(
            is_simulated=True,
            fault_mask=1,
            faulted_channels=["oxygen_percent"],
            oxygen_percent=None,
        )
        resp_sim = self.client.post(
            "/api/telemetry", data=json.dumps(sim_fault), headers=self.headers
        )
        self.assertEqual(resp_sim.status_code, 201)
        self.assertEqual(resp_sim.get_json()["sensor_health"], "Sensor Fault")

        # Hardware-mode payload with O2/pressure/flow unconfigured (fault_mask=7), DHT22 valid
        hw_unconfigured = _firmware_json_payload(
            device_id="ESP32-HW-BENCH-01",
            is_simulated=False,
            fault_mask=7,
            faulted_channels=["oxygen_percent", "pressure_bar", "flow_lpm"],
            oxygen_percent=None,
            pressure_bar=None,
            flow_lpm=None,
            consumption_lph=None,
            temperature_c=24.1,
            humidity_percent=46.5,
        )
        resp_hw = self.client.post(
            "/api/telemetry", data=json.dumps(hw_unconfigured), headers=self.headers
        )
        self.assertEqual(resp_hw.status_code, 201)
        hw_body = resp_hw.get_json()
        self.assertFalse(hw_body["is_simulated"])
        self.assertEqual(hw_body["sensor_health"], "Sensor Fault")
        self.assertEqual(hw_body["operational_status"], "Normal")

        rows = get_recent_readings(self.db_path, limit=2)
        hw_row = next(r for r in rows if r["device_id"] == "ESP32-HW-BENCH-01")
        self.assertEqual(hw_row["is_simulated"], 0)
        self.assertIsNone(hw_row["oxygen_percent"])
        self.assertIsNone(hw_row["pressure_bar"])
        self.assertIsNone(hw_row["flow_lpm"])
        self.assertIsNone(hw_row["consumption_lph"])

        devices = {d["device_id"]: d for d in get_devices(self.db_path)}
        self.assertEqual(devices["ESP32-ICU-01"]["is_simulated"], 1)
        self.assertEqual(devices["ESP32-HW-BENCH-01"]["is_simulated"], 0)

    def test_tc_hw_07_all_sensors_faulted_never_normal_or_zero(self) -> None:
        all_faulted = _firmware_json_payload(
            fault_mask=15,
            faulted_channels=[
                "oxygen_percent",
                "pressure_bar",
                "flow_lpm",
                "temperature_c",
            ],
            oxygen_percent=None,
            pressure_bar=None,
            flow_lpm=None,
            temperature_c=None,
            humidity_percent=None,
            consumption_lph=None,
        )
        resp = self.client.post(
            "/api/telemetry", data=json.dumps(all_faulted), headers=self.headers
        )
        self.assertEqual(resp.status_code, 201)
        body = resp.get_json()
        self.assertEqual(body["operational_status"], "Insufficient Sensor Data")
        self.assertNotEqual(body["operational_status"], "Normal")
        self.assertEqual(body["sensor_health"], "All Sensors Faulted")

        saved = get_recent_readings(self.db_path, limit=1)[0]
        self.assertIsNone(saved["oxygen_percent"])
        self.assertIsNone(saved["pressure_bar"])
        self.assertIsNone(saved["flow_lpm"])
        self.assertIsNone(saved["temperature_c"])
        self.assertIsNone(saved["consumption_lph"])

        alerts = get_alerts(self.db_path)
        self.assertEqual(alerts[0]["category"], "sensor_fault")
        self.assertEqual(alerts[0]["severity"], "Critical")

    def test_tc_hw_08_invalid_payloads_rejected(self) -> None:
        # Malformed JSON string (e.g., raw NaN token or truncated frame)
        resp_bad_json = self.client.post(
            "/api/telemetry",
            data='{"device_id": "ESP32-ICU-01", "ward": "ICU",',
            headers=self.headers,
        )
        self.assertEqual(resp_bad_json.status_code, 400)

        # Out-of-bounds pressure
        resp_oob = self.client.post(
            "/api/telemetry",
            data=json.dumps(_firmware_json_payload(pressure_bar=99.0)),
            headers=self.headers,
        )
        self.assertEqual(resp_oob.status_code, 400)
        self.assertEqual(get_recent_readings(self.db_path), [])

    def test_communication_failures_and_simulator_roundtrip(self) -> None:
        # 1. Auth rejection on wrong key
        resp_401 = self.client.post(
            "/api/telemetry",
            data=json.dumps(_firmware_json_payload()),
            headers={"Content-Type": "application/json", "X-API-Key": "bad-key"},
        )
        self.assertEqual(resp_401.status_code, 401)

        # 2. Simulated network timeout / connection loss in simulator client
        with patch("simulator.esp32_sim.requests.post", side_effect=requests.Timeout("timed out")):
            with self.assertRaises(requests.Timeout):
                run_simulation(
                    base_url="http://127.0.0.1:5000",
                    api_key="dev-oxyguard-key-change-me",
                    cycles=1,
                    interval_sec=0.0,
                    scenario="normal",
                    target_ward="ICU",
                )

        # 3. End-to-end simulator -> Flask ingestion roundtrip via test_client bridge
        def _bridge_post(url, json=None, headers=None, timeout=None):
            flask_resp = self.client.post("/api/telemetry", json=json, headers=headers)
            mock_resp = MagicMock()
            mock_resp.status_code = flask_resp.status_code
            mock_resp.text = flask_resp.get_data(as_text=True)
            return mock_resp

        with patch("simulator.esp32_sim.requests.post", side_effect=_bridge_post):
            run_simulation(
                base_url="http://127.0.0.1:5000",
                api_key="dev-oxyguard-key-change-me",
                cycles=1,
                interval_sec=0.0,
                scenario="leak",
                target_ward="ICU",
            )

        readings = get_recent_readings(self.db_path, limit=10)
        self.assertEqual(len(readings), 4)
        icu_row = next(r for r in readings if r["ward_name"] == "ICU")
        self.assertEqual(icu_row["operational_status"], "Critical")


if __name__ == "__main__":
    unittest.main()
