"""Versioned scenario manifest loading and bounded validation."""
from __future__ import annotations

import json
from math import isfinite
from pathlib import Path
from typing import Any

_CATALOG_PATH = Path(__file__).parent / "profiles" / "v1.json"
_EXPECTED_ROLES = {"ppg", "imu", "environment", "gnss", "gas"}
_EXPECTED_PROFILES = {"normal_shift", "fall_event", "low_spo2", "gnss_loss", "gas_leak"}
_CLOCK_KEYS = (
    "imu_timestamp_step_us",
    "environment_timestamp_step_us",
    "gnss_timestamp_step_us",
    "gas_timestamp_step_us",
    "ppg_sampling_rate_hz",
    "ppg_burst_seconds",
    "ppg_burst_interval_seconds",
)


def _positive_int(value: Any, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _frame_count(duration_seconds: int, step_us: int) -> int:
    duration_us = duration_seconds * 1_000_000
    return (duration_us + step_us - 1) // step_us


def _validate_segments(
    segments: Any,
    frame_count: int,
    *,
    name: str,
    allowed_states: set[str] | None = None,
) -> None:
    if not isinstance(segments, list) or not segments:
        raise ValueError(f"{name} must be a non-empty list")
    expected_start = 0
    for segment in segments:
        if not isinstance(segment, dict):
            raise ValueError(f"{name} entries must be objects")
        start = segment.get("start_sequence")
        end = segment.get("end_sequence")
        if type(start) is not int or type(end) is not int:
            raise ValueError(f"{name} sequence bounds must be integers")
        if start != expected_start or end <= start or end > frame_count:
            raise ValueError(f"{name} must be contiguous, non-empty, and within the replay")
        if allowed_states is not None and segment.get("state") not in allowed_states:
            raise ValueError(f"{name} contains an unsupported state")
        expected_start = end
    if expected_start != frame_count:
        raise ValueError(f"{name} must cover every configured sequence")


def validate_profile_catalog(catalog: Any) -> None:
    """Validate the version-1 scenario manifest without a runtime schema dependency."""
    if not isinstance(catalog, dict) or catalog.get("schema_version") != 1:
        raise ValueError("scenario catalog schema_version must be 1")
    profiles = catalog.get("profiles")
    if not isinstance(profiles, list):
        raise ValueError("scenario catalog profiles must be a list")
    profile_ids = [profile.get("id") for profile in profiles if isinstance(profile, dict)]
    if len(profile_ids) != len(profiles) or len(profile_ids) != len(set(profile_ids)):
        raise ValueError("scenario profile IDs must be unique objects")
    if set(profile_ids) != _EXPECTED_PROFILES:
        raise ValueError("version-1 catalog must contain the five documented scenario profiles")

    for profile in profiles:
        if (
            type(profile.get("version")) is not int
            or profile["version"] != 1
            or type(profile.get("duration_seconds")) is not int
            or profile["duration_seconds"] != 600
        ):
            raise ValueError("version-1 profiles must describe a ten-minute shift")
        sensor_roles = profile.get("sensor_roles")
        if (
            not isinstance(sensor_roles, list)
            or len(sensor_roles) != len(_EXPECTED_ROLES)
            or any(not isinstance(role, str) for role in sensor_roles)
            or set(sensor_roles) != _EXPECTED_ROLES
        ):
            raise ValueError("every profile must declare each sensor role exactly once")
        if profile.get("evidence_scope") != "SOFTWARE_SIMULATION_ONLY":
            raise ValueError("scenario evidence scope must remain software simulation only")
        if profile.get("activation_allowed") is not False:
            raise ValueError("scenario profiles cannot authorize physical activation")

        clock = profile.get("fixture_clock")
        if not isinstance(clock, dict):
            raise ValueError("fixture_clock must be an object")
        for key in _CLOCK_KEYS:
            _positive_int(clock.get(key), f"fixture_clock.{key}")

        duration = profile["duration_seconds"]
        imu_count = _frame_count(duration, clock["imu_timestamp_step_us"])
        environment_count = _frame_count(duration, clock["environment_timestamp_step_us"])
        gnss_count = _frame_count(duration, clock["gnss_timestamp_step_us"])
        gas_count = _frame_count(duration, clock["gas_timestamp_step_us"])
        burst_count = (duration + clock["ppg_burst_interval_seconds"] - 1) // clock[
            "ppg_burst_interval_seconds"
        ]
        ppg_count = (
            burst_count
            * clock["ppg_burst_seconds"]
            * clock["ppg_sampling_rate_hz"]
        )
        if any(count > 4096 for count in (imu_count, environment_count, gnss_count, gas_count, ppg_count)):
            raise ValueError("a scenario exceeds a source generator's bounded frame capacity")

        ppg = profile.get("ppg")
        if not isinstance(ppg, dict):
            raise ValueError("ppg configuration must be an object")
        if ppg.get("contact_quality") not in {"good", "degraded", "poor", "unknown"}:
            raise ValueError("ppg contact_quality is unsupported")
        for event in ppg.get("contact_events", []):
            if (
                type(event.get("start_sequence")) is not int
                or type(event.get("end_sequence")) is not int
                or event["start_sequence"] < 0
                or event["end_sequence"] <= event["start_sequence"]
                or event["end_sequence"] > ppg_count
            ):
                raise ValueError("PPG contact event is outside the configured replay")
        for fault in ppg.get("faults", []):
            if (
                fault.get("channel") not in {"red", "infrared"}
                or type(fault.get("sequence")) is not int
                or not 0 <= fault["sequence"] < ppg_count
                or fault.get("status") not in {"Fault", "Missing", "Stale", "Invalid", "TransportFault", "DeviceFault", "FifoOverrun"}
            ):
                raise ValueError("PPG fault must preserve an explicit non-valid status")

        imu = profile.get("imu")
        if not isinstance(imu, dict):
            raise ValueError("imu configuration must be an object")
        _validate_segments(
            imu.get("segments"),
            imu_count,
            name="imu.segments",
            allowed_states={"standing", "walking", "running", "sitting", "lying", "fall"},
        )
        fall_segments = [
            segment for segment in imu["segments"] if segment["state"] == "fall"
        ]
        fall = imu.get("fall")
        if bool(fall_segments) != isinstance(fall, dict):
            raise ValueError("a fall trajectory is required exactly when a FALL segment is declared")
        if isinstance(fall, dict):
            segment = fall_segments[0]
            if (
                fall.get("freefall_start_sequence", -1) < segment["start_sequence"]
                or fall.get("freefall_end_sequence", -1) <= fall.get("freefall_start_sequence", -1)
                or fall.get("impact_end_sequence", -1) <= fall.get("freefall_end_sequence", -1)
                or fall.get("impact_end_sequence", -1) > segment["end_sequence"]
                or (
                    fall.get("weak_motion_enabled")
                    and fall.get("weak_motion_end_sequence", -1) > segment["end_sequence"]
                )
            ):
                raise ValueError("fall phases must be ordered and remain inside the FALL segment")

        environment = profile.get("environment")
        if not isinstance(environment, dict):
            raise ValueError("environment configuration must be an object")
        _positive_int(environment.get("configuration_id"), "environment.configuration_id")

        gnss = profile.get("gnss")
        if not isinstance(gnss, dict):
            raise ValueError("gnss configuration must be an object")
        waypoints = gnss.get("waypoints")
        if not isinstance(waypoints, list) or not waypoints or waypoints[0].get("sequence") != 0:
            raise ValueError("GNSS waypoints must start at sequence zero")
        waypoint_sequences = [point.get("sequence") for point in waypoints]
        if (
            any(type(sequence) is not int for sequence in waypoint_sequences)
            or waypoint_sequences != sorted(set(waypoint_sequences))
            or waypoint_sequences[-1] >= gnss_count
        ):
            raise ValueError("GNSS waypoints must be ordered and inside the replay")
        _validate_segments(gnss.get("quality_segments"), gnss_count, name="gnss.quality_segments")
        for segment in gnss["quality_segments"]:
            if segment.get("fix_type") == "no_fix" and (
                segment.get("hdop") is not None or segment.get("satellites") != 0
            ):
                raise ValueError("GNSS no-fix intervals must preserve null HDOP and zero satellites")
            if segment.get("fix_type") != "no_fix" and (
                not isinstance(segment.get("hdop"), (int, float))
                or segment.get("satellites", 0) < 4
            ):
                raise ValueError("valid GNSS intervals require HDOP and sufficient satellites")

        gas = profile.get("gas")
        if not isinstance(gas, dict) or gas.get("scenario_label") not in {
            "synthetic_environment", "synthetic_gas_leak", "synthetic_release"
        }:
            raise ValueError("gas scenario must have an explicitly synthetic label")
        channels = gas.get("channels")
        if (
            not isinstance(channels, list)
            or len(channels) != 2
            or any(not isinstance(channel, dict) for channel in channels)
        ):
            raise ValueError("gas configuration must contain exactly two channel objects")
        channel_kinds = [channel.get("kind") for channel in channels]
        if (
            any(not isinstance(kind, str) for kind in channel_kinds)
            or set(channel_kinds) != {"co", "co2"}
        ):
            raise ValueError("gas configuration must declare exactly one CO and one CO2 channel")
        for channel in channels:
            for key in ("baseline_ppm", "maximum_ppm", "noise_amplitude_ppm", "uncertainty_ppm"):
                value = channel.get(key)
                if type(value) not in (int, float) or not isfinite(value):
                    raise ValueError(f"gas channel {key} must be a finite number")
            if (
                channel["baseline_ppm"] < 0
                or channel["maximum_ppm"] <= 0
                or channel["baseline_ppm"] > channel["maximum_ppm"]
                or channel["noise_amplitude_ppm"] < 0
                or channel["uncertainty_ppm"] < 0
            ):
                raise ValueError("gas channel values must be non-negative and within the declared maximum")
            events = channel.get("events")
            if not isinstance(events, list):
                raise ValueError("gas channel events must be a list")
            for event in events:
                if not isinstance(event, dict):
                    raise ValueError("gas events must be objects")
                peak = event.get("peak_delta_ppm")
                if (
                    type(event.get("start_sequence")) is not int
                    or type(event.get("end_sequence")) is not int
                    or event["start_sequence"] < 0
                    or event["end_sequence"] <= event["start_sequence"]
                    or event["end_sequence"] > gas_count
                    or event.get("shape") not in {"ramp", "step", "pulse"}
                    or type(peak) not in (int, float)
                    or not isfinite(peak)
                    or peak <= 0
                    or peak > channel["maximum_ppm"]
                ):
                    raise ValueError("gas event is outside its channel or replay bounds")


def load_catalog() -> dict[str, Any]:
    """Load and validate the bundled, versioned scenario catalog."""
    catalog = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    validate_profile_catalog(catalog)
    return catalog


def load_profile(profile_id: str, version: int = 1) -> dict[str, Any]:
    """Return one immutable-by-convention profile manifest by ID and version."""
    if not profile_id:
        raise ValueError("profile_id is required")
    if type(version) is not int or version < 1:
        raise ValueError("profile version must be positive")
    catalog = load_catalog()
    for profile in catalog["profiles"]:
        if profile["id"] == profile_id and profile["version"] == version:
            return profile
    raise KeyError(f"unknown simulator profile/version: {profile_id}@v{version}")
