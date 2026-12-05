"""Reproducible synthetic multi-ward oxygen telemetry generator (SIMULATION ONLY)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

import config

FEATURE_COLUMNS: tuple[str, ...] = (
    "oxygen_percent",
    "pressure_bar",
    "flow_lpm",
    "temperature_c",
    "flow_baseline_ratio",
    "pressure_delta",
    "flow_delta",
    "rolling_flow_mean",
    "hour_of_day",
)

CLASS_LABELS: dict[int, str] = {
    0: "Normal",
    1: "Warning",
    2: "Critical",
}


def ward_baseline_map() -> dict[str, float]:
    """Return configured prototype baseline flow per ward."""
    return {
        str(w["name"]): float(w["baseline_flow_lpm"])
        for w in config.DEFAULT_WARDS
    }


def classify_by_prototype_rules(
    *,
    oxygen_percent: float,
    pressure_bar: float,
    flow_lpm: float,
    temperature_c: float,
) -> int:
    """Assign 0 (Normal), 1 (Warning), or 2 (Critical) via prototype thresholds.

    NOTE: Thresholds in config.SAFETY_THRESHOLDS are PROTOTYPE DEMONSTRATION
    VALUES and are NOT clinically validated.
    """
    th = config.SAFETY_THRESHOLDS
    if (
        oxygen_percent < th["oxygen_percent"]["min_critical"]
        or pressure_bar < th["pressure_bar"]["min_critical"]
        or pressure_bar > th["pressure_bar"]["max_critical"]
        or flow_lpm > th["flow_lpm"]["max_critical"]
        or temperature_c > th["temperature_c"]["max_critical"]
    ):
        return 2

    if (
        oxygen_percent < th["oxygen_percent"]["min_warning"]
        or pressure_bar < th["pressure_bar"]["min_warning"]
        or flow_lpm > th["flow_lpm"]["max_warning"]
        or temperature_c > th["temperature_c"]["max_warning"]
    ):
        return 1

    return 0


def generate_synthetic_dataset(
    samples_per_ward: int = 600,
    seed: int = 42,
) -> pd.DataFrame:
    """Generate a labelled synthetic multi-ward dataset for simulation-only ML.

    Uses ward-specific normal baselines (config.WARD_NORMAL_BASELINES) and
    contiguous multi-step episodes so Normal training data stays free of
    post-fault recovery spikes while capturing realistic ward variations.
    """
    if samples_per_ward < 20:
        raise ValueError("samples_per_ward must be at least 20.")

    rng = np.random.default_rng(seed)
    baselines = ward_baseline_map()
    ward_profiles = config.WARD_NORMAL_BASELINES
    rows: list[dict[str, Any]] = []

    warning_scenarios = ("demand_surge", "purity_warning", "pressure_dip", "warm_ambient")
    critical_scenarios = ("leak", "purity_critical", "overheat", "extreme_flow")

    for ward_name, base_flow in baselines.items():
        wp = ward_profiles.get(
            ward_name,
            {
                "flow_mean": base_flow,
                "flow_std": 7.5,
                "pressure_mean": 7.8,
                "pressure_std": 0.14,
                "o2_mean": 95.5,
                "o2_std": 0.30,
                "temp_mean": 23.5,
                "temp_std": 0.60,
            },
        )
        step = 0
        while step < samples_per_ward:
            roll = float(rng.random())
            if roll < 0.68:
                scenario = "normal"
                ep_len = min(int(rng.integers(14, 28)), samples_per_ward - step)
            elif roll < 0.84:
                scenario = str(rng.choice(warning_scenarios))
                ep_len = min(int(rng.integers(4, 8)), samples_per_ward - step)
            else:
                scenario = str(rng.choice(critical_scenarios))
                ep_len = min(int(rng.integers(4, 8)), samples_per_ward - step)

            prev_pressure = float(wp["pressure_mean"])
            prev_flow = float(wp["flow_mean"])
            flow_history: list[float] = [prev_flow]

            for ep_step in range(ep_len):
                hour_of_day = float(((step + ep_step) * 0.25) % 24.0)
                diurnal_wave = math.sin((hour_of_day - 6.0) * math.pi / 12.0)

                # Ward-specific normal variation matching simulator & diurnal spread
                o2 = float(wp["o2_mean"]) + 0.15 * diurnal_wave + float(
                    rng.normal(0.0, float(wp["o2_std"]))
                )
                flow = float(wp["flow_mean"]) + 8.0 * diurnal_wave + float(
                    rng.normal(0.0, float(wp["flow_std"]))
                )
                pressure = (
                    float(wp["pressure_mean"])
                    + 0.08 * diurnal_wave
                    - 0.001 * (flow - float(wp["flow_mean"]))
                    + float(rng.normal(0.0, float(wp["pressure_std"])))
                )
                temp = float(wp["temp_mean"]) + 0.6 * diurnal_wave + float(
                    rng.normal(0.0, float(wp["temp_std"]))
                )

                if scenario == "demand_surge":
                    flow = float(rng.uniform(515.0, 640.0))
                    pressure = float(rng.uniform(3.9, 4.42))
                elif scenario == "purity_warning":
                    o2 = float(rng.uniform(90.4, 92.6))
                elif scenario == "pressure_dip":
                    pressure = float(rng.uniform(3.65, 4.4))
                elif scenario == "warm_ambient":
                    temp = float(rng.uniform(35.5, 39.4))
                elif scenario == "leak":
                    pressure = float(rng.uniform(2.1, 3.35))
                    flow = max(flow, float(wp["flow_mean"]) * float(rng.uniform(1.6, 2.5)))
                elif scenario == "purity_critical":
                    o2 = float(rng.uniform(82.0, 89.4))
                elif scenario == "overheat":
                    temp = float(rng.uniform(40.6, 46.5))
                elif scenario == "extreme_flow":
                    flow = float(rng.uniform(720.0, 880.0))
                    pressure = float(rng.uniform(2.8, 3.45))

                o2 = float(np.clip(o2, 0.0, 100.0))
                pressure = float(np.clip(pressure, 0.2, 24.0))
                flow = float(np.clip(flow, 0.0, 2400.0))
                temp = float(np.clip(temp, -10.0, 80.0))

                flow_history.append(flow)
                if len(flow_history) > 4:
                    flow_history.pop(0)
                rolling_flow = float(sum(flow_history) / len(flow_history))

                pressure_delta = pressure - prev_pressure
                flow_delta = flow - prev_flow
                prev_pressure = pressure
                prev_flow = flow

                label = classify_by_prototype_rules(
                    oxygen_percent=o2,
                    pressure_bar=pressure,
                    flow_lpm=flow,
                    temperature_c=temp,
                )

                rows.append(
                    {
                        "ward": ward_name,
                        "scenario": scenario,
                        "oxygen_percent": round(o2, 3),
                        "pressure_bar": round(pressure, 3),
                        "flow_lpm": round(flow, 3),
                        "temperature_c": round(temp, 3),
                        "flow_baseline_ratio": round(flow / base_flow, 4),
                        "pressure_delta": round(pressure_delta, 4),
                        "flow_delta": round(flow_delta, 4),
                        "rolling_flow_mean": round(rolling_flow, 3),
                        "hour_of_day": round(hour_of_day, 2),
                        "label": label,
                        "label_name": CLASS_LABELS[label],
                    }
                )

            step += ep_len

    return pd.DataFrame(rows)
