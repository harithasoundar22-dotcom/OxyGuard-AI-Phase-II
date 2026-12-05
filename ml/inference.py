"""Runtime AI inference with per-ward baselines, persistence, and rule priority."""

from __future__ import annotations

import datetime
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np

import config
from ml.dataset import CLASS_LABELS, FEATURE_COLUMNS, ward_baseline_map
from ml.train_models import ANOMALY_FEATURE_COLUMNS, WARD_ANOMALY_FEATURES
from services.evaluator import (
    HEALTH_HEALTHY,
    STATUS_CRITICAL,
    STATUS_INSUFFICIENT,
    STATUS_NORMAL,
    STATUS_WARNING,
)
from services.validation import ValidatedTelemetry

DEFAULT_ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"

_SEVERITY_ORDER = {
    STATUS_NORMAL: 0,
    STATUS_WARNING: 1,
    STATUS_CRITICAL: 2,
}


@dataclass(frozen=True)
class AIPrediction:
    """Combined AI anomaly and status classification output."""

    ml_mode: str
    ai_status: str
    final_status: str
    confidence: float
    is_anomaly: bool
    confirmed_anomaly: bool
    consecutive_anomalies: int
    anomaly_score: float | None
    anomaly_confidence: float
    potential_leak: bool
    summary_label: str
    summary_message: str
    extra_alerts: list[dict[str, str]]
    synthetic_metrics_notice: str


def _max_status(a: str, b: str) -> str:
    return a if _SEVERITY_ORDER.get(a, 0) >= _SEVERITY_ORDER.get(b, 0) else b


def _load_artifacts(artifacts_dir: Path) -> dict[str, Any]:
    """Load saved per-ward and fallback ML artifacts safely."""
    bundle: dict[str, Any] = {
        "ward_models": None,
        "scaler": None,
        "isolation_forest": None,
        "xgboost": None,
        "metadata": None,
    }
    ward_models_path = artifacts_dir / "ward_models.joblib"
    scaler_path = artifacts_dir / "scaler.joblib"
    iso_path = artifacts_dir / "isolation_forest.joblib"
    xgb_path = artifacts_dir / "xgboost_classifier.joblib"
    meta_path = artifacts_dir / "model_metadata.json"

    if ward_models_path.exists():
        bundle["ward_models"] = joblib.load(ward_models_path)

    if scaler_path.exists() and iso_path.exists():
        bundle["scaler"] = joblib.load(scaler_path)
        bundle["isolation_forest"] = joblib.load(iso_path)

    if xgb_path.exists():
        try:
            import xgboost  # noqa: F401

            bundle["xgboost"] = joblib.load(xgb_path)
        except Exception:
            bundle["xgboost"] = None

    if meta_path.exists():
        try:
            bundle["metadata"] = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            bundle["metadata"] = None

    return bundle


def _sort_chronological_desc(
    readings: list[dict[str, Any]], ward_name: str
) -> list[dict[str, Any]]:
    """Filter strictly to `ward_name` and order newest-first by timestamp/id."""
    ward_rows = [
        r for r in readings if r.get("ward_name", ward_name) == ward_name
    ]
    if any("id" in r or "timestamp" in r for r in ward_rows):
        return sorted(
            ward_rows,
            key=lambda r: (str(r.get("timestamp", "")), int(r.get("id", 0))),
            reverse=True,
        )
    return ward_rows


def _is_valid_complete_history_row(row: dict[str, Any]) -> bool:
    """Return True only if prior reading has all essential sensors healthy."""
    if row.get("operational_status") == STATUS_INSUFFICIENT:
        return False
    health = row.get("sensor_health")
    if health is not None and health != HEALTH_HEALTHY:
        return False
    return all(row.get(ch) is not None for ch in config.ESSENTIAL_SENSORS)


def _count_prior_consecutive_anomalies(
    ordered_ward_readings: list[dict[str, Any]],
) -> int:
    """Count consecutive prior valid healthy readings flagged as anomalous."""
    streak = 0
    for row in ordered_ward_readings:
        if not _is_valid_complete_history_row(row):
            break
        if bool(row.get("is_anomaly")):
            streak += 1
        else:
            break
    return streak


