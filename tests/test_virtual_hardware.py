"""Automated tests for the Virtual Hardware Panel backend API.

All tests run against isolated temporary SQLite databases so the user's
oxyguard.db is never modified or reset.
"""

from __future__ import annotations

import os
import tempfile
import unittest

from app import create_app
from db.models import get_alerts, get_devices, get_recent_readings, get_tank_state


class TestVirtualHardwareAPI(unittest.TestCase):
    def _make_app(self, *, simulation_mode: bool = True):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self._temp_dbs.append(tmp.name)
        app = create_app(
            {
                "TESTING": True,
                "DB_PATH": tmp.name,
                "VALID_API_KEYS": frozenset({"test-key-vhw"}),
                "SIMULATION_MODE": simulation_mode,
            }
        )
        return app, app.test_client(), tmp.name

    def setUp(self) -> None:
        self._temp_dbs: list[str] = []
        self.app, self.client, self.db_path = self._make_app(simulation_mode=True)

    def tearDown(self) -> None:
        for path in self._temp_dbs:
            if os.path.exists(path):
                os.remove(path)

    def test_list_virtual_scenarios_returns_all_seven_and_wards(self) -> None:
        resp = self.client.get("/api/virtual-device/scenarios")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertTrue(body["simulation_mode"])
        scenario_ids = [item["id"] for item in body["scenarios"]]
        self.assertEqual(
            scenario_ids,
            [
                "normal",
                "leak",
                "purity_drop",
                "demand_surge",
                "overheat",
                "sensor_fault",
                "all_faulted",
            ],
        )
        self.assertEqual(body["wards"], ["ICU", "Emergency", "OT", "General Ward"])

    def test_all_seven_scenarios_persist_and_return_expected_statuses(self) -> None:
        expected = {
            "normal": ("Normal", "Healthy"),
            "leak": ("Critical", "Healthy"),
            "purity_drop": ("Critical", "Healthy"),
            "demand_surge": ("Warning", "Healthy"),
            "overheat": ("Critical", "Healthy"),
            "sensor_fault": ("Normal", "Sensor Fault"),
            "all_faulted": ("Insufficient Sensor Data", "All Sensors Faulted"),
        }
        for scenario_id, (exp_status, exp_health) in expected.items():
            with self.subTest(scenario=scenario_id):
                _, client, db_path = self._make_app(simulation_mode=True)
                resp = client.post(
                    "/api/virtual-device/send",
                    json={"scenario": scenario_id, "ward": "ICU", "step": 1},
                )
                self.assertEqual(resp.status_code, 201)
                body = resp.get_json()
                self.assertEqual(body["scenario"], scenario_id)
                self.assertEqual(body["operational_status"], exp_status)
                self.assertEqual(body["sensor_health"], exp_health)
                self.assertTrue(body["is_simulated"])
                self.assertTrue(body["reading"]["is_simulated"])
                self.assertEqual(body["reading"]["device_id"], "VIRTUAL-ESP32-ICU-01")
                self.assertIn("NOT CLINICALLY VALIDATED", body["threshold_notice"])

                rows = get_recent_readings(db_path, limit=5)
                self.assertEqual(len(rows), 1)
                row = rows[0]
                self.assertEqual(row["is_simulated"], 1)
                self.assertEqual(row["operational_status"], exp_status)
                self.assertEqual(row["sensor_health"], exp_health)

                if scenario_id == "sensor_fault":
                    self.assertIsNone(row["oxygen_percent"])
                    self.assertIsNone(body["reading"]["oxygen_percent"])
                    self.assertEqual(body["faulted_channels"], ["oxygen_percent"])
                elif scenario_id == "all_faulted":
                    self.assertIsNone(row["oxygen_percent"])
                    self.assertIsNone(row["pressure_bar"])
                    self.assertIsNone(row["flow_lpm"])
                    self.assertIsNone(row["temperature_c"])
                    self.assertIsNone(row["consumption_lph"])
                    self.assertNotEqual(body["operational_status"], "Normal")

    def test_manual_slider_payloads_normal_warning_and_critical(self) -> None:
        # Normal
        resp_norm = self.client.post(
            "/api/virtual-device/send",
            json={
                "ward": "ICU",
                "oxygen_percent": 95.6,
                "pressure_bar": 7.9,
                "flow_lpm": 185.0,
                "temperature_c": 23.4,
            },
        )
        self.assertEqual(resp_norm.status_code, 201)
        self.assertEqual(resp_norm.get_json()["operational_status"], "Normal")
        self.assertEqual(resp_norm.get_json()["sensor_health"], "Healthy")

        # Warning (pressure dip)
        resp_warn = self.client.post(
            "/api/virtual-device/send",
            json={
                "ward": "Emergency",
                "oxygen_percent": 95.4,
                "pressure_bar": 4.2,
                "flow_lpm": 120.0,
                "temperature_c": 24.1,
            },
        )
        self.assertEqual(resp_warn.status_code, 201)
        self.assertEqual(resp_warn.get_json()["operational_status"], "Warning")

        # Critical (low O2 concentration)
        resp_crit_o2 = self.client.post(
            "/api/virtual-device/send",
            json={
                "ward": "OT",
                "oxygen_percent": 87.0,
                "pressure_bar": 8.0,
                "flow_lpm": 75.0,
                "temperature_c": 21.8,
            },
        )
        self.assertEqual(resp_crit_o2.status_code, 201)
        self.assertEqual(resp_crit_o2.get_json()["operational_status"], "Critical")

        # Critical (overheat)
        resp_crit_temp = self.client.post(
            "/api/virtual-device/send",
            json={
                "ward": "General Ward",
                "oxygen_percent": 95.2,
                "pressure_bar": 7.5,
                "flow_lpm": 65.0,
                "temperature_c": 42.0,
            },
        )
        self.assertEqual(resp_crit_temp.status_code, 201)
        self.assertEqual(resp_crit_temp.get_json()["operational_status"], "Critical")

        self.assertEqual(len(get_recent_readings(self.db_path, limit=10)), 4)
        self.assertGreaterEqual(len(get_alerts(self.db_path)), 3)
        self.assertEqual(len(get_devices(self.db_path)), 4)

    def test_manual_single_and_all_sensor_faults_preserve_null(self) -> None:
        resp_single = self.client.post(
            "/api/virtual-device/send",
            json={
                "ward": "ICU",
                "oxygen_percent": None,
                "pressure_bar": 7.9,
                "flow_lpm": 185.0,
                "temperature_c": 23.4,
                "fault_mask": 1,
                "faulted_channels": ["oxygen_percent"],
            },
        )
        self.assertEqual(resp_single.status_code, 201)
        single = resp_single.get_json()
        self.assertEqual(single["operational_status"], "Normal")
        self.assertEqual(single["sensor_health"], "Sensor Fault")
        self.assertIsNone(single["reading"]["oxygen_percent"])

        resp_all = self.client.post(
            "/api/virtual-device/send",
            json={
                "ward": "OT",
                "oxygen_percent": None,
                "pressure_bar": None,
                "flow_lpm": None,
                "temperature_c": None,
                "fault_mask": 15,
                "faulted_channels": [
                    "oxygen_percent",
                    "pressure_bar",
                    "flow_lpm",
                    "temperature_c",
                ],
            },
        )
        self.assertEqual(resp_all.status_code, 201)
        all_body = resp_all.get_json()
        self.assertEqual(all_body["operational_status"], "Insufficient Sensor Data")
        self.assertEqual(all_body["sensor_health"], "All Sensors Faulted")

        rows = get_recent_readings(self.db_path, limit=5)
        ot_row = next(r for r in rows if r["ward_name"] == "OT")
        self.assertIsNone(ot_row["oxygen_percent"])
        self.assertIsNone(ot_row["pressure_bar"])
        self.assertIsNone(ot_row["flow_lpm"])
        self.assertIsNone(ot_row["temperature_c"])
        self.assertIsNone(ot_row["consumption_lph"])

    def test_invalid_payloads_and_unknown_scenario_rejected_400(self) -> None:
        bad_cases = [
            {"scenario": "does_not_exist", "ward": "ICU"},
            {"scenario": "normal", "ward": "ICU", "step": "not-an-int"},
            {
                "ward": "ICU",
                "oxygen_percent": 95.6,
                "pressure_bar": 99.0,  # out of bounds
                "flow_lpm": 185.0,
                "temperature_c": 23.4,
            },
            {
                "ward": "ICU",
                "oxygen_percent": None,  # unmarked null
                "pressure_bar": 7.9,
                "flow_lpm": 185.0,
                "temperature_c": 23.4,
                "fault_mask": 0,
            },
        ]
        for payload in bad_cases:
            with self.subTest(payload=payload):
                resp = self.client.post("/api/virtual-device/send", json=payload)
                self.assertEqual(resp.status_code, 400)

        self.assertEqual(get_recent_readings(self.db_path, limit=5), [])

    def test_virtual_device_cannot_spoof_real_hardware_flag(self) -> None:
        resp = self.client.post(
            "/api/virtual-device/send",
            json={
                "ward": "ICU",
                "is_simulated": False,
                "oxygen_percent": 95.6,
                "pressure_bar": 7.9,
                "flow_lpm": 185.0,
                "temperature_c": 23.4,
            },
        )
        self.assertEqual(resp.status_code, 201)
        body = resp.get_json()
        self.assertTrue(body["is_simulated"])
        self.assertTrue(body["reading"]["is_simulated"])
        row = get_recent_readings(self.db_path, limit=1)[0]
        self.assertEqual(row["is_simulated"], 1)

    def test_virtual_device_disabled_when_simulation_mode_false(self) -> None:
        _, client, db_path = self._make_app(simulation_mode=False)
        meta = client.get("/api/virtual-device/scenarios").get_json()
        self.assertFalse(meta["simulation_mode"])

        resp = client.post(
            "/api/virtual-device/send",
            json={"scenario": "normal", "ward": "ICU"},
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(get_recent_readings(db_path, limit=5), [])

    def test_api_telemetry_still_requires_api_key(self) -> None:
        payload = {
            "device_id": "ESP32-ICU-01",
            "ward": "ICU",
            "is_simulated": True,
            "fault_mask": 0,
            "oxygen_percent": 95.6,
            "pressure_bar": 7.9,
            "flow_lpm": 185.0,
            "temperature_c": 23.4,
            "humidity_percent": 48.0,
        }
        self.assertEqual(
            self.client.post("/api/telemetry", json=payload).status_code, 401
        )
        self.assertEqual(
            self.client.post(
                "/api/telemetry",
                json=payload,
                headers={"X-API-Key": "wrong-key"},
            ).status_code,
            401,
        )
        resp_ok = self.client.post(
            "/api/telemetry",
            json=payload,
            headers={"X-API-Key": "test-key-vhw"},
        )
        self.assertEqual(resp_ok.status_code, 201)

    def test_refill_tank_resets_after_virtual_consumption(self) -> None:
        before = get_tank_state(self.db_path)["available_liters"]
        resp = self.client.post(
            "/api/virtual-device/send",
            json={
                "ward": "ICU",
                "oxygen_percent": 95.6,
                "pressure_bar": 7.9,
                "flow_lpm": 180.0,
                "temperature_c": 23.4,
            },
        )
        self.assertEqual(resp.status_code, 201)
        after_send = get_tank_state(self.db_path)["available_liters"]
        self.assertLess(after_send, before)

        refill_resp = self.client.post("/api/tank/refill", json={})
        self.assertEqual(refill_resp.status_code, 200)
        self.assertEqual(refill_resp.get_json()["tank"]["available_liters"], 10000.0)

    def test_dashboard_renders_virtual_hardware_panel_and_static_assets(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        html = home.get_data(as_text=True)

        required_markers = (
            "section-virtual-hw",
            "virtual_hardware.css",
            "virtual_hardware.js",
            "ESP-WROOM-32",
            "vhwO2Slider",
            "vhwPressureSlider",
            "vhwFlowSlider",
            "vhwTempSlider",
            "vhwTempNumber",
            "vhwOledScreen",
            "vhwLedGreen",
            "vhwLedYellow",
            "vhwLedRed",
            "vhwBuzzer",
            "vhwScenarioGrid",
            "vhwAutoStreamBtn",
            "vhwMuteBtn",
            "refillTankBtn",
            "SIMULATED HARDWARE",
        )
        for marker in required_markers:
            self.assertIn(marker, html, msg=f"Missing dashboard marker: {marker}")

        css_resp = self.client.get("/static/virtual_hardware.css")
        self.assertEqual(css_resp.status_code, 200)
        self.assertIn("esp32-pcb", css_resp.get_data(as_text=True))

        js_resp = self.client.get("/static/virtual_hardware.js")
        self.assertEqual(js_resp.status_code, 200)
        js_text = js_resp.get_data(as_text=True)
        self.assertIn("/api/virtual-device/send", js_text)
        self.assertIn("/api/virtual-device/scenarios", js_text)
        self.assertIn("/api/tank/refill", js_text)


if __name__ == "__main__":
    unittest.main()
