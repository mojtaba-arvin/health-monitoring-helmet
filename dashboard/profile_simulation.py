"""Bounded, deterministic software-only simulation of a saved hardware profile."""

from __future__ import annotations

import re
from typing import Any, Mapping

from sim.profiles import ProfileSimulationConfig, simulate_profile

MAX_SIMULATION_FRAMES = 32
TIMESTAMP_STEP_US = 10_000
MAX_RESPONSE_BYTES = 64_000


def run_profile_simulation(profile: Mapping[str, Any], profile_sha256: str) -> dict[str, Any]:
    """Run a bounded scenario bound to one immutable profile revision.

    The registry validates the complete profile schema before this function is
    called. The simulator still validates the declared virtual topology and
    rejects unresolved bus references. The result is never physical HIL evidence.
    """
    if not isinstance(profile, Mapping):
        raise ValueError("profile must be an object")
    if not isinstance(profile_sha256, str) or re.fullmatch(r"[0-9a-f]{64}", profile_sha256) is None:
        raise ValueError("profile_sha256 must be a lowercase SHA-256 digest")

    profile_id = profile.get("profile_id")
    revision = profile.get("revision")
    if not isinstance(profile_id, str) or not profile_id:
        raise ValueError("profile_id must be a non-empty string")
    if type(revision) is not int or revision < 1:
        raise ValueError("profile revision must be a positive integer")

    seed = int(profile_sha256[:16], 16) or 1
    configuration_id = int(profile_sha256[16:24], 16) or 1
    config = ProfileSimulationConfig(
        seed=seed,
        frame_count=MAX_SIMULATION_FRAMES,
        timestamp_step_us=TIMESTAMP_STEP_US,
        configuration_id=configuration_id,
    )
    result = simulate_profile(profile, config)

    devices = [
        {
            "device_id": device.device_id,
            "role": device.role,
            "vendor": device.vendor,
            "model": device.model,
            "driver_id": device.driver_id,
            "driver_version": device.driver_version,
            "bus_ids": list(device.bus_ids),
            "capabilities": list(device.capabilities),
        }
        for device in result.hardware.devices
    ]
    frames = [
        {
            "timestamp_us": frame.timestamp_us,
            "sequence": frame.sequence,
            "power_available": frame.power_available,
            "observations": [
                {
                    "device_id": observation.device_id,
                    "role": observation.role,
                    "status": observation.status,
                    "raw_counts": (
                        list(observation.raw_counts)
                        if observation.raw_counts is not None
                        else None
                    ),
                    "configuration_id": observation.configuration_id,
                    "environmental_fixture_present": (
                        observation.environmental_fixture is not None
                    ),
                }
                for observation in frame.observations
            ],
        }
        for frame in result.frames
    ]
    payload = {
        "schema_version": 1,
        "profile_id": result.profile_id,
        "profile_revision": result.revision,
        "profile_sha256": profile_sha256,
        "simulation": {
            "scenario_id": configuration_id,
            "seed": seed,
            "frame_count": len(result.frames),
            "timestamp_step_us": TIMESTAMP_STEP_US,
            "deterministic": True,
        },
        "evidence": result.evidence_metadata(),
        "hardware": {
            "buses": [
                {
                    "bus_id": bus.bus_id,
                    "kind": bus.kind,
                    "frequency_hz": bus.frequency_hz,
                    "optional": bus.optional,
                }
                for bus in result.hardware.buses
            ],
            "devices": devices,
        },
        "frames": frames,
    }
    # Keep the read-only preview bounded even for profiles with many devices.
    import json

    if len(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")) > MAX_RESPONSE_BYTES:
        raise ValueError("simulation result exceeds the response size limit")
    return payload
