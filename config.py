"""OxyGuard AI Phase II central configuration.

All safety thresholds defined here are PROTOTYPE DEMONSTRATION VALUES
and are NOT clinically validated limits.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Keep simulation mode enabled during Phase II development and testing.
SIMULATION_MODE: bool = os.getenv("OXYGUARD_SIMULATION_MODE", "true").lower() in {
    "1",
    "true",
    "yes",
}

PROTOTYPE_THRESHOLD_NOTICE: str = (
    "PROTOTYPE DEMONSTRATION VALUES - NOT CLINICALLY VALIDATED"
)
SYNTHETIC_METRICS_NOTICE: str = (
    "SIMULATION RESULTS ONLY - SYNTHETIC DATASET METRICS, "
    "NOT REAL-WORLD HOSPITAL ACCURACY"
)

DB_PATH: str = os.getenv("OXYGUARD_DB_PATH", str(BASE_DIR / "oxyguard.db"))

# Default prototype API keys; override via OXYGUARD_API_KEYS (comma-separated).
_env_keys = os.getenv("OXYGUARD_API_KEYS", "")
VALID_API_KEYS: frozenset[str] = frozenset(
    k.strip() for k in _env_keys.split(",") if k.strip()
) or frozenset({"dev-oxyguard-key-change-me"})

# Default hospital wards (prototype baseline metadata).
DEFAULT_WARDS: tuple[dict[str, object], ...] = (
    {"name": "ICU", "baseline_flow_lpm": 185.0, "min_pressure_bar": 4.5},
    {"name": "Emergency", "baseline_flow_lpm": 120.0, "min_pressure_bar": 4.5},
    {"name": "OT", "baseline_flow_lpm": 75.0, "min_pressure_bar": 4.5},
    {"name": "General Ward", "baseline_flow_lpm": 65.0, "min_pressure_bar": 4.0},
)

# Ward-specific prototype normal baselines & variation spreads (SIMULATION ONLY).
# Aligned with simulator profiles; NOT clinically validated limits.
WARD_NORMAL_BASELINES: dict[str, dict[str, float]] = {
    "ICU": {
        "flow_mean": 185.0,
        "flow_std": 8.0,
        "pressure_mean": 7.9,
        "pressure_std": 0.14,
        "o2_mean": 95.6,
        "o2_std": 0.30,
        "temp_mean": 23.2,
        "temp_std": 0.60,
    },
    "Emergency": {
        "flow_mean": 120.0,
        "flow_std": 7.5,
        "pressure_mean": 7.7,
        "pressure_std": 0.14,
        "o2_mean": 95.4,
        "o2_std": 0.30,
        "temp_mean": 24.1,
        "temp_std": 0.60,
    },
    "OT": {
        "flow_mean": 75.0,
        "flow_std": 7.0,
        "pressure_mean": 8.1,
        "pressure_std": 0.14,
        "o2_mean": 96.0,
        "o2_std": 0.30,
        "temp_mean": 21.8,
        "temp_std": 0.60,
    },
    "General Ward": {
        "flow_mean": 65.0,
        "flow_std": 7.0,
        "pressure_mean": 7.5,
        "pressure_std": 0.14,
        "o2_mean": 95.1,
        "o2_std": 0.30,
        "temp_mean": 24.8,
        "temp_std": 0.60,
    },
}

# Consecutive valid readings required to confirm an AI-only anomaly per ward.
# Deterministic safety-rule and potential-leak alerts NEVER wait for persistence.
AI_ANOMALY_PERSISTENCE_COUNT: int = int(os.getenv("AI_ANOMALY_PERSISTENCE_COUNT", "3"))

# Essential channels required for operational status evaluation.
ESSENTIAL_SENSORS: tuple[str, ...] = (
    "oxygen_percent",
    "pressure_bar",
    "flow_lpm",
    "temperature_c",
)

ALL_SENSOR_CHANNELS: tuple[str, ...] = ESSENTIAL_SENSORS + ("humidity_percent",)

# Matches FaultMaskBits in firmware/esp32_oxyguard/sensors.h.
FAULT_MASK_BITS: dict[int, str] = {
    1 << 0: "oxygen_percent",
    1 << 1: "pressure_bar",
    1 << 2: "flow_lpm",
    1 << 3: "temperature_c",
}

# Physical plausibility bounds validated BEFORE storage or AI processing.
PLAUSIBILITY_BOUNDS: dict[str, tuple[float, float]] = {
    "oxygen_percent": (0.0, 100.0),
    "pressure_bar": (0.0, 25.0),
    "flow_lpm": (0.0, 2500.0),
    "temperature_c": (-40.0, 85.0),
    "humidity_percent": (0.0, 100.0),
}

# Configurable prototype demonstration thresholds (NOT clinically validated).
SAFETY_THRESHOLDS: dict[str, dict[str, float]] = {
    "oxygen_percent": {
        "min_critical": float(os.getenv("THRESH_O2_MIN_CRITICAL", "90.0")),
        "min_warning": float(os.getenv("THRESH_O2_MIN_WARNING", "93.0")),
    },
    "pressure_bar": {
        "min_critical": float(os.getenv("THRESH_PRESSURE_MIN_CRITICAL", "3.5")),
        "min_warning": float(os.getenv("THRESH_PRESSURE_MIN_WARNING", "4.5")),
        "max_critical": float(os.getenv("THRESH_PRESSURE_MAX_CRITICAL", "15.0")),
    },
    "flow_lpm": {
        "max_warning": float(os.getenv("THRESH_FLOW_MAX_WARNING", "500.0")),
        "max_critical": float(os.getenv("THRESH_FLOW_MAX_CRITICAL", "700.0")),
    },
    "temperature_c": {
        "max_warning": float(os.getenv("THRESH_TEMP_MAX_WARNING", "35.0")),
        "max_critical": float(os.getenv("THRESH_TEMP_MAX_CRITICAL", "40.0")),
    },
}

DEFAULT_TANK_CAPACITY_LITERS: float = 10000.0
DEFAULT_TANK_AVAILABLE_LITERS: float = 7800.0
