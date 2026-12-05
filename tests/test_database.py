"""Tests for SQLite schema initialization and repository persistence."""

from __future__ import annotations

import os
import tempfile
import unittest

from db.database import get_connection, init_db
from db.models import (
    acknowledge_alert,
    apply_tank_consumption,
    get_alerts,
    get_devices,
    get_recent_readings,
    get_tank_state,
    insert_alert,
    insert_reading,
    refill_tank,
    upsert_device,
)


class TestDatabasePersistence(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.db_path = self._tmp.name
        init_db(self.db_path)

    def tearDown(self) -> None:
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_init_db_seeds_wards_and_tank(self) -> None:
        with get_connection(self.db_path) as conn:
            wards = conn.execute("SELECT name FROM wards ORDER BY name").fetchall()
        ward_names = [row["name"] for row in wards]
        self.assertEqual(ward_names, ["Emergency", "General Ward", "ICU", "OT"])

        tank = get_tank_state(self.db_path)
        self.assertEqual(tank["capacity_liters"], 10000.0)
        self.assertEqual(tank["available_liters"], 7800.0)

    def test_device_upsert_and_reading_preserves_nulls(self) -> None:
        upsert_device(
            self.db_path,
            device_id="ESP32-ICU-01",
            ward_name="ICU",
            firmware_version="0.2.0-phase2",
            is_simulated=True,
        )
        devices = get_devices(self.db_path)
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0]["device_id"], "ESP32-ICU-01")
        self.assertEqual(devices[0]["status"], "online")

        reading_id = insert_reading(
            self.db_path,
            device_id="ESP32-ICU-01",
            ward_name="ICU",
            oxygen_percent=None,  # Must persist as NULL, never 0.0
            pressure_bar=7.9,
            flow_lpm=185.0,
            temperature_c=23.5,
            humidity_percent=48.0,
            consumption_lph=170.2,
            is_simulated=True,
            fault_mask=1,
            faulted_channels=["oxygen_percent"],
            sensor_health="Sensor Fault",
            operational_status="Normal",
        )
        self.assertGreater(reading_id, 0)

        rows = get_recent_readings(self.db_path, ward_name="ICU", limit=5)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["oxygen_percent"])
        self.assertEqual(rows[0]["pressure_bar"], 7.9)
        self.assertEqual(rows[0]["sensor_health"], "Sensor Fault")

    def test_alert_lifecycle_and_tank_updates(self) -> None:
        alert_id = insert_alert(
            self.db_path,
            ward_name="ICU",
            device_id="ESP32-ICU-01",
            severity="Warning",
            category="sensor_fault",
            message="Oxygen channel faulted.",
        )
        active = get_alerts(self.db_path, include_acknowledged=False)
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["id"], alert_id)

        self.assertTrue(acknowledge_alert(self.db_path, alert_id))
        self.assertEqual(get_alerts(self.db_path, include_acknowledged=False), [])
        self.assertEqual(len(get_alerts(self.db_path, include_acknowledged=True)), 1)

        after_consume = apply_tank_consumption(self.db_path, 25.5)
        self.assertAlmostEqual(after_consume["available_liters"], 7774.5, places=2)

        after_refill = refill_tank(self.db_path)
        self.assertEqual(after_refill["available_liters"], 10000.0)


if __name__ == "__main__":
    unittest.main()
