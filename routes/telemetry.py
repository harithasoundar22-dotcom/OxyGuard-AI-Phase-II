"""Flask Blueprint for Phase II ESP32/simulator telemetry ingestion (Stage 2A)."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

import config
from db.database import utc_now_iso
from db.models import (
    apply_tank_consumption,
    get_alerts,
    get_devices,
    insert_alert,
    insert_reading,
    upsert_device,
)
from services.evaluator import evaluate_telemetry
from services.validation import TelemetryValidationError, validate_telemetry_payload

telemetry_bp = Blueprint("telemetry", __name__)


def _get_db_path() -> str:
    return str(current_app.config.get("DB_PATH") or config.DB_PATH)


def _is_authorized() -> bool:
    api_key = request.headers.get("X-API-Key", "").strip()
    configured = current_app.config.get("VALID_API_KEYS")
    valid_keys = configured if configured is not None else config.VALID_API_KEYS
    return bool(api_key) and api_key in valid_keys


@telemetry_bp.route("/api/telemetry", methods=["POST"])
def ingest_telemetry():
    """Authenticate, validate, evaluate, and persist ESP32 or simulated telemetry."""
    if not _is_authorized():
        return jsonify({"status": "error", "message": "Invalid or missing X-API-Key."}), 401

    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"status": "error", "message": "Request body must be valid JSON."}), 400

    try:
        reading = validate_telemetry_payload(payload)
    except TelemetryValidationError as exc:
        return jsonify({"status": "error", "errors": exc.errors}), 400

    evaluation = evaluate_telemetry(reading)
    db_path = _get_db_path()
    now_iso = utc_now_iso()

    upsert_device(
        db_path,
        device_id=reading.device_id,
        ward_name=reading.ward_name,
        firmware_version=reading.firmware_version,
        is_simulated=reading.is_simulated,
        status="online",
        seen_at=now_iso,
    )

    reading_id = insert_reading(
        db_path,
        device_id=reading.device_id,
        ward_name=reading.ward_name,
        oxygen_percent=reading.oxygen_percent,
        pressure_bar=reading.pressure_bar,
        flow_lpm=reading.flow_lpm,
        temperature_c=reading.temperature_c,
        humidity_percent=reading.humidity_percent,
        consumption_lph=reading.consumption_lph,
        is_simulated=reading.is_simulated,
        fault_mask=reading.fault_mask,
        faulted_channels=evaluation.faulted_or_unconfigured,
        sensor_health=evaluation.sensor_health,
        operational_status=evaluation.operational_status,
        timestamp=now_iso,
    )

    # Estimate liters consumed over a nominal 5-second telemetry interval
    if reading.flow_lpm is not None:
        liters_step = reading.flow_lpm * (5.0 / 60.0)
        apply_tank_consumption(db_path, liters_step)

    triggered_alerts = []
    for alert in evaluation.alerts:
        alert_id = insert_alert(
            db_path,
            ward_name=reading.ward_name,
            device_id=reading.device_id,
            severity=alert["severity"],
            category=alert["category"],
            message=alert["message"],
            timestamp=now_iso,
        )
        triggered_alerts.append({"id": alert_id, **alert})

    return (
        jsonify(
            {
                "status": "ok",
                "reading_id": reading_id,
                "timestamp": now_iso,
                "operational_status": evaluation.operational_status,
                "classification": evaluation.operational_status,
                "sensor_health": evaluation.sensor_health,
                "faulted_channels": evaluation.faulted_or_unconfigured,
                "is_simulated": reading.is_simulated,
                "ml_mode": "rule_fallback_stage2a",
                "threshold_notice": config.PROTOTYPE_THRESHOLD_NOTICE,
                "alerts_triggered": triggered_alerts,
            }
        ),
        201,
    )


@telemetry_bp.route("/api/devices", methods=["GET"])
def list_devices():
    """Return registered ESP32/simulated devices."""
    devices = get_devices(_get_db_path())
    return jsonify({"devices": devices})


@telemetry_bp.route("/api/alerts", methods=["GET"])
def list_alerts():
    """Return persisted alerts from SQLite."""
    include_ack = request.args.get("all", "false").lower() in {"1", "true", "yes"}
    alerts = get_alerts(_get_db_path(), include_acknowledged=include_ack)
    return jsonify({"alerts": alerts})