def build_feature_vector(
    reading: ValidatedTelemetry,
    ordered_ward_readings: list[dict[str, Any]],
    now_hour: float | None = None,
) -> tuple[np.ndarray, dict[str, float]]:
    """Construct features from the current reading and chronological prior ward history."""
    baselines = ward_baseline_map()
    base_flow = baselines.get(reading.ward_name, 120.0)

    o2 = float(reading.oxygen_percent)
    pressure = float(reading.pressure_bar)
    flow = float(reading.flow_lpm)
    temp = float(reading.temperature_c)

    valid_pressures = [
        float(r["pressure_bar"])
        for r in ordered_ward_readings
        if r.get("pressure_bar") is not None
    ]
    valid_flows = [
        float(r["flow_lpm"])
        for r in ordered_ward_readings
        if r.get("flow_lpm") is not None
    ]

    pressure_delta = pressure - valid_pressures[0] if valid_pressures else 0.0
    flow_delta = flow - valid_flows[0] if valid_flows else 0.0

    rolling_window = [flow] + valid_flows[:3]
    rolling_flow_mean = sum(rolling_window) / len(rolling_window)
    flow_baseline_ratio = flow / base_flow

    if now_hour is None:
        dt = datetime.datetime.now()
        now_hour = dt.hour + dt.minute / 60.0

    features = {
        "oxygen_percent": o2,
        "pressure_bar": pressure,
        "flow_lpm": flow,
        "temperature_c": temp,
        "flow_baseline_ratio": flow_baseline_ratio,
        "pressure_delta": pressure_delta,
        "flow_delta": flow_delta,
        "rolling_flow_mean": rolling_flow_mean,
        "hour_of_day": float(now_hour),
    }
    vector = np.array([[features[col] for col in FEATURE_COLUMNS]], dtype=float)
    return vector, features


