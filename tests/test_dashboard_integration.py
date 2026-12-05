"""End-to-end Flask + SQLite + AI + Dashboard integration tests."""

from __future__ import annotations

import os
import tempfile
import unittest

from app import create_app

PHASE1_DASHBOARD_KEYS = {
    "oxygen_pressure",
    "flow_rate",
    "consumption",
    "estimated_supply_hours",
    "active_alerts",
    "remaining_percent",
    "available_liters",
    "predicted_consumption_rate",
    "estimated_remaining_time",
    "ai_recommendation",
    "anomaly",
    "forecast",
    "ward_status",
    "alerts",
    "workflow",
    "ai_layer",
    "series",
}


class TestDashboardIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.db_path = self._tmp.name

        self.app = create_app(
            {
                "TESTING": True,
                "DB_PATH": self.db_path,
                "VALID_API_KEYS": frozenset({"test-dashboard-key"}),
            }
        )
        self.client = self.app.test_client()
        self.headers = {"X-API-Key": "test-dashboard-key"}

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_empty_db_preserves_phase1_routes_and_keys(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        html = home.get_data(as_text=True)
        self.assertIn("OxyGuard AI", html)
        self.assertIn("NOT CLINICALLY VALIDATED", html)

        dash = self.client.get("/api/dashboard")
        self.assertEqual(dash.status_code, 200)
        body = dash.get_json()
        self.assertTrue(PHASE1_DASHBOARD_KEYS.issubset(body.keys()))
        self.assertEqual(body["operational_status"], "Normal")
        self.assertEqual(body["sensor_health"], "Healthy")

        chart = self.client.get("/api/chart/24")
        self.assertEqual(chart.status_code, 200)
        chart_json = chart.get_json()
        self.assertEqual(chart_json["data_source"], "baseline_simulation")
        self.assertIn("oxygen_percent", chart_json)
        self.assertIn("temperature_c", chart_json)

        summary = self.client.get("/api/summary")
        self.assertEqual(summary.status_code, 200)
        self.assertEqual(len(summary.get_json()["dashboard_deck"]), 5)

    def test_live_ingestion_updates_dashboard_alerts_and_ack(self) -> None:
        # 1. Normal ICU telemetry
        resp1 = self.client.post(
            "/api/telemetry",
            json={
                "device_id": "ESP32-ICU-01",
                "ward": "ICU",
                "is_simulated": True,
                "fault_mask": 0,
                "oxygen_percent": 95.6,
                "pressure_bar": 7.9,
                "flow_lpm": 185.0,
                "temperature_c": 23.4,
                "humidity_percent": 48.0,
            },
            headers=self.headers,
        )
        self.assertEqual(resp1.status_code, 201)

        # 2. Critical leak telemetry in Emergency ward
        resp2 = self.client.post(
            "/api/telemetry",
            json={
                "device_id": "ESP32-ER-01",
                "ward": "Emergency",
                "is_simulated": True,
                "fault_mask": 0,
                "oxygen_percent": 95.1,
                "pressure_bar": 3.0,
                "flow_lpm": 320.0,
                "temperature_c": 24.5,
                "humidity_percent": 50.0,
            },
            headers=self.headers,
        )
        self.assertEqual(resp2.status_code, 201)
        self.assertEqual(resp2.get_json()["operational_status"], "Critical")

        dash = self.client.get("/api/dashboard").get_json()
        self.assertTrue(PHASE1_DASHBOARD_KEYS.issubset(dash.keys()))
        self.assertEqual(dash["operational_status"], "Critical")
        self.assertEqual(dash["sensor_health"], "Healthy")
        self.assertGreaterEqual(dash["active_alerts"], 1)

        chart = self.client.get("/api/chart/24").get_json()
        self.assertEqual(chart["data_source"], "sqlite")
        self.assertEqual(len(chart["times"]), 2)

        # Acknowledge first active alert and verify active count decreases while history retains it
        alert_id = dash["alert_items"][0]["id"]
        ack_resp = self.client.post(f"/api/alerts/{alert_id}/ack")
        self.assertEqual(ack_resp.status_code, 200)

        active_after = self.client.get("/api/alerts").get_json()["alerts"]
        all_history = self.client.get("/api/alerts?all=true").get_json()["alerts"]
        self.assertLess(len(active_after), len(all_history))

        # Tank refill endpoint verification
        refill_resp = self.client.post("/api/tank/refill", json={"available_liters": 9000.0})
        self.assertEqual(refill_resp.status_code, 200)
        self.assertEqual(refill_resp.get_json()["tank"]["available_liters"], 9000.0)

    def test_dashboard_never_shows_normal_when_all_sensors_faulted(self) -> None:
        resp = self.client.post(
            "/api/telemetry",
            json={
                "device_id": "ESP32-ICU-01",
                "ward": "ICU",
                "is_simulated": True,
                "fault_mask": 15,
                "faulted_channels": [
                    "oxygen_percent",
                    "pressure_bar",
                    "flow_lpm",
                    "temperature_c",
                ],
                "oxygen_percent": None,
                "pressure_bar": None,
                "flow_lpm": None,
                "temperature_c": None,
                "humidity_percent": None,
            },
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 201)

        dash = self.client.get("/api/dashboard").get_json()
        self.assertEqual(dash["operational_status"], "Insufficient Sensor Data")
        self.assertNotEqual(dash["operational_status"], "Normal")
        self.assertEqual(dash["sensor_health"], "All Sensors Faulted")
        self.assertIsNone(dash["oxygen_pressure"])
        self.assertIsNone(dash["oxygen_percent"])


if __name__ == "__main__":
    unittest.main()
