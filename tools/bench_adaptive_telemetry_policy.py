#!/usr/bin/env python3
"""Run the pinned synthetic adaptive telemetry policy workload."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKLOAD_PATH = ROOT / "benchmarks" / "adaptive-telemetry-policy" / "workload.json"
CRATE_MANIFEST = ROOT / "crates" / "helmet-telemetry-policy" / "Cargo.toml"
EXPECTED_CHANNELS = {
    "heart_rate": "HR",
    "spo2": "SPO2",
    "imu": "IMU",
    "gnss": "GNSS",
    "battery": "BATTERY",
}


def command_output(command: list[str]) -> str:
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(f"{command!r} failed: {result.stdout}{result.stderr}")
    return result.stdout.strip()


def source_sha() -> str:
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if event_path and Path(event_path).is_file():
        event = json.loads(Path(event_path).read_text(encoding="utf-8"))
        pull_request = event.get("pull_request")
        if pull_request:
            candidate = pull_request.get("head", {}).get("sha", "")
            if re.fullmatch(r"[0-9a-f]{40}", candidate):
                return candidate
        candidate = event.get("after", "")
        if re.fullmatch(r"[0-9a-f]{40}", candidate):
            return candidate

    candidate = os.environ.get("GITHUB_SHA", "")
    if re.fullmatch(r"[0-9a-f]{40}", candidate):
        return candidate
    candidate = command_output(["git", "rev-parse", "HEAD"])
    if not re.fullmatch(r"[0-9a-f]{40}", candidate):
        raise RuntimeError("could not resolve a 40-character source commit SHA")
    return candidate


def main() -> None:
    workload_bytes = WORKLOAD_PATH.read_bytes()
    workload = json.loads(workload_bytes)
    if workload.get("schema_version") != 1 or workload.get("synthetic_only") is not True:
        raise ValueError("workload must be schema version 1 and explicitly synthetic-only")
    channels = workload.get("channels", [])
    channel_ids = {channel.get("id") for channel in channels}
    if len(channels) != len(EXPECTED_CHANNELS) or channel_ids != set(EXPECTED_CHANNELS):
        raise ValueError("workload must define each periodic channel exactly once")
    if workload.get("device_count", 0) <= 0 or workload.get("iterations_per_device", 0) <= 0:
        raise ValueError("workload dimensions must be positive")
    for channel in channels:
        values = [value for key, value in channel.items() if key != "id"]
        if any(not isinstance(value, int) or value <= 0 for value in values):
            raise ValueError(f"channel {channel.get('id')} must use positive integer intervals")

    workload_sha = hashlib.sha256(workload_bytes).hexdigest()
    source_commit = source_sha()
    environment = os.environ.copy()
    environment.update(
        {
            "PROFILE_ID": workload["profile"]["id"],
            "PROFILE_REVISION": str(workload["profile"]["revision"]),
            "PROFILE_SHA256": workload_sha,
            "SOURCE_SHA": source_commit,
            "DEVICE_COUNT": str(workload["device_count"]),
            "ITERATIONS_PER_DEVICE": str(workload["iterations_per_device"]),
            "P0_RESERVED_SLOTS": str(workload["p0_reserved_slots"]),
            "CRITICAL_EVERY": str(workload["alert_pattern"]["critical_every"]),
            "ELEVATED_EVERY": str(workload["alert_pattern"]["elevated_every"]),
            "BACKPRESSURE_EVERY": str(workload["alert_pattern"]["backpressure_every"]),
        }
    )
    for channel in workload["channels"]:
        prefix = EXPECTED_CHANNELS[channel["id"]]
        for field, value in channel.items():
            if field == "id":
                continue
            environment[f"{prefix}_{field.upper()}"] = str(value)

    rustc_version = command_output(["rustc", "+stable", "--version"])
    cargo_version = command_output(["cargo", "+stable", "--version"])
    result = subprocess.run(
        [
            "cargo",
            "+stable",
            "run",
            "--locked",
            "--release",
            "--manifest-path",
            str(CRATE_MANIFEST),
            "--example",
            "adaptive_policy_load",
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=240,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"adaptive policy load profile failed:\n{result.stdout}\n{result.stderr}"
        )

    output_lines = [line for line in result.stdout.splitlines() if line.strip()]
    if not output_lines:
        raise RuntimeError("adaptive policy load profile emitted no JSON report")
    report = json.loads(output_lines[-1])
    report.update(
        {
            "workload_id": workload["workload_id"],
            "workload_sha256": workload_sha,
            "rustc_version": rustc_version,
            "cargo_version": cargo_version,
            "platform": platform.platform(),
            "architecture": platform.machine(),
            "logical_cpu_count": os.cpu_count(),
        }
    )
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
