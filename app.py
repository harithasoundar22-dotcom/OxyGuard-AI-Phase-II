"""OxyGuard AI Flask application (Phase II integrated backend & dashboard)."""

from __future__ import annotations

import datetime
import json
import random
from pathlib import Path
from typing import Any

from flask import Flask, current_app, jsonify, render_template

import config
from db.database import init_db
from db.models import (
    get_alerts,
    get_chart_readings,
    get_latest_ward_readings,
    get_recent_readings,
    get_tank_state,
)
from routes.telemetry import telemetry_bp
from services.evaluator import (
    HEALTH_ALL_FAULTED,
    HEALTH_HEALTHY,
    HEALTH_SENSOR_FAULT,
    STATUS_CRITICAL,
    STATUS_INSUFFICIENT,
    STATUS_NORMAL,
    STATUS_WARNING,
)

BASE_TIME = datetime.datetime.now()

_STATUS_PRIORITY = {
    STATUS_NORMAL: 0,
    STATUS_WARNING: 1,
    STATUS_CRITICAL: 2,
}


def _load_model_metadata(artifacts_dir: str | Path | None = None) -> dict[str, Any] | None:
    base = Path(artifacts_dir) if artifacts_dir else Path(__file__).resolve().parent / "ml" / "artifacts"
    meta_path = base / "model_metadata.json"
    if not meta_path.exists():
        return None
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _risk_badge(status: str, sensor_health: str) -> str:
    if status == STATUS_INSUFFICIENT:
        return "⚪ Unavailable"
    if status == STATUS_CRITICAL:
        return "🔴 High"
    if status == STATUS_WARNING or sensor_health != HEALTH_HEALTHY:
        return "🟡 Medium"
    return "🟢 Low"


def _mean_valid(values: list[float | None]) -> float | None:
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return None
    return round(sum(clean) / len(clean), 2)


def _sum_valid(values: list[float | None]) -> float | None:
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return None
    return round(sum(clean), 1)


def generate_series(base_time: datetime.datetime, hours: int):
    """Phase I fallback simulated time-series when SQLite has no readings yet."""
    pressure = []
    flow = []
    consumption = []
    o2_purity = []
    temperature = []
    times = []
    count = max(4, int(hours) * 4)
    for i in range(count):
        ts = base_time - datetime.timedelta(minutes=15 * (count - i - 1))
        times.append(ts.strftime("%H:%M"))
        pressure_val = round(7.8 + random.uniform(-0.25, 0.3), 2)
        flow_val = round(380 + random.uniform(-30, 40), 1)
        consumption_val = round(flow_val * 0.92, 1)
        pressure.append(pressure_val)
        flow.append(flow_val)
        consumption.append(consumption_val)
        o2_purity.append(round(95.5 + random.uniform(-0.3, 0.3), 2))
        temperature.append(round(23.4 + random.uniform(-0.4, 0.4), 2))
    return times, pressure, flow, consumption, o2_purity, temperature


