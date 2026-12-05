"""SQLite repository functions for OxyGuard AI Phase II."""

from __future__ import annotations

import json
from typing import Any

from db.database import get_connection, utc_now_iso


def upsert_device(
    db_path: str | None,
    *,
    device_id: str,
    ward_name: str,
    firmware_version: str | None,
    is_simulated: bool,
    status: str = "online",
    seen_at: str | None = None,
) -> None:
    """Register or update an ESP32/simulated node heartbeat."""
    timestamp = seen_at or utc_now_iso()
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO devices (device_id, ward_name, firmware_version, is_simulated, last_seen, status)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(device_id) DO UPDATE SET
                ward_name = excluded.ward_name,
                firmware_version = COALESCE(excluded.firmware_version, devices.firmware_version),
                is_simulated = excluded.is_simulated,
                last_seen = excluded.last_seen,
                status = excluded.status
            """,
            (
                device_id,
                ward_name,
                firmware_version,
                1 if is_simulated else 0,
                timestamp,
                status,
            ),
        )


def insert_reading(
    db_path: str | None,
    *,
    device_id: str,
    ward_name: str,
    oxygen_percent: float | None,
    pressure_bar: float | None,
    flow_lpm: float | None,
    temperature_c: float | None,
    humidity_percent: float | None,
    consumption_lph: float | None,
    is_simulated: bool,
    fault_mask: int,
    faulted_channels: list[str],
    sensor_health: str,
    operational_status: str,
    anomaly_score: float | None = None,
    is_anomaly: bool = False,
    timestamp: str | None = None,
) -> int:
    """Insert a validated sensor reading and return its row ID."""
    ts = timestamp or utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO sensor_readings (
                timestamp, device_id, ward_name,
                oxygen_percent, pressure_bar, flow_lpm, temperature_c,
                humidity_percent, consumption_lph, is_simulated,
                fault_mask, faulted_channels, sensor_health,
                operational_status, anomaly_score, is_anomaly
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ts,
                device_id,
                ward_name,
                oxygen_percent,
                pressure_bar,
                flow_lpm,
                temperature_c,
                humidity_percent,
                consumption_lph,
                1 if is_simulated else 0,
                fault_mask,
                json.dumps(faulted_channels),
                sensor_health,
                operational_status,
                anomaly_score,
                1 if is_anomaly else 0,
            ),
        )
        return int(cursor.lastrowid)


def get_recent_readings(
    db_path: str | None,
    *,
    ward_name: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Fetch most recent readings, optionally filtered by ward."""
    query = "SELECT * FROM sensor_readings"
    params: list[Any] = []
    if ward_name:
        query += " WHERE ward_name = ?"
        params.append(ward_name)
    query += " ORDER BY id DESC LIMIT ?"
    params.append(limit)

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def insert_alert(
    db_path: str | None,
    *,
    ward_name: str,
    device_id: str,
    severity: str,
    category: str,
    message: str,
    timestamp: str | None = None,
) -> int:
    """Persist an operational or sensor-fault alert and return its ID."""
    ts = timestamp or utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO alerts (timestamp, ward_name, device_id, severity, category, message)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (ts, ward_name, device_id, severity, category, message),
        )
        return int(cursor.lastrowid)


def get_alerts(
    db_path: str | None,
    *,
    include_acknowledged: bool = False,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return alerts ordered newest-first."""
    query = "SELECT * FROM alerts"
    params: list[Any] = []
    if not include_acknowledged:
        query += " WHERE acknowledged = 0"
    query += " ORDER BY id DESC LIMIT ?"
    params.append(limit)

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def acknowledge_alert(db_path: str | None, alert_id: int) -> bool:
    """Mark an alert as acknowledged; returns True if a row was updated."""
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE alerts
            SET acknowledged = 1, acknowledged_at = ?
            WHERE id = ? AND acknowledged = 0
            """,
            (now, alert_id),
        )
        return cursor.rowcount > 0


def get_devices(db_path: str | None) -> list[dict[str, Any]]:
    """Return all registered devices."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM devices ORDER BY device_id ASC"
        ).fetchall()
    return [dict(row) for row in rows]


def get_tank_state(db_path: str | None) -> dict[str, Any]:
    """Return the current simulated tank capacity and remaining liters."""
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM tank_state WHERE id = 1").fetchone()
    if row is None:
        raise RuntimeError("tank_state row not initialized; call init_db() first.")
    return dict(row)


def apply_tank_consumption(db_path: str | None, liters_consumed: float) -> dict[str, Any]:
    """Subtract non-negative liters consumed from tank_state (floored at 0)."""
    now = utc_now_iso()
    delta = max(0.0, float(liters_consumed))
    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE tank_state
            SET available_liters = MAX(0.0, available_liters - ?),
                updated_at = ?
            WHERE id = 1
            """,
            (delta, now),
        )
        row = conn.execute("SELECT * FROM tank_state WHERE id = 1").fetchone()
    return dict(row)


def refill_tank(db_path: str | None, available_liters: float | None = None) -> dict[str, Any]:
    """Reset simulated tank level to capacity or an explicit level."""
    now = utc_now_iso()
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT capacity_liters FROM tank_state WHERE id = 1").fetchone()
        capacity = float(row["capacity_liters"]) if row else 10000.0
        target = capacity if available_liters is None else min(capacity, max(0.0, float(available_liters)))
        conn.execute(
            """
            UPDATE tank_state
            SET available_liters = ?, updated_at = ?
            WHERE id = 1
            """,
            (target, now),
        )
        updated = conn.execute("SELECT * FROM tank_state WHERE id = 1").fetchone()
    return dict(updated)


def get_latest_ward_readings(db_path: str | None) -> list[dict[str, Any]]:
    """Return the latest sensor reading for each ward present in sensor_readings."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT sr.*
            FROM sensor_readings sr
            INNER JOIN (
                SELECT ward_name, MAX(id) AS max_id
                FROM sensor_readings
                GROUP BY ward_name
            ) latest ON sr.id = latest.max_id
            ORDER BY sr.ward_name ASC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def get_chart_readings(
    db_path: str | None,
    *,
    hours: int = 24,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Return readings within the trailing `hours` window ordered oldest-first."""
    import datetime

    cutoff = (
        datetime.datetime.now(datetime.timezone.utc)
        - datetime.timedelta(hours=max(1, int(hours)))
    ).isoformat()
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT *
                FROM sensor_readings
                WHERE timestamp >= ?
                ORDER BY id DESC
                LIMIT ?
            ) sub
            ORDER BY id ASC
            """,
            (cutoff, limit),
        ).fetchall()
    return [dict(row) for row in rows]
