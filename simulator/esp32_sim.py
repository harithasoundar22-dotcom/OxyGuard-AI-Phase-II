"""Multi-ward ESP32 telemetry & fault-injection simulator (SIMULATION_MODE)."""

from __future__ import annotations

import argparse
import math
import random
import time
from typing import Any

import requests

import config

WARD_PROFILES: dict[str, dict[str, float]] = {
    "ICU": {"flow": 185.0, "pressure": 7.9, "o2": 95.6, "temp": 23.2},
    "Emergency": {"flow": 120.0, "pressure": 7.7, "o2": 95.4, "temp": 24.1},
    "OT": {"flow": 75.0, "pressure": 8.1, "o2": 96.0, "temp": 21.8},
    "General Ward": {"flow": 65.0, "pressure": 7.5, "o2": 95.1, "temp": 24.8},
}


def generate_telemetry_payload(
    ward: str = "ICU",
    *,
    device_id: str | None = None,
    scenario: str = "normal",
    step: int = 0,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Generate a single simulated ESP32 telemetry payload for a given scenario.

    Supported scenarios:
    - normal: nominal ward operation
    - leak: critical pressure drop (< 3.5 bar) + elevated flow
    - purity_drop: critical O2 concentration (< 90%)
    - demand_surge: high flow (> 500 L/min) + warning pressure dip
    - overheat: critical temperature (> 40°C)
    - sensor_fault: single faulted sensor (oxygen_percent=None, fault_mask=1)
    - all_faulted: all essential sensors faulted/unconfigured (fault_mask=15)
    """
    profile = WARD_PROFILES.get(ward, WARD_PROFILES["ICU"])
    rand = rng or random.Random()
    node_id = device_id or f"SIM-{ward.upper().replace(' ', '-')}-01"

    wave = math.sin(step * 0.25)
    o2 = round(profile["o2"] + 0.2 * wave + rand.uniform(-0.15, 0.15), 2)
    pressure = round(profile["pressure"] + 0.1 * wave + rand.uniform(-0.08, 0.08), 2)
    flow = round(profile["flow"] + 8.0 * wave + rand.uniform(-5.0, 5.0), 2)
    temp = round(profile["temp"] + 0.3 * wave + rand.uniform(-0.2, 0.2), 2)
    humidity = round(48.0 + rand.uniform(-2.0, 2.0), 1)
    fault_mask = 0
    faulted_channels: list[str] = []

    if scenario == "leak":
        pressure = round(3.1 + rand.uniform(-0.15, 0.1), 2)
        flow = round(profile["flow"] * 2.2, 2)
    elif scenario == "purity_drop":
        o2 = round(87.5 + rand.uniform(-0.4, 0.4), 2)
    elif scenario == "demand_surge":
        flow = round(540.0 + rand.uniform(-15.0, 25.0), 2)
        pressure = round(4.2 + rand.uniform(-0.1, 0.1), 2)
    elif scenario == "overheat":
        temp = round(41.5 + rand.uniform(-0.3, 0.6), 2)
    elif scenario == "sensor_fault":
        o2 = None  # Explicit faulted channel
        fault_mask = 1
        faulted_channels = ["oxygen_percent"]
    elif scenario == "all_faulted":
        o2 = None
        pressure = None
        flow = None
        temp = None
        humidity = None
        fault_mask = 15
        faulted_channels = list(config.ESSENTIAL_SENSORS)

    payload: dict[str, Any] = {
        "device_id": node_id,
        "ward": ward,
        "firmware_version": "sim-0.2.0-phase2",
        "is_simulated": True,
        "fault_mask": fault_mask,
        "faulted_channels": faulted_channels,
        "oxygen_percent": o2,
        "pressure_bar": pressure,
        "flow_lpm": flow,
        "temperature_c": temp,
        "humidity_percent": humidity,
    }
    return payload


def run_simulation(
    base_url: str,
    api_key: str,
    cycles: int,
    interval_sec: float,
    scenario: str,
    target_ward: str,
) -> None:
    """Stream simulated payloads to POST /api/telemetry."""
    endpoint = f"{base_url.rstrip('/')}/api/telemetry"
    headers = {"Content-Type": "application/json", "X-API-Key": api_key}
    rng = random.Random(42)

    for step in range(cycles):
        for ward in WARD_PROFILES:
            active_scenario = scenario if ward == target_ward else "normal"
            payload = generate_telemetry_payload(
                ward=ward, scenario=active_scenario, step=step, rng=rng
            )
            resp = requests.post(endpoint, json=payload, headers=headers, timeout=5.0)
            print(f"[step={step} ward={ward} scenario={active_scenario}] HTTP {resp.status_code}: {resp.text}")
        if step < cycles - 1:
            time.sleep(interval_sec)


def main() -> None:
    parser = argparse.ArgumentParser(description="OxyGuard AI ESP32 Telemetry Simulator")
    parser.add_argument("--url", default="http://127.0.0.1:5000", help="Flask backend base URL")
    parser.add_argument("--api-key", default="dev-oxyguard-key-change-me", help="Device X-API-Key")
    parser.add_argument("--cycles", type=int, default=3, help="Number of simulation cycles")
    parser.add_argument("--interval", type=float, default=1.0, help="Seconds between cycles")
    parser.add_argument(
        "--scenario",
        default="normal",
        choices=["normal", "leak", "purity_drop", "demand_surge", "overheat", "sensor_fault", "all_faulted"],
        help="Fault scenario to inject into target ward",
    )
    parser.add_argument("--ward", default="ICU", help="Ward receiving the injected scenario")
    args = parser.parse_args()

    run_simulation(
        base_url=args.url,
        api_key=args.api_key,
        cycles=args.cycles,
        interval_sec=args.interval,
        scenario=args.scenario,
        target_ward=args.ward,
    )


if __name__ == "__main__":
    main()