def _build_dashboard_payload(db_path: str, artifacts_dir: str | Path | None) -> dict[str, Any]:
    now = datetime.datetime.now()
    latest_wards = get_latest_ward_readings(db_path)
    recent = get_recent_readings(db_path, limit=24)
    tank = get_tank_state(db_path)
    active_alerts_rows = get_alerts(db_path, include_acknowledged=False, limit=100)
    all_alerts_rows = get_alerts(db_path, include_acknowledged=True, limit=100)
    metadata = _load_model_metadata(artifacts_dir)

    capacity = float(tank["capacity_liters"])
    available_liters = round(float(tank["available_liters"]), 1)
    remaining_percent = round((available_liters / capacity) * 100.0, 1) if capacity > 0 else 0.0

    # Group active alerts into Phase I compatible buckets
    alerts_grouped: dict[str, list[str]] = {
        "critical": [],
        "warning": [],
        "information": [],
    }
    for item in active_alerts_rows:
        sev = str(item["severity"]).lower()
        msg = str(item["message"])
        if sev == "critical":
            alerts_grouped["critical"].append(msg)
        elif sev == "warning":
            alerts_grouped["warning"].append(msg)
        else:
            alerts_grouped["information"].append(msg)

    if not latest_wards:
        # Cold-start baseline simulation (preserves all Phase I response keys)
        times, pressure_s, flow_s, consumption_s, o2_s, temp_s = generate_series(now, 24)
        baseline_rate = 409.4
        est_hours = round(available_liters / baseline_rate, 1)
        ward_rows = [
            {
                "ward": str(w["name"]),
                "consumption": f"{round(float(w['baseline_flow_lpm']) * 0.92, 1)} L/hr",
                "status": STATUS_NORMAL,
                "sensor_health": HEALTH_HEALTHY,
                "risk": "🟢 Low",
                "oxygen_percent": 95.6,
                "pressure_bar": 7.9,
                "temperature_c": 23.4,
                "is_simulated": True,
            }
            for w in config.DEFAULT_WARDS
        ]
        alerts_grouped["information"].append(
            "Simulation mode active. Waiting for ESP32 or simulator telemetry."
        )
        return {
            "oxygen_pressure": 7.9,
            "oxygen_percent": 95.6,
            "temperature_c": 23.4,
            "flow_rate": 445.0,
            "consumption": baseline_rate,
            "estimated_supply_hours": est_hours,
            "active_alerts": len(active_alerts_rows),
            "remaining_percent": remaining_percent,
            "available_liters": available_liters,
            "predicted_consumption_rate": baseline_rate,
            "estimated_remaining_time": est_hours,
            "operational_status": STATUS_NORMAL,
            "sensor_health": HEALTH_HEALTHY,
            "faulted_channels": [],
            "is_simulated": config.SIMULATION_MODE,
            "ml_mode": "simulation_baseline",
            "ai_recommendation": (
                f"Simulation estimate: refill within {max(1.0, round(est_hours - 4.0, 1))} hours."
            ),
            "anomaly": {
                "label": "Awaiting Live Telemetry",
                "message": "Baseline simulation active; no anomalies reported.",
                "confidence": 0.0,
                "status": "Monitoring",
                "is_anomaly": False,
                "score": None,
            },
            "forecast": {
                "next_4h": round(baseline_rate * 4, 1),
                "next_12h": round(baseline_rate * 12, 1),
                "next_24h": round(baseline_rate * 24, 1),
                "peak_demand": "2:00 PM (Simulated)",
                "simulation_only": True,
            },
            "ward_status": ward_rows,
            "alerts": alerts_grouped,
            "alert_items": all_alerts_rows,
            "workflow": "Sensors (HAL/Sim) → ESP32 → Flask Validation → SQLite → Isolation Forest + Rules → Dashboard → Alerts",
            "ai_layer": [
                "Deterministic Prototype Rules (Priority Safety Floor)",
                "Isolation Forest → Anomaly Detection (Simulation Only)",
                "XGBoost (Optional) / Rule Fallback → Normal / Warning / Critical",
            ],
            "model_metadata": metadata,
            "prototype_notice": config.PROTOTYPE_THRESHOLD_NOTICE,
            "synthetic_metrics_notice": config.SYNTHETIC_METRICS_NOTICE,
            "series": [times, pressure_s, flow_s, consumption_s, o2_s, temp_s],
        }

    # Aggregate live SQLite ward telemetry
    by_ward = {row["ward_name"]: row for row in latest_wards}
    oxygen_pressure = _mean_valid([r["pressure_bar"] for r in latest_wards])
    oxygen_percent = _mean_valid([r["oxygen_percent"] for r in latest_wards])
    temperature_c = _mean_valid([r["temperature_c"] for r in latest_wards])
    flow_rate = _sum_valid([r["flow_lpm"] for r in latest_wards])
    consumption = _sum_valid([r["consumption_lph"] for r in latest_wards])

    ward_statuses = [str(r["operational_status"]) for r in latest_wards]
    ward_healths = [str(r["sensor_health"]) for r in latest_wards]

    if all(s == STATUS_INSUFFICIENT for s in ward_statuses):
        overall_status = STATUS_INSUFFICIENT
    else:
        non_insuff = [s for s in ward_statuses if s != STATUS_INSUFFICIENT]
        overall_status = max(non_insuff, key=lambda s: _STATUS_PRIORITY.get(s, 0))

    if all(h == HEALTH_ALL_FAULTED for h in ward_healths):
        overall_health = HEALTH_ALL_FAULTED
    elif any(h in {HEALTH_SENSOR_FAULT, HEALTH_ALL_FAULTED} for h in ward_healths):
        overall_health = HEALTH_SENSOR_FAULT
    else:
        overall_health = HEALTH_HEALTHY

    faulted_union: list[str] = []
    for r in latest_wards:
        for ch in json.loads(r.get("faulted_channels") or "[]"):
            if ch not in faulted_union:
                faulted_union.append(ch)

    predicted_rate = consumption if (consumption is not None and consumption > 0) else 409.4
    est_hours = round(available_liters / predicted_rate, 1) if predicted_rate > 0 else 0.0

    if overall_status == STATUS_INSUFFICIENT:
        ai_rec = "All essential sensors unavailable; verify sensor connections before relying on estimates."
    elif est_hours <= 4.0:
        ai_rec = f"CRITICAL (Simulation): Estimated supply ~{est_hours} hrs. Immediate refill required."
    elif est_hours <= 12.0:
        ai_rec = f"WARNING (Simulation): Plan refill within {max(1.0, round(est_hours - 2.0, 1))} hours."
    else:
        ai_rec = f"Simulated supply adequate (~{est_hours} hrs at current demand)."

    # Anomaly card derived from confirmed anomalous latest ward state or recent reading
    confirmed_anomalies = [
        r
        for r in latest_wards
        if r.get("is_anomaly") and r.get("operational_status") != STATUS_NORMAL
    ]
    transient_anomalies = [
        r
        for r in latest_wards
        if r.get("is_anomaly") and r.get("operational_status") == STATUS_NORMAL
    ]
    latest_row = recent[0]
    if overall_status == STATUS_INSUFFICIENT:
        anomaly_card = {
            "label": "Insufficient Sensor Data",
            "message": "AI inference bypassed because all essential sensor channels are unavailable.",
            "confidence": 0.0,
            "status": "Sensor Fault",
            "is_anomaly": False,
            "score": None,
        }
    elif confirmed_anomalies:
        top_anom = confirmed_anomalies[0]
        score = top_anom.get("anomaly_score")
        conf = round(min(99.0, max(60.0, 75.0 + (-float(score or -0.05) * 120.0))), 1)
        anomaly_card = {
            "label": f"Anomaly Detected ({top_anom['ward_name']})",
            "message": (
                f"Confirmed abnormality in {top_anom['ward_name']} telemetry "
                f"(status: {top_anom['operational_status']}, score: {score})."
            ),
            "confidence": conf,
            "status": "Investigating",
            "is_anomaly": True,
            "score": score,
        }
    elif transient_anomalies:
        top_t = transient_anomalies[0]
        score = top_t.get("anomaly_score")
        anomaly_card = {
            "label": "Normal (Transient Variation)",
            "message": (
                f"Single transient variation observed in {top_t['ward_name']} "
                f"(score: {score}); awaiting persistence confirmation."
            ),
            "confidence": 85.0,
            "status": "Monitoring",
            "is_anomaly": False,
            "score": score,
        }
    else:
        score = latest_row.get("anomaly_score")
        anomaly_card = {
            "label": "No Active Anomalies",
            "message": (
                f"Latest telemetry across {len(latest_wards)} active ward(s) "
                "matches ward simulated baseline."
            ),
            "confidence": 92.0 if overall_health == HEALTH_HEALTHY else 60.0,
            "status": "Monitoring",
            "is_anomaly": False,
            "score": score,
        }

    ward_rows = []
    for w in config.DEFAULT_WARDS:
        wname = str(w["name"])
        row = by_ward.get(wname)
        if row is None:
            ward_rows.append(
                {
                    "ward": wname,
                    "consumption": "Awaiting data",
                    "status": "Awaiting Data",
                    "sensor_health": "Not Reporting",
                    "risk": "⚪ Pending",
                    "oxygen_percent": None,
                    "pressure_bar": None,
                    "temperature_c": None,
                    "is_simulated": True,
                }
            )
        else:
            cons = row["consumption_lph"]
            ward_rows.append(
                {
                    "ward": wname,
                    "consumption": f"{round(float(cons), 1)} L/hr" if cons is not None else "Unavailable",
                    "status": row["operational_status"],
                    "sensor_health": row["sensor_health"],
                    "risk": _risk_badge(row["operational_status"], row["sensor_health"]),
                    "oxygen_percent": row["oxygen_percent"],
                    "pressure_bar": row["pressure_bar"],
                    "temperature_c": row["temperature_c"],
                    "is_simulated": bool(row["is_simulated"]),
                }
            )

    chart_rows = get_chart_readings(db_path, hours=24, limit=96)
    times = [str(r["timestamp"])[11:16] for r in chart_rows]
    pressure_s = [r["pressure_bar"] for r in chart_rows]
    flow_s = [r["flow_lpm"] for r in chart_rows]
    consumption_s = [r["consumption_lph"] for r in chart_rows]
    o2_s = [r["oxygen_percent"] for r in chart_rows]
    temp_s = [r["temperature_c"] for r in chart_rows]

    xgb_active = bool(metadata and metadata.get("xgboost_available"))
    ml_mode = (
        "bypassed_sensor_fault"
        if overall_status == STATUS_INSUFFICIENT
        else ("hybrid_if_xgb" if xgb_active else "isolation_forest_rule_fallback")
    )

    return {
        "oxygen_pressure": oxygen_pressure,
        "oxygen_percent": oxygen_percent,
        "temperature_c": temperature_c,
        "flow_rate": flow_rate,
        "consumption": consumption,
        "estimated_supply_hours": est_hours,
        "active_alerts": len(active_alerts_rows),
        "remaining_percent": remaining_percent,
        "available_liters": available_liters,
        "predicted_consumption_rate": round(predicted_rate, 1),
        "estimated_remaining_time": est_hours,
        "operational_status": overall_status,
        "sensor_health": overall_health,
        "faulted_channels": faulted_union,
        "is_simulated": any(bool(r["is_simulated"]) for r in latest_wards),
        "ml_mode": ml_mode,
        "ai_recommendation": ai_rec,
        "anomaly": anomaly_card,
        "forecast": {
            "next_4h": round(predicted_rate * 4, 1),
            "next_12h": round(predicted_rate * 12, 1),
            "next_24h": round(predicted_rate * 24, 1),
            "peak_demand": "2:00 PM (Simulated)",
            "simulation_only": True,
        },
        "ward_status": ward_rows,
        "alerts": alerts_grouped,
        "alert_items": all_alerts_rows,
        "workflow": "Sensors (HAL/Sim) → ESP32 → Flask Validation → SQLite → Isolation Forest + Rules → Dashboard → Alerts",
        "ai_layer": [
            "Deterministic Prototype Rules (Priority Safety Floor)",
            "Isolation Forest → Anomaly Detection (Simulation Only)",
            "XGBoost (Optional) / Rule Fallback → Normal / Warning / Critical",
        ],
        "model_metadata": metadata,
        "prototype_notice": config.PROTOTYPE_THRESHOLD_NOTICE,
        "synthetic_metrics_notice": config.SYNTHETIC_METRICS_NOTICE,
        "series": [times, pressure_s, flow_s, consumption_s, o2_s, temp_s],
    }


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create and configure the integrated OxyGuard AI Flask application."""
    flask_app = Flask(__name__)
    flask_app.config["DB_PATH"] = config.DB_PATH
    flask_app.config["VALID_API_KEYS"] = config.VALID_API_KEYS
    flask_app.config["SIMULATION_MODE"] = config.SIMULATION_MODE
    flask_app.config["ML_ARTIFACTS_DIR"] = str(
        Path(__file__).resolve().parent / "ml" / "artifacts"
    )

    if test_config:
        flask_app.config.update(test_config)

    init_db(flask_app.config["DB_PATH"])
    flask_app.register_blueprint(telemetry_bp)

    @flask_app.route("/")
    def index():
        return render_template("index.html")

    @flask_app.route("/api/dashboard")
    def dashboard_api():
        payload = _build_dashboard_payload(
            str(current_app.config["DB_PATH"]),
            current_app.config.get("ML_ARTIFACTS_DIR"),
        )
        return jsonify(payload)

    @flask_app.route("/api/chart/<int:hours>")
    def chart_api(hours: int):
        db_path = str(current_app.config["DB_PATH"])
        rows = get_chart_readings(db_path, hours=hours, limit=200)
        if not rows:
            times, pressure, flow, consumption, o2_s, temp_s = generate_series(
                datetime.datetime.now(), hours
            )
            return jsonify(
                {
                    "times": times,
                    "oxygen_pressure": pressure,
                    "flow_rate": flow,
                    "consumption": consumption,
                    "oxygen_percent": o2_s,
                    "temperature_c": temp_s,
                    "data_source": "baseline_simulation",
                }
            )

        return jsonify(
            {
                "times": [str(r["timestamp"])[11:16] for r in rows],
                "oxygen_pressure": [r["pressure_bar"] for r in rows],
                "flow_rate": [r["flow_lpm"] for r in rows],
                "consumption": [r["consumption_lph"] for r in rows],
                "oxygen_percent": [r["oxygen_percent"] for r in rows],
                "temperature_c": [r["temperature_c"] for r in rows],
                "data_source": "sqlite",
            }
        )

    @flask_app.route("/api/summary")
    def summary_api():
        payload = _build_dashboard_payload(
            str(current_app.config["DB_PATH"]),
            current_app.config.get("ML_ARTIFACTS_DIR"),
        )
        pressure = payload["oxygen_pressure"]
        flow = payload["flow_rate"]
        cons = payload["consumption"]
        return jsonify(
            {
                "dashboard_deck": [
                    {
                        "label": "Oxygen Pressure",
                        "value": f"{pressure} bar" if pressure is not None else "Unavailable",
                        "color": "green" if payload["operational_status"] == STATUS_NORMAL else "red",
                    },
                    {
                        "label": "Flow Rate",
                        "value": f"{flow} L/min" if flow is not None else "Unavailable",
                        "color": "blue",
                    },
                    {
                        "label": "Current Consumption",
                        "value": f"{cons} L/hr" if cons is not None else "Unavailable",
                        "color": "yellow",
                    },
                    {
                        "label": "Estimated Supply",
                        "value": f"{payload['estimated_supply_hours']} hrs",
                        "color": "green",
                    },
                    {
                        "label": "Active Alerts",
                        "value": str(payload["active_alerts"]),
                        "color": "red" if payload["active_alerts"] > 0 else "green",
                    },
                ],
                "operational_status": payload["operational_status"],
                "sensor_health": payload["sensor_health"],
            }
        )

    return flask_app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
