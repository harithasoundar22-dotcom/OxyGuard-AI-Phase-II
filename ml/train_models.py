"""Train and tune per-ward Isolation Forest models (and optional XGBoost).

Strict data-leakage prevention:
- Training split (seed=42): used ONLY to fit scalers and models.
- Validation split (seed=123): used ONLY to tune contamination and score cutoffs.
- Held-out test split (seed=99): used ONLY for final unbiased reporting.

All metrics produced by this module are SIMULATION RESULTS ONLY and must never
be represented as real-world clinical accuracy.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)
from sklearn.preprocessing import StandardScaler

import config
from db.database import utc_now_iso
from ml.dataset import (
    CLASS_LABELS,
    FEATURE_COLUMNS,
    classify_by_prototype_rules,
    generate_synthetic_dataset,
    ward_baseline_map,
)

DEFAULT_ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"

# Per-ward Isolation Forest feature subset (each ward has its own scaler).
WARD_ANOMALY_FEATURES: tuple[str, ...] = (
    "oxygen_percent",
    "pressure_bar",
    "flow_lpm",
    "temperature_c",
    "pressure_delta",
    "flow_delta",
)

# Generic fallback features (uses flow_baseline_ratio for unknown wards).
ANOMALY_FEATURE_COLUMNS: tuple[str, ...] = (
    "oxygen_percent",
    "pressure_bar",
    "temperature_c",
    "flow_baseline_ratio",
    "pressure_delta",
    "flow_delta",
)

CANDIDATE_CONTAMINATIONS: tuple[float, ...] = (0.005, 0.01, 0.02, 0.03, 0.05)
CANDIDATE_SCORE_OFFSETS: tuple[float, ...] = (0.0, -0.02, -0.04, -0.06, -0.08)


def _evaluate_binary_anomaly(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="binary", zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = (int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1]))
    fpr = (fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    return {
        "labels": ["Normal", "Abnormal"],
        "fpr": round(float(fpr), 4),
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "f1_score": round(float(f1), 4),
        "normal_support": tn + fp,
        "abnormal_support": fn + tp,
        "confusion_matrix": cm.tolist(),
    }


def _evaluate_multiclass(y_true: np.ndarray, y_pred: np.ndarray, mode: str) -> dict[str, Any]:
    precision_macro, recall_macro, f1_macro, _ = precision_recall_fscore_support(
        y_true, y_pred, average="macro", zero_division=0
    )
    report = classification_report(
        y_true,
        y_pred,
        labels=[0, 1, 2],
        target_names=[CLASS_LABELS[0], CLASS_LABELS[1], CLASS_LABELS[2]],
        output_dict=True,
        zero_division=0,
    )
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1, 2]).tolist()
    return {
        "mode": mode,
        "labels": [CLASS_LABELS[0], CLASS_LABELS[1], CLASS_LABELS[2]],
        "precision_macro": round(float(precision_macro), 4),
        "recall_macro": round(float(recall_macro), 4),
        "f1_macro": round(float(f1_macro), 4),
        "per_class": {
            CLASS_LABELS[i]: {
                "precision": round(float(report[CLASS_LABELS[i]]["precision"]), 4),
                "recall": round(float(report[CLASS_LABELS[i]]["recall"]), 4),
                "f1_score": round(float(report[CLASS_LABELS[i]]["f1-score"]), 4),
                "support": int(report[CLASS_LABELS[i]]["support"]),
            }
            for i in (0, 1, 2)
        },
        "confusion_matrix": cm,
    }


def _tune_ward_isolation_forest(
    x_train_normal: np.ndarray,
    x_val: np.ndarray,
    y_val_binary: np.ndarray,
    *,
    target_fpr: float = 0.02,
) -> dict[str, Any]:
    """Fit scaler on training Normal rows; tune contamination & cutoff on validation only."""
    scaler = StandardScaler()
    x_train_scaled = scaler.fit_transform(x_train_normal)
    x_val_scaled = scaler.transform(x_val)

    candidates: list[dict[str, Any]] = []
    for contamination in CANDIDATE_CONTAMINATIONS:
        iso = IsolationForest(
            n_estimators=200,
            max_features=0.75,
            contamination=contamination,
            random_state=42,
        )
        iso.fit(x_train_scaled)
        val_scores = iso.decision_function(x_val_scaled)

        for cutoff in CANDIDATE_SCORE_OFFSETS:
            val_pred = (val_scores < cutoff).astype(int)
            val_metrics = _evaluate_binary_anomaly(y_val_binary, val_pred)
            candidates.append(
                {
                    "contamination": contamination,
                    "score_threshold": cutoff,
                    "iso": iso,
                    "val_metrics": val_metrics,
                }
            )

    # Prefer candidates meeting FPR <= target_fpr with adequate abnormal recall
    within_target = [
        c
        for c in candidates
        if c["val_metrics"]["fpr"] <= target_fpr and c["val_metrics"]["recall"] >= 0.45
    ]
    if within_target:
        best = max(
            within_target,
            key=lambda c: (
                c["val_metrics"]["f1_score"],
                c["val_metrics"]["recall"],
                -c["val_metrics"]["fpr"],
            ),
        )
        target_met = True
    else:
        # Fallback if FPR <= 0.02 causes unacceptable recall drop: maximize F1 while penalizing FPR
        best = max(
            candidates,
            key=lambda c: (
                c["val_metrics"]["f1_score"] - 0.5 * c["val_metrics"]["fpr"],
                c["val_metrics"]["recall"],
            ),
        )
        target_met = bool(best["val_metrics"]["fpr"] <= target_fpr)

    return {
        "scaler": scaler,
        "isolation_forest": best["iso"],
        "contamination": best["contamination"],
        "score_threshold": best["score_threshold"],
        "validation_metrics": best["val_metrics"],
        "target_fpr": target_fpr,
        "target_fpr_met_on_validation": target_met,
        "tradeoff_note": (
            "Validation FPR <= 0.02 target achieved."
            if target_met
            else "Validation FPR <= 0.02 reduced abnormal recall excessively; selected best F1/FPR balance."
        ),
    }


def train_and_save_models(
    artifacts_dir: Path | str | None = None,
    samples_per_ward: int = 800,
) -> dict[str, Any]:
    """Train per-ward Isolation Forest models (plus optional XGBoost) with strict
    train / validation / test isolation, and save artifacts + ward-wise report.
    """
    out_dir = Path(artifacts_dir) if artifacts_dir else DEFAULT_ARTIFACTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    train_df = generate_synthetic_dataset(samples_per_ward=samples_per_ward, seed=42)
    val_df = generate_synthetic_dataset(
        samples_per_ward=max(200, int(samples_per_ward * 0.625)), seed=123
    )
    test_df = generate_synthetic_dataset(
        samples_per_ward=max(200, int(samples_per_ward * 0.625)), seed=99
    )

    ward_feat_list = list(WARD_ANOMALY_FEATURES)
    ward_models_bundle: dict[str, dict[str, Any]] = {}
    per_ward_tuning: dict[str, dict[str, Any]] = {}
    per_ward_test_metrics: dict[str, dict[str, Any]] = {}

    all_test_y_true: list[np.ndarray] = []
    all_test_y_pred: list[np.ndarray] = []

    for ward_name in ward_baseline_map():
        tr_w = train_df[(train_df["ward"] == ward_name) & (train_df["label"] == 0)]
        va_w = val_df[val_df["ward"] == ward_name]
        te_w = test_df[test_df["ward"] == ward_name]

        x_tr_norm = tr_w[ward_feat_list].to_numpy(dtype=float)
        x_va = va_w[ward_feat_list].to_numpy(dtype=float)
        y_va_bin = (va_w["label"].to_numpy(dtype=int) > 0).astype(int)

        tuned = _tune_ward_isolation_forest(x_tr_norm, x_va, y_va_bin, target_fpr=0.02)

        # Evaluate once on held-out test split for this ward
        x_te_scaled = tuned["scaler"].transform(te_w[ward_feat_list].to_numpy(dtype=float))
        y_te_bin = (te_w["label"].to_numpy(dtype=int) > 0).astype(int)
        te_scores = tuned["isolation_forest"].decision_function(x_te_scaled)
        te_pred = (te_scores < tuned["score_threshold"]).astype(int)

        ward_test_report = _evaluate_binary_anomaly(y_te_bin, te_pred)
        per_ward_test_metrics[ward_name] = ward_test_report
        per_ward_tuning[ward_name] = {
            "contamination": tuned["contamination"],
            "score_threshold": tuned["score_threshold"],
            "target_fpr_met_on_validation": tuned["target_fpr_met_on_validation"],
            "tradeoff_note": tuned["tradeoff_note"],
            "validation_metrics": tuned["validation_metrics"],
        }
        ward_models_bundle[ward_name] = {
            "scaler": tuned["scaler"],
            "isolation_forest": tuned["isolation_forest"],
            "score_threshold": tuned["score_threshold"],
            "contamination": tuned["contamination"],
            "features": ward_feat_list,
        }

        all_test_y_true.append(y_te_bin)
        all_test_y_pred.append(te_pred)

    joblib.dump(ward_models_bundle, out_dir / "ward_models.joblib")

    # Generic fallback scaler/model for unknown ward names & backward compatibility
    generic_feats = list(ANOMALY_FEATURE_COLUMNS)
    tr_norm_all = train_df[train_df["label"] == 0]
    generic_scaler = StandardScaler()
    x_tr_gen = generic_scaler.fit_transform(tr_norm_all[generic_feats].to_numpy(dtype=float))
    generic_iso = IsolationForest(n_estimators=150, contamination=0.01, random_state=42)
    generic_iso.fit(x_tr_gen)
    joblib.dump(generic_scaler, out_dir / "scaler.joblib")
    joblib.dump(generic_iso, out_dir / "isolation_forest.joblib")

    overall_if_metrics = _evaluate_binary_anomaly(
        np.concatenate(all_test_y_true), np.concatenate(all_test_y_pred)
    )

    # Optional XGBoost classifier
    feature_list = list(FEATURE_COLUMNS)
    x_train_all = train_df[feature_list].to_numpy(dtype=float)
    y_train_all = train_df["label"].to_numpy(dtype=int)
    x_test_all = test_df[feature_list].to_numpy(dtype=float)
    y_test_all = test_df["label"].to_numpy(dtype=int)

    xgb_path = out_dir / "xgboost_classifier.joblib"
    xgboost_available = False
    try:
        from xgboost import XGBClassifier  # type: ignore

        xgb = XGBClassifier(
            n_estimators=120,
            max_depth=4,
            learning_rate=0.1,
            objective="multi:softprob",
            num_class=3,
            eval_metric="mlogloss",
            random_state=42,
        )
        xgb.fit(x_train_all, y_train_all)
        xgb_pred = xgb.predict(x_test_all)
        classifier_metrics = _evaluate_multiclass(y_test_all, xgb_pred, mode="xgboost")
        joblib.dump(xgb, xgb_path)
        xgboost_available = True
    except ImportError:
        if xgb_path.exists():
            xgb_path.unlink()
        rule_pred = np.array(
            [
                classify_by_prototype_rules(
                    oxygen_percent=float(row.oxygen_percent),
                    pressure_bar=float(row.pressure_bar),
                    flow_lpm=float(row.flow_lpm),
                    temperature_c=float(row.temperature_c),
                )
                for row in test_df.itertuples(index=False)
            ],
            dtype=int,
        )
        classifier_metrics = _evaluate_multiclass(
            y_test_all, rule_pred, mode="rule_fallback"
        )

    metadata: dict[str, Any] = {
        "trained_at": utc_now_iso(),
        "simulation_only": True,
        "synthetic_metrics_notice": config.SYNTHETIC_METRICS_NOTICE,
        "prototype_threshold_notice": config.PROTOTYPE_THRESHOLD_NOTICE,
        "data_split_seeds": {"train": 42, "validation": 123, "test": 99},
        "feature_columns": feature_list,
        "ward_anomaly_features": ward_feat_list,
        "anomaly_feature_columns": generic_feats,
        "class_labels": {str(k): v for k, v in CLASS_LABELS.items()},
        "ward_baselines": ward_baseline_map(),
        "train_samples": int(len(train_df)),
        "validation_samples": int(len(val_df)),
        "test_samples": int(len(test_df)),
        "xgboost_available": xgboost_available,
        "per_ward_tuning": per_ward_tuning,
        "per_ward_test_metrics": per_ward_test_metrics,
        "isolation_forest_metrics": overall_if_metrics,
        "classifier_metrics": classifier_metrics,
    }

    (out_dir / "model_metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    return metadata


def main() -> None:
    metadata = train_and_save_models()
    print("=== OxyGuard AI Per-Ward Model Training Complete (SIMULATION ONLY) ===")
    print(f"Notice: {metadata['synthetic_metrics_notice']}")
    print(f"XGBoost available: {metadata['xgboost_available']}")
    print("Per-Ward Held-Out Test Metrics (Synthetic Simulation Only):")
    print(json.dumps(metadata["per_ward_test_metrics"], indent=2))
    print("Aggregated Isolation Forest Test Metrics:")
    print(json.dumps(metadata["isolation_forest_metrics"], indent=2))


if __name__ == "__main__":
    main()
