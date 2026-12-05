"""SQLite database connection and schema initialization."""

from __future__ import annotations

import datetime
import sqlite3
from contextlib import contextmanager
from typing import Iterator

import config

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS wards (
    name TEXT PRIMARY KEY,
    baseline_flow_lpm REAL NOT NULL,
    min_pressure_bar REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY,
    ward_name TEXT NOT NULL,
    firmware_version TEXT,
    is_simulated INTEGER NOT NULL DEFAULT 1,
    last_seen TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'online'
);

CREATE TABLE IF NOT EXISTS sensor_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    device_id TEXT NOT NULL,
    ward_name TEXT NOT NULL,
    oxygen_percent REAL,
    pressure_bar REAL,
    flow_lpm REAL,
    temperature_c REAL,
    humidity_percent REAL,
    consumption_lph REAL,
    is_simulated INTEGER NOT NULL DEFAULT 1,
    fault_mask INTEGER NOT NULL DEFAULT 0,
    faulted_channels TEXT NOT NULL DEFAULT '[]',
    sensor_health TEXT NOT NULL,
    operational_status TEXT NOT NULL,
    anomaly_score REAL,
    is_anomaly INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (device_id) REFERENCES devices(device_id)
);

CREATE INDEX IF NOT EXISTS idx_readings_timestamp
    ON sensor_readings(timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_readings_ward_time
    ON sensor_readings(ward_name, timestamp DESC);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    ward_name TEXT NOT NULL,
    device_id TEXT NOT NULL,
    severity TEXT NOT NULL,
    category TEXT NOT NULL,
    message TEXT NOT NULL,
    acknowledged INTEGER NOT NULL DEFAULT 0,
    acknowledged_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_alerts_ack_time
    ON alerts(acknowledged, timestamp DESC);

CREATE TABLE IF NOT EXISTS tank_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    capacity_liters REAL NOT NULL,
    available_liters REAL NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


@contextmanager
def get_connection(db_path: str | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a configured SQLite connection with commit/rollback handling."""
    path = db_path or config.DB_PATH
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str | None = None) -> None:
    """Create schema tables and seed default wards and tank state if absent."""
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        for ward in config.DEFAULT_WARDS:
            conn.execute(
                """
                INSERT OR IGNORE INTO wards (name, baseline_flow_lpm, min_pressure_bar)
                VALUES (?, ?, ?)
                """,
                (ward["name"], ward["baseline_flow_lpm"], ward["min_pressure_bar"]),
            )
        conn.execute(
            """
            INSERT OR IGNORE INTO tank_state (id, capacity_liters, available_liters, updated_at)
            VALUES (1, ?, ?, ?)
            """,
            (
                config.DEFAULT_TANK_CAPACITY_LITERS,
                config.DEFAULT_TANK_AVAILABLE_LITERS,
                now,
            ),
        )
