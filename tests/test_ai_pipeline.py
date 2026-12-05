"""Tests for synthetic dataset generation, Isolation Forest training, and fallback inference."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ml.dataset import FEATURE_COLUMNS, generate_synthetic_dataset
from ml.inference import predict_telemetry
from ml.train_models import train_and_save_models
from services.evaluator import STATUS_CRITICAL, STATUS_INSUFFICIENT, STATUS_NORMAL, evaluate_telemetry
from services.validation import validate_telemetry_payload


def _validated(
    *,
    ward: str = "ICU",
    o2: float | None = 95.6,
    pressure: float | None = 7.9,
    flow: float | None = 185.0,
    temp: float | None = 23.4,
    fault_mask: int = 0,
    faulted_channels: list[str] | None = None,
):
    return validate_telemetry_payload(
        {
            "device_id": "ESP32-ICU-01",
            "ward": ward,
            "is_simulated": True,
            "fault_mask": fault_mask,
            "faulted_channels": faulted_channels or [],
            "oxygen_percent": o2,
            "pressure_bar": pressure,
            "flow_lpm": flow,
            "temperature_c": temp,
            "humidity_percent": 48.0 if temp is not None else None,
        }
    )


class TestAIPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._art_tmp = tempfile.TemporaryDirectory()
        cls.artifacts_dir = Path(cls._art_tmp.name)
        cls.metadata = train_and_save_models(
            artifacts_dir=cls.artifacts_dir,
            samples_per_ward=150,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._art_tmp.cleanup()

    def test_synthetic_dataset_is_reproducible_and_clean(self) -> None:
        df1 = generate_synthetic_dataset(samples_per_ward=60, seed=42)
        df2 = generate_synthetic_dataset(samples_per_ward=60, seed=42)
        self.assertTrue(df1.equals(df2))
        self.assertEqual(len(df1), 240)
        for col in FEATURE_COLUMNS:
            self.assertIn(col, df1.columns)
            self.assertFalse(df1[col].isna().any(), msg=f"NaN found in {col}")
        self.assertTrue(set(df1["label"].unique()).issubset({0, 1, 2}))

    def test_training_saves_artifacts_and_simulation_metrics(self) -> None:
        self.assertTrue((self.artifacts_dir / "scaler.joblib").exists())
        self.assertTrue((self.artifacts_dir / "isolation_forest.joblib").exists())
        self.assertTrue((self.artifacts_dir / "model_metadata.json").exists())
        self.assertTrue(self.metadata["simulation_only"])
        self.assertIn("SIMULATION RESULTS ONLY", self.metadata["synthetic_metrics_notice"])

        if_metrics = self.metadata["isolation_forest_metrics"]
        self.assertIn("precision", if_metrics)
        self.assertIn("recall", if_metrics)
        self.assertIn("f1_score", if_metrics)
        self.assertEqual(len(if_metrics["confusion_matrix"]), 2)

        clf_metrics = self.metadata["classifier_metrics"]
        self.assertEqual(len(clf_metrics["confusion_matrix"]), 3)

    def test_normal_and_potential_leak_inference(self) -> None:
        normal_reading = _validated()
        eval_normal = evaluate_telemetry(normal_reading)
        pred_normal = predict_telemetry(
            normal_reading,
            [],
            rule_status=eval_normal.operational_status,
            artifacts_dir=self.artifacts_dir,
        )
        self.assertEqual(pred_normal.final_status, STATUS_NORMAL)
        self.assertFalse(pred_normal.potential_leak)
        self.assertIsNotNone(pred_normal.anomaly_score)

        # Potential leakage: sharp pressure drop (-2.0 bar) + high flow (2.0x ICU baseline)
        prior_history = [{"pressure_bar": 7.8, "flow_lpm": 185.0}]
        leak_reading = _validated(pressure=5.8, flow=370.0)
        eval_leak = evaluate_telemetry(leak_reading)
        pred_leak = predict_telemetry(
            leak_reading,
            prior_history,
            rule_status=eval_leak.operational_status,
            artifacts_dir=self.artifacts_dir,
        )
        self.assertTrue(pred_leak.potential_leak)
        self.assertEqual(pred_leak.final_status, STATUS_CRITICAL)
        self.assertTrue(any(a["category"] == "anomaly" for a in pred_leak.extra_alerts))

    def test_deterministic_safety_rules_always_take_priority(self) -> None:
        # Severe O2 drop must always yield Critical regardless of ML mode
        o2_crit = _validated(o2=86.0)
        eval_crit = evaluate_telemetry(o2_crit)
        pred_crit = predict_telemetry(
            o2_crit,
            [],
            rule_status=eval_crit.operational_status,
            artifacts_dir=self.artifacts_dir,
        )
        self.assertEqual(pred_crit.final_status, STATUS_CRITICAL)

    def test_sensor_fault_and_all_faulted_bypass_ml_safely(self) -> None:
        partial_fault = _validated(
            o2=None, fault_mask=1, faulted_channels=["oxygen_percent"]
        )
        eval_partial = evaluate_telemetry(partial_fault)
        pred_partial = predict_telemetry(
            partial_fault,
            [],
            rule_status=eval_partial.operational_status,
            artifacts_dir=self.artifacts_dir,
        )
        self.assertEqual(pred_partial.ml_mode, "bypassed_sensor_fault")
        self.assertIsNone(pred_partial.anomaly_score)

        all_faulted = _validated(
            o2=None,
            pressure=None,
            flow=None,
            temp=None,
            fault_mask=15,
            faulted_channels=[
                "oxygen_percent",
                "pressure_bar",
                "flow_lpm",
                "temperature_c",
            ],
        )
        eval_all = evaluate_telemetry(all_faulted)
        pred_all = predict_telemetry(
            all_faulted,
            [],
            rule_status=eval_all.operational_status,
            artifacts_dir=self.artifacts_dir,
        )
        self.assertEqual(pred_all.final_status, STATUS_INSUFFICIENT)
        self.assertNotEqual(pred_all.final_status, STATUS_NORMAL)

    def test_rule_fallback_when_artifacts_missing(self) -> None:
        with tempfile.TemporaryDirectory() as empty_dir:
            reading = _validated(o2=88.0)
            eval_res = evaluate_telemetry(reading)
            pred = predict_telemetry(
                reading,
                [],
                rule_status=eval_res.operational_status,
                artifacts_dir=empty_dir,
            )
            self.assertEqual(pred.ml_mode, "rule_fallback")
            self.assertEqual(pred.final_status, STATUS_CRITICAL)
            self.assertIsNone(pred.anomaly_score)


if __name__ == "__main__":
    unittest.main()