def predict_telemetry(
    reading: ValidatedTelemetry,
    recent_ward_readings: list[dict[str, Any]],
    *,
    rule_status: str,
    artifacts_dir: Path | str | None = None,
) -> AIPrediction:
    """Run per-ward Isolation Forest + persistence confirmation + rule priority.

    - Deterministic safety rules and potential-leak checks remain immediate on sample #1.
    - AI-only anomalies (when rules are Normal) require persistent confirmation across
      consecutive healthy readings for that ward before escalating to Warning.
    - Missing readings and sensor faults never count toward anomaly persistence and
      Insufficient Sensor Data never becomes Normal.
    """
    unavailable = set(reading.faulted_channels) | set(reading.unconfigured_channels)
    has_all_essential = all(
        getattr(reading, ch) is not None and ch not in unavailable
        for ch in config.ESSENTIAL_SENSORS
    )

    if rule_status == STATUS_INSUFFICIENT or not has_all_essential:
        return AIPrediction(
            ml_mode="bypassed_sensor_fault",
            ai_status=rule_status,
            final_status=rule_status,
            confidence=100.0 if rule_status == STATUS_INSUFFICIENT else 0.0,
            is_anomaly=False,
            confirmed_anomaly=False,
            consecutive_anomalies=0,
            anomaly_score=None,
            anomaly_confidence=0.0,
            potential_leak=False,
            summary_label="AI Inference Bypassed (Sensor Fault / Unavailable)",
            summary_message=(
                "All essential sensors are faulted or unconfigured."
                if rule_status == STATUS_INSUFFICIENT
                else "Incomplete essential channels; deterministic rules evaluated valid channels."
            ),
            extra_alerts=[],
            synthetic_metrics_notice=config.SYNTHETIC_METRICS_NOTICE,
        )

    ordered_history = _sort_chronological_desc(recent_ward_readings, reading.ward_name)
    art_dir = Path(artifacts_dir) if artifacts_dir else DEFAULT_ARTIFACTS_DIR
    bundle = _load_artifacts(art_dir)
    vector, feats = build_feature_vector(reading, ordered_history)

    # Immediate deterministic leak check (never delayed by AI persistence)
    th_p_crit = config.SAFETY_THRESHOLDS["pressure_bar"]["min_critical"]
    potential_leak = (
        (feats["pressure_delta"] <= -1.0 and feats["flow_baseline_ratio"] >= 1.35)
        or (feats["pressure_bar"] < th_p_crit and feats["flow_baseline_ratio"] >= 1.35)
    )

    extra_alerts: list[dict[str, str]] = []
    if potential_leak and rule_status != STATUS_CRITICAL:
        extra_alerts.append(
            {
                "severity": STATUS_CRITICAL,
                "category": "anomaly",
                "message": (
                    f"{reading.ward_name}: Potential oxygen line leakage detected "
                    f"(pressure delta {feats['pressure_delta']:+.2f} bar, "
                    f"flow {feats['flow_baseline_ratio']:.2f}x baseline)."
                ),
            }
        )

    raw_is_anomaly = False
    anomaly_score: float | None = None
    anomaly_confidence = 0.0
    has_iso_model = False

    ward_models = bundle.get("ward_models") or {}
    ward_entry = ward_models.get(reading.ward_name)

    if ward_entry is not None:
        has_iso_model = True
        w_scaler = ward_entry["scaler"]
        w_iso = ward_entry["isolation_forest"]
        score_threshold = float(ward_entry.get("score_threshold", 0.0))
        w_feats = ward_entry.get("features", list(WARD_ANOMALY_FEATURES))
        anom_vector = np.array([[feats[col] for col in w_feats]], dtype=float)
        scaled = w_scaler.transform(anom_vector)
        raw_score = float(w_iso.decision_function(scaled)[0])
        anomaly_score = round(raw_score, 4)
        raw_is_anomaly = bool(raw_score < score_threshold)
    elif bundle["scaler"] is not None and bundle["isolation_forest"] is not None:
        has_iso_model = True
        anom_vector = np.array(
            [[feats[col] for col in ANOMALY_FEATURE_COLUMNS]], dtype=float
        )
        scaled = bundle["scaler"].transform(anom_vector)
        raw_score = float(bundle["isolation_forest"].decision_function(scaled)[0])
        anomaly_score = round(raw_score, 4)
        raw_is_anomaly = bool(raw_score < -0.02)

    if has_iso_model and anomaly_score is not None:
        if raw_is_anomaly:
            anomaly_confidence = round(
                min(99.0, max(60.0, 75.0 + (-anomaly_score * 120.0))), 1
            )
        else:
            anomaly_confidence = round(
                max(5.0, min(49.0, 35.0 - (anomaly_score * 80.0))), 1
            )

    # Persistent confirmation for AI-only anomalies per ward
    prior_streak = _count_prior_consecutive_anomalies(ordered_history)
    consecutive_anomalies = (prior_streak + 1) if raw_is_anomaly else 0
    persistence_required = max(1, int(config.AI_ANOMALY_PERSISTENCE_COUNT))
    confirmed_anomaly = bool(
        raw_is_anomaly and consecutive_anomalies >= persistence_required
    )

    xgb = bundle["xgboost"]
    if xgb is not None and has_iso_model:
        ml_mode = "hybrid_if_xgb"
        probs = xgb.predict_proba(vector)[0]
        pred_idx = int(np.argmax(probs))
        ai_status = CLASS_LABELS[pred_idx]
        confidence = round(float(probs[pred_idx]) * 100.0, 1)
    elif has_iso_model:
        ml_mode = "isolation_forest_rule_fallback"
        ai_status = (
            STATUS_CRITICAL
            if potential_leak
            else (
                STATUS_WARNING
                if (confirmed_anomaly and rule_status == STATUS_NORMAL)
                else rule_status
            )
        )
        confidence = anomaly_confidence if confirmed_anomaly else 92.0
    else:
        ml_mode = "rule_fallback"
        ai_status = STATUS_CRITICAL if potential_leak else rule_status
        confidence = 90.0

    # Deterministic safety rules and immediate leak checks always take priority
    rule_floor = STATUS_CRITICAL if potential_leak else rule_status
    final_status = _max_status(rule_floor, ai_status)

    if confirmed_anomaly and rule_floor == STATUS_NORMAL:
        extra_alerts.append(
            {
                "severity": STATUS_WARNING,
                "category": "anomaly",
                "message": (
                    f"{reading.ward_name}: Persistent AI anomaly confirmed across "
                    f"{consecutive_anomalies} consecutive readings "
                    f"(score={anomaly_score:.3f}, {anomaly_confidence:.0f}% simulated confidence)."
                ),
            }
        )

    if potential_leak:
        label = "Potential Leakage Detected"
        message = (
            f"{reading.ward_name}: Rapid pressure drop ({feats['pressure_bar']:.2f} bar) "
            f"with elevated flow ({feats['flow_lpm']:.1f} L/min)."
        )
    elif confirmed_anomaly:
        label = "Confirmed AI Anomaly"
        message = (
            f"{reading.ward_name}: Isolation Forest confirmed persistent off-baseline pattern "
            f"({consecutive_anomalies} readings; flow {feats['flow_lpm']:.1f} L/min, pressure {feats['pressure_bar']:.2f} bar)."
        )
    elif raw_is_anomaly and rule_floor == STATUS_NORMAL:
        label = "Normal (Transient AI Variation)"
        message = (
            f"{reading.ward_name}: Single transient outlier ({consecutive_anomalies}/{persistence_required} "
            "before AI confirmation); operational status remains Normal."
        )
    elif final_status != STATUS_NORMAL:
        label = f"{final_status} Threshold Condition"
        message = f"{reading.ward_name}: Prototype threshold condition active ({final_status})."
    else:
        label = "Normal Baseline Operation"
        message = f"{reading.ward_name}: Telemetry within ward simulated baseline profile."

    return AIPrediction(
        ml_mode=ml_mode,
        ai_status=ai_status,
        final_status=final_status,
        confidence=confidence,
        is_anomaly=raw_is_anomaly,
        confirmed_anomaly=confirmed_anomaly,
        consecutive_anomalies=consecutive_anomalies,
        anomaly_score=anomaly_score,
        anomaly_confidence=anomaly_confidence,
        potential_leak=potential_leak,
        summary_label=label,
        summary_message=message,
        extra_alerts=extra_alerts,
        synthetic_metrics_notice=config.SYNTHETIC_METRICS_NOTICE,
    )
