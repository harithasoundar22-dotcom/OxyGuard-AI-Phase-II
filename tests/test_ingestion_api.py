"""Integration tests for POST /api/telemetry auth, validation, persistence, and faults."""

from __future__ import annotations

import os
import tempfile
import unittest

from flask import Flask

from db.database import init_db
from db.models import get_alerts, get_devices, get_recent_readings, get_tank_state
from routes.telemetry import telemetry_bp


class TestIngestionAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.db_path = self._tmp.name
        init_db(self.db_path)

        app = Flask(__name__)
        app.config["TESTING"] = True
        app.config["DB_PATH"] = self.db_path
        app.config["VALID_API_KEYS"] = frozenset({"test-key-123"})
        app.register_blueprint(telemetry_bp)
        self.client = app.test_client()
        self.auth_headers = {"X-API-Key": "test-key-123"}

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def _valid_payload(self, **overrides):
        data = {
            "device_id": "ESP32-ICU-01",
            "ward": "ICU",
            "firmware_version": "0.2.0-phase2",
            "is_simulated": True,
            "fault_mask": 0,
            "oxygen_percent": 95.8,
            "pressure_bar": 7.9,
            "flow_lpm": 180.0,
            "temperature_c": 23.5,
            "humidity_percent": 47.0,
        }
        data.update(overrides)
        return data

    def test_missing_or_invalid_api_key_returns_401(self) -> None:
        resp_missing = self.client.post("/api/telemetry", json=self._valid_payload())
        self.assertEqual(resp_missing.status_code, 401)

        resp_wrong = self.client.post(
            "/api/telemetry",
            json=self._valid_payload(),
            headers={"X-API-Key": "wrong-key"},
        )
        self.assertEqual(resp_wrong.status_code, 401)
        self.assertEqual(get_recent_readings(self.db_path), [])

    def test_invalid_payload_returns_400_and_does_not_persist(self) -> None:
        resp = self.client.post(
            "/api/telemetry",
            json=self._valid_payload(pressure_bar=None, fault_mask=0),
            headers=self.auth_headers,
        )
        self.assertEqual(resp.status_code, 400)
        body = resp.get_json()
        self.assertEqual(body["status"], "error")
        self.assertEqual(get_recent_readings(self.db_path), [])

    def test_valid_telemetry_persists_reading_device_and_tank_usage(self) -> None:
        resp = self.client.post(
            "/api/telemetry",
            json=self._valid_payload(),
            headers=self.auth_headers,
        )
        self.assertEqual(resp.status_code, 201)
        body = resp.get_json()
        self.assertEqual(body["operational_status"], "Normal")
        self.assertEqual(body["sensor_health"], "Healthy")
        self.assertIn("NOT CLINICALLY VALIDATED", body["threshold_notice"])

        readings = get_recent_readings(self.db_path)
        self.assertEqual(len(readings), 1)
        self.assertEqual(readings[0]["id"], body["reading_id"])

        devices = get_devices(self.db_path)
        self.assertEqual(len(devices), 1)

        # 180 L/min * (5 / 60) min = 15.0 L consumed from 7800.0 L
        tank = get_tank_state(self.db_path)
        self.assertAlmostEqual(tank["available_liters"], 7785.0, places=2)

    def test_single_sensor_fault_persists_null_and_separate_fault_alert(self) -> None:
        resp = self.client.post(
            "/api/telemetry",
            json=self._valid_payload(oxygen_percent=None, fault_mask=1),
            headers=self.auth_headers,
        )
        self.assertEqual(resp.status_code, 201)
        body = resp.get_json()
        self.assertEqual(body["operational_status"], "Normal")
        self.assertEqual(body["sensor_health"], "Sensor Fault")
        self.assertEqual(body["faulted_channels"], ["oxygen_percent"])

        readings = get_recent_readings(self.db_path)
        self.assertIsNone(readings[0]["oxygen_percent"])

        alerts = get_alerts(self.db_path)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["category"], "sensor_fault")

    def test_all_sensors_faulted_returns_insufficient_sensor_data(self) -> None:
        resp = self.client.post(
            "/api/telemetry",
            json=self._valid_payload(
                oxygen_percent=None,
                pressure_bar=None,
                flow_lpm=None,
                temperature_c=None,
                humidity_percent=None,
                fault_mask=15,
            ),
            headers=self.auth_headers,
        )
        self.assertEqual(resp.status_code, 201)
        body = resp.get_json()
        self.assertEqual(body["operational_status"], "Insufficient Sensor Data")
        self.assertNotEqual(body["operational_status"], "Normal")
        self.assertEqual(body["sensor_health"], "All Sensors Faulted")

        alerts_resp = self.client.get("/api/alerts")
        self.assertEqual(alerts_resp.status_code, 200)
        self.assertEqual(len(alerts_resp.get_json()["alerts"]), 1)

        devices_resp = self.client.get("/api/devices")
        self.assertEqual(devices_resp.status_code, 200)
        self.assertEqual(len(devices_resp.get_json()["devices"]), 1)


if __name__ == "__main__":
    unittest.main()
