"""Flask Blueprint for Phase II ESP32/simulator telemetry ingestion & alerts."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, current_app, jsonify, request

import config
from db.database import utc_now_iso
from db.models import (
    acknowledge_alert,
    apply_tank_consumption,
    get_alerts,
    get_devices,
    get_recent_readings,
    insert_alert,
    insert_reading,
    refill_tank,
    upsert_device,
)
from ml.inference import predict_telemetry
from services.evaluator import evaluate_telemetry
from services.validation import (
    TelemetryValidationError,
    ValidatedTelemetry,
    validate_telemetry_payload,
)
from simulator.esp32_sim import generate_telemetry_payload

telemetry_bp = Blueprint("telemetry", __name__)

VIRTUAL_SCENARIOS: tuple[dict[str, str], ...] = (
    {"id": "normal", "label": "Normal"},
    {"id": "leak", "label": "Leak"},
    {"id": "purity_drop", "label": "Purity Drop"},
    {"id": "demand_surge", "label": "Demand Surge"},
    {"id": "overheat", "label": "Overheat"},
    {"id": "sensor_fault", "label": "Sensor Fault"},
    {"id": "all_faulted", "label": "All Sensors Faulted"},
)
_VALID_SCENARIO_IDS: frozenset[str] = frozenset(item["id"] for item in VIRTUAL_SCENARIOS)


def _get_db_path() -> str:
    return str(current_app.config.get("DB_PATH") or config.DB_PATH)


def _is_simulation_enabled() -> bool:
    configured = current_app.config.get("SIMULATION_MODE")
    if configured is None:
        return config.SIMULATION_MODE
    return bool(configured)


def _is_authorized() -> bool:
    api_key = request.headers.get("X-API-Key", "").strip()
    configured = current_app.config.get("VALID_API_KEYS")
    valid_keys = configured if configured is not None else config.VALID_API_KEYS
    return bool(api_key) and api_key in valid_keys


def _process_telemetry_payload(payload: Any) -> tuple[dict[str, Any], ValidatedTelemetry]:
    """Validate, evaluate, run AI inference, and persist a telemetry payload.

    Shared by POST /api/telemetry (API-key protected) and
    POST /api/virtual-device/send (simulation-only dashboard bench).
    """
    reading = validate_telemetry_payload(payload)

    db_path = _get_db_path()
    now_iso = utc_now_iso()

    # 1. Deterministic safety & sensor-fault evaluation always runs first
    evaluation = evaluate_telemetry(reading)

    # 2. Hybrid AI inference (Isolation Forest + optional XGBoost / rule fallback)
    recent_ward = get_recent_readings(db_path, ward_name=reading.ward_name, limit=4)
    ai_pred = predict_telemetry(
        reading,
        recent_ward,
        rule_status=evaluation.operational_status,
        artifacts_dir=current_app.config.get("ML_ARTIFACTS_DIR"),
    )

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
        operational_status=ai_pred.final_status,
        anomaly_score=ai_pred.anomaly_score,
        is_anomaly=ai_pred.is_anomaly,
        timestamp=now_iso,
    )

    # Estimate liters consumed over a nominal 5-second telemetry interval
    if reading.flow_lpm is not None:
        liters_step = reading.flow_lpm * (5.0 / 60.0)
        apply_tank_consumption(db_path, liters_step)

    combined_alerts = evaluation.alerts + ai_pred.extra_alerts
    triggered_alerts = []
    for alert in combined_alerts:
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

    response_body: dict[str, Any] = {
        "status": "ok",
        "reading_id": reading_id,
        "timestamp": now_iso,
        "operational_status": ai_pred.final_status,
        "classification": ai_pred.final_status,
        "ai_status": ai_pred.ai_status,
        "ai_confidence": ai_pred.confidence,
        "sensor_health": evaluation.sensor_health,
        "faulted_channels": evaluation.faulted_or_unconfigured,
        "is_simulated": reading.is_simulated,
        "ml_mode": ai_pred.ml_mode,
        "anomaly": {
            "is_anomaly": ai_pred.is_anomaly,
            "confirmed_anomaly": ai_pred.confirmed_anomaly,
            "consecutive_anomalies": ai_pred.consecutive_anomalies,
            "score": ai_pred.anomaly_score,
            "confidence": ai_pred.anomaly_confidence,
            "potential_leak": ai_pred.potential_leak,
            "label": ai_pred.summary_label,
            "message": ai_pred.summary_message,
        },
        "threshold_notice": config.PROTOTYPE_THRESHOLD_NOTICE,
        "synthetic_metrics_notice": config.SYNTHETIC_METRICS_NOTICE,
        "alerts_triggered": triggered_alerts,
    }
    return response_body, reading


@telemetry_bp.route("/api/telemetry", methods=["POST"])
def ingest_telemetry():
    """Authenticate, validate, evaluate, run AI inference, and persist telemetry."""
    if not _is_authorized():
        return jsonify({"status": "error", "message": "Invalid or missing X-API-Key."}), 401

    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"status": "error", "message": "Request body must be valid JSON."}), 400

    try:
        response_body, _ = _process_telemetry_payload(payload)
    except TelemetryValidationError as exc:
        return jsonify({"status": "error", "errors": exc.errors}), 400

    return jsonify(response_body), 201


@telemetry_bp.route("/api/virtual-device/scenarios", methods=["GET"])
def list_virtual_scenarios():
    """Return available virtual hardware scenarios and ward names."""
    return jsonify(
        {
            "simulation_mode": _is_simulation_enabled(),
            "scenarios": list(VIRTUAL_SCENARIOS),
            "wards": [str(w["name"]) for w in config.DEFAULT_WARDS],
        }
    )


@telemetry_bp.route("/api/virtual-device/send", methods=["POST"])
def send_virtual_device_telemetry():
    """Ingest simulated telemetry from the dashboard Virtual Hardware Panel.

    Disabled when SIMULATION_MODE is False. Always forces is_simulated=True so
    simulated panel inputs can never be stored as physical hardware readings.
    Reuses the exact same validation, evaluation, AI, and SQLite pipeline as
    POST /api/telemetry.
    """
    if not _is_simulation_enabled():
        return (
            jsonify(
                {
                    "status": "error",
                    "message": "Virtual device endpoint is disabled when SIMULATION_MODE is false.",
                }
            ),
            403,
        )

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"status": "error", "message": "Request body must be a JSON object."}), 400

    raw_ward = body.get("ward", "ICU")
    if not isinstance(raw_ward, str) or not raw_ward.strip():
        return jsonify({"status": "error", "errors": ["ward must be a non-empty string."]}), 400
    ward = raw_ward.strip()

    raw_device_id = body.get("device_id")
    if raw_device_id is None or (isinstance(raw_device_id, str) and not raw_device_id.strip()):
        device_id = f"VIRTUAL-ESP32-{ward.upper().replace(' ', '-')}-01"
    elif isinstance(raw_device_id, str):
        device_id = raw_device_id.strip()
    else:
        return jsonify({"status": "error", "errors": ["device_id must be a string."]}), 400

    scenario_raw = body.get("scenario")
    scenario_used: str | None = None
    if scenario_raw is not None:
        if not isinstance(scenario_raw, str) or scenario_raw not in _VALID_SCENARIO_IDS:
            valid_list = ", ".join(sorted(_VALID_SCENARIO_IDS))
            return (
                jsonify(
                    {
                        "status": "error",
                        "errors": [f"Unknown scenario '{scenario_raw}'. Valid options: {valid_list}."],
                    }
                ),
                400,
            )
        step_raw = body.get("step", 0)
        if isinstance(step_raw, bool) or not isinstance(step_raw, int):
            return jsonify({"status": "error", "errors": ["step must be an integer."]}), 400
        scenario_used = scenario_raw
        telemetry_payload = generate_telemetry_payload(
            ward=ward,
            device_id=device_id,
            scenario=scenario_used,
            step=step_raw,
        )
        telemetry_payload["firmware_version"] = "virtual-panel-0.2.0"
        telemetry_payload["is_simulated"] = True
    else:
        telemetry_payload = {
            "device_id": device_id,
            "ward": ward,
            "firmware_version": "virtual-panel-0.2.0",
            "is_simulated": True,
            "fault_mask": body.get("fault_mask", 0),
            "faulted_channels": body.get("faulted_channels"),
            "unconfigured_channels": body.get("unconfigured_channels"),
            "oxygen_percent": body.get("oxygen_percent"),
            "pressure_bar": body.get("pressure_bar"),
            "flow_lpm": body.get("flow_lpm"),
            "temperature_c": body.get("temperature_c"),
        }
        if "humidity_percent" in body:
            telemetry_payload["humidity_percent"] = body.get("humidity_percent")

    try:
        response_body, reading = _process_telemetry_payload(telemetry_payload)
    except TelemetryValidationError as exc:
        return jsonify({"status": "error", "errors": exc.errors}), 400

    response_body["scenario"] = scenario_used
    response_body["reading"] = {
        "device_id": reading.device_id,
        "ward": reading.ward_name,
        "is_simulated": reading.is_simulated,
        "fault_mask": reading.fault_mask,
        "faulted_channels": response_body["faulted_channels"],
        "oxygen_percent": reading.oxygen_percent,
        "pressure_bar": reading.pressure_bar,
        "flow_lpm": reading.flow_lpm,
        "temperature_c": reading.temperature_c,
        "humidity_percent": reading.humidity_percent,
        "consumption_lph": reading.consumption_lph,
    }
    return jsonify(response_body), 201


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


@telemetry_bp.route("/api/alerts/<int:alert_id>/ack", methods=["POST"])
def ack_alert(alert_id: int):
    """Acknowledge a persisted alert by ID."""
    updated = acknowledge_alert(_get_db_path(), alert_id)
    if not updated:
        return (
            jsonify({"status": "error", "message": "Alert not found or already acknowledged."}),
            404,
        )
    return jsonify({"status": "ok", "alert_id": alert_id, "acknowledged": True})


@telemetry_bp.route("/api/tank/refill", methods=["POST"])
def refill_simulated_tank():
    """Reset simulated tank level for bench/demo testing."""
    body = request.get_json(silent=True) or {}
    target = body.get("available_liters")
    tank = refill_tank(_get_db_path(), available_liters=target)
    return jsonify({"status": "ok", "tank": tank, "is_simulated": True})
