"""Composition of deterministic PPG, IMU, environmental, GNSS, and gas fixtures."""
from __future__ import annotations

from hashlib import sha256
from math import ceil
from typing import Any

from sim.environment.gas.model import (
    GasChannelConfig,
    GasEventProfile,
    GasEventShape,
    GasKind,
    GasSimulationConfig,
    generate_environment_events,
)
from sim.environment.model import simulate_bme280_fixture
from sim.physiology.imu import FallTrajectoryConfig, MotionState, MotionStateSegment
from sim.physiology.ppg import SyntheticRatioMapping
from sim.position.gnss import (
    FixType,
    GnssFixQualitySegment,
    GnssPosition,
    GnssSimulationConfig,
    GnssWaypoint,
    generate_gnss_simulation,
)
from sim.scenarios.catalog import load_profile
from sim.scenarios.model import GroundTruthEvent, ScenarioRun, ScenarioSample
from sim.signals.imu_motion import ImuMotionConfig, generate_imu_motion
from sim.signals.model import InputStatus
from sim.signals.ppg_waveform import (
    PpgChannelFault,
    PpgContactEvent,
    PpgContactQuality,
    PpgWaveformConfig,
    generate_ppg_waveform,
)


def _derived_seed(root_seed: int, profile_id: str, sensor_role: str) -> int:
    material = f"helmet-scenario-v1:{root_seed}:{profile_id}:{sensor_role}".encode("utf-8")
    return int.from_bytes(sha256(material).digest()[:8], "big")


def _status(value: InputStatus | str | None) -> str:
    if value is None:
        return "missing"
    raw = value.value if isinstance(value, InputStatus) else value
    known = {
        "Valid": "valid",
        "Missing": "missing",
        "Stale": "stale",
        "Saturated": "saturated",
        "Invalid": "invalid",
        "TransportFault": "transport_fault",
        "DeviceFault": "device_fault",
        "FifoOverrun": "fifo_overrun",
        "PowerFault": "power_fault",
    }
    return known.get(str(raw), str(raw).lower())


def _channel_payload(read: Any) -> tuple[dict[str, Any], str]:
    sample = read.sample
    if sample is None:
        status = _status(read.unavailable_status)
        return {"available": False, "status": status}, status
    status = _status(sample.metadata.status)
    return {
        "available": True,
        "status": status,
        "channel_id": sample.channel_id,
        "led_slot_id": sample.led_slot_id,
        "raw_count": sample.raw_count,
        "configuration_id": sample.configuration_id,
    }, status


def _build_ppg(
    profile: dict[str, Any], root_seed: int
) -> tuple[list[ScenarioSample], list[GroundTruthEvent]]:
    config_data = profile["ppg"]
    clock = profile["fixture_clock"]
    sampling_rate = clock["ppg_sampling_rate_hz"]
    burst_frames = clock["ppg_burst_seconds"] * sampling_rate
    burst_count = ceil(profile["duration_seconds"] / clock["ppg_burst_interval_seconds"])
    frame_count = burst_frames * burst_count
    contact_events = tuple(
        PpgContactEvent(
            start_sequence=item["start_sequence"],
            end_sequence=item["end_sequence"],
            quality=PpgContactQuality(item["quality"]),
        )
        for item in config_data.get("contact_events", [])
    )
    faults = tuple(
        PpgChannelFault(
            channel=item["channel"],
            sequence=item["sequence"],
            status=InputStatus(item["status"]),
        )
        for item in config_data.get("faults", [])
    )
    ratio_mapping = SyntheticRatioMapping(**config_data.get("ratio_mapping", {}))
    generator_seed = _derived_seed(root_seed, profile["id"], "ppg")
    result = generate_ppg_waveform(PpgWaveformConfig(
        seed=generator_seed,
        frame_count=frame_count,
        sampling_rate_hz=sampling_rate,
        pulse_rate_bpm=config_data["pulse_rate_bpm"],
        red_pulse_amplitude_counts=config_data["red_pulse_amplitude_counts"],
        infrared_pulse_amplitude_counts=config_data["infrared_pulse_amplitude_counts"],
        contact_quality=PpgContactQuality(config_data["contact_quality"]),
        contact_events=contact_events,
        faults=faults,
        thermal_noise_stddev_counts=config_data["thermal_noise_stddev_counts"],
        ratio_mapping=ratio_mapping,
    ))
    samples: list[ScenarioSample] = []
    interval_us = clock["ppg_burst_interval_seconds"] * 1_000_000
    sample_step_us = 1_000_000 // sampling_rate
    for sequence, frame in enumerate(result.frames):
        burst_index, within_burst = divmod(sequence, burst_frames)
        timestamp_us = burst_index * interval_us + within_burst * sample_step_us
        red, red_status = _channel_payload(frame.estimator_input.red)
        infrared, infrared_status = _channel_payload(frame.estimator_input.infrared)
        statuses = (red_status, infrared_status)
        status = next((item for item in statuses if item != "valid"), "valid")
        samples.append(ScenarioSample(
            sensor_role="ppg",
            sequence=sequence,
            timestamp_us=timestamp_us,
            source="SIMULATED",
            status=status,
            evidence_class="synthetic",
            payload={
                "red": red,
                "infrared": infrared,
                "contact_quality": frame.estimator_input.contact_quality.value,
                "sampling_rate_hz": sampling_rate,
                "generator_seed": result.seed,
            },
        ))
    target = result.ratio_target
    truth = [GroundTruthEvent(
        sensor_role="ppg",
        sequence_start=0,
        sequence_end=len(result.frames),
        timestamp_start_us=0,
        timestamp_end_us=samples[-1].timestamp_us,
        label="synthetic_ratio_target",
        payload={
            "value": target.value,
            "mapping_id": target.mapping_id,
            "mapping_version": target.mapping_version,
            "verification_status": target.verification_status,
            "target_kind": target.target_kind,
            "generator_seed": result.seed,
            "clinical_spo2_estimate": False,
        },
    )]
    return samples, truth


def _build_imu(
    profile: dict[str, Any], root_seed: int
) -> tuple[list[ScenarioSample], list[GroundTruthEvent]]:
    config_data = profile["imu"]
    clock = profile["fixture_clock"]
    step_us = clock["imu_timestamp_step_us"]
    frame_count = (profile["duration_seconds"] * 1_000_000 + step_us - 1) // step_us
    segments = tuple(
        MotionStateSegment(
            start_sequence=item["start_sequence"],
            end_sequence=item["end_sequence"],
            state=MotionState(item["state"]),
        )
        for item in config_data["segments"]
    )
    fall_data = config_data.get("fall")
    fall = FallTrajectoryConfig(**fall_data) if isinstance(fall_data, dict) else None
    generator_seed = _derived_seed(root_seed, profile["id"], "imu")
    result = generate_imu_motion(ImuMotionConfig(
        seed=generator_seed,
        frame_count=frame_count,
        timestamp_step_us=step_us,
        state_segments=segments,
        fall_trajectory=fall,
        acceleration_noise_stddev_counts=config_data["acceleration_noise_stddev_counts"],
        angular_rate_noise_stddev_counts=config_data["angular_rate_noise_stddev_counts"],
    ))
    samples: list[ScenarioSample] = []
    for frame in result.frames:
        read = frame.estimator_input
        if read.sample is None:
            status = _status(read.unavailable_status)
            payload: dict[str, Any] = {"available": False}
        else:
            sample = read.sample
            status = _status(sample.metadata.status)
            payload = {
                "available": True,
                "acceleration_counts": list(sample.acceleration_counts),
                "angular_rate_counts": list(sample.angular_rate_counts),
                "configuration_id": sample.configuration_id,
                "generator_seed": result.seed,
            }
        timestamp_us = frame.ground_truth.timestamp_us
        samples.append(ScenarioSample(
            sensor_role="imu",
            sequence=frame.ground_truth.sequence,
            timestamp_us=timestamp_us,
            source="SIMULATED",
            status=status,
            evidence_class="synthetic",
            payload=payload,
        ))

    truth_events: list[GroundTruthEvent] = []
    start = 0
    current_key: tuple[str, str | None] | None = None
    for index, frame in enumerate(result.frames + (None,)):  # sentinel closes the last interval
        if frame is None:
            next_key = None
        else:
            truth = frame.ground_truth
            next_key = (
                truth.motion_state.value,
                truth.fall_phase.value if truth.fall_phase is not None else None,
            )
        if current_key is None:
            current_key = next_key
            continue
        if next_key == current_key:
            continue
        end = index
        state, phase = current_key
        label = "fall_phase" if phase is not None else "motion_state"
        payload = {"motion_state": state, "generator_seed": result.seed}
        if phase is not None:
            payload["phase"] = phase
        truth_events.append(GroundTruthEvent(
            sensor_role="imu",
            sequence_start=start,
            sequence_end=end,
            timestamp_start_us=start * step_us,
            timestamp_end_us=min(profile["duration_seconds"] * 1_000_000, end * step_us),
            label=label,
            payload=payload,
        ))
        start = index
        current_key = next_key
    return samples, truth_events


def _build_environment(
    profile: dict[str, Any], root_seed: int
) -> list[ScenarioSample]:
    clock = profile["fixture_clock"]
    step_us = clock["environment_timestamp_step_us"]
    frame_count = (profile["duration_seconds"] * 1_000_000 + step_us - 1) // step_us
    generator_seed = _derived_seed(root_seed, profile["id"], "environment")
    frames = simulate_bme280_fixture(
        seed=generator_seed,
        frame_count=frame_count,
        timestamp_step_us=step_us,
        configuration_id=profile["environment"]["configuration_id"],
    )
    samples: list[ScenarioSample] = []
    for frame in frames:
        sample = frame.sample
        payload: dict[str, Any] = {
            "raw_registers_hex": frame.raw_registers.hex(),
            "calibration_first_hex": frame.calibration_first.hex(),
            "calibration_humidity_hex": frame.calibration_humidity.hex(),
            "configuration_id": frame.configuration_id,
            "driver_id": frame.driver_id,
            "driver_version": frame.driver_version,
            "source_revision": frame.source_revision,
            "datasheet_revision": frame.datasheet_revision,
            "generator_seed": frame.seed,
        }
        if sample is not None:
            payload.update({
                "raw_temperature": sample.raw_temperature,
                "raw_pressure": sample.raw_pressure,
                "raw_humidity": sample.raw_humidity,
                "calibration_id": sample.calibration_id,
            })
        else:
            payload.update({
                "raw_temperature": None,
                "raw_pressure": None,
                "raw_humidity": None,
                "calibration_id": None,
            })
        samples.append(ScenarioSample(
            sensor_role="environment",
            sequence=frame.metadata.sequence,
            timestamp_us=frame.metadata.timestamp_us,
            source="SIMULATED",
            status=_status(frame.metadata.status),
            evidence_class="synthetic",
            payload=payload,
        ))
    return samples


def _build_gnss(
    profile: dict[str, Any], root_seed: int
) -> tuple[list[ScenarioSample], list[GroundTruthEvent]]:
    config_data = profile["gnss"]
    clock = profile["fixture_clock"]
    step_us = clock["gnss_timestamp_step_us"]
    frame_count = (profile["duration_seconds"] * 1_000_000 + step_us - 1) // step_us
    waypoints = tuple(
        GnssWaypoint(
            sequence=item["sequence"],
            position=GnssPosition(
                latitude_deg=item["latitude_deg"],
                longitude_deg=item["longitude_deg"],
                altitude_m=item["altitude_m"],
            ),
        )
        for item in config_data["waypoints"]
    )
    quality_segments = tuple(
        GnssFixQualitySegment(
            start_sequence=item["start_sequence"],
            end_sequence=item["end_sequence"],
            fix_type=FixType(item["fix_type"]),
            hdop=item["hdop"],
            satellites=item["satellites"],
        )
        for item in config_data["quality_segments"]
    )
    generator_seed = _derived_seed(root_seed, profile["id"], "gnss")
    result = generate_gnss_simulation(GnssSimulationConfig(
        seed=generator_seed,
        frame_count=frame_count,
        timestamp_step_us=step_us,
        waypoints=waypoints,
        quality_segments=quality_segments,
        max_position_error_m=config_data["max_position_error_m"],
        user_equivalent_range_error_m=config_data["user_equivalent_range_error_m"],
        configuration_id=1,
    ))
    samples: list[ScenarioSample] = []
    truth: list[GroundTruthEvent] = []
    for frame in result.frames:
        fix = frame.fix
        fix_payload = None
        if fix is not None:
            fix_payload = {
                "latitude_deg": fix.position.latitude_deg,
                "longitude_deg": fix.position.longitude_deg,
                "altitude_m": fix.position.altitude_m,
                "accuracy_m": fix.accuracy_m,
                "source": fix.source,
                "evidence_class": fix.evidence_class,
                "configuration_id": fix.configuration_id,
            }
        samples.append(ScenarioSample(
            sensor_role="gnss",
            sequence=frame.sequence,
            timestamp_us=frame.timestamp_us,
            source=result.source,
            status=_status(frame.status),
            evidence_class=result.evidence_class,
            payload={
                "fix_type": frame.fix_type.value,
                "hdop": frame.hdop,
                "satellites": frame.satellites,
                "fix": fix_payload,
                "generator_seed": result.seed,
            },
        ))
        position = frame.ground_truth.position
        truth.append(GroundTruthEvent(
            sensor_role="gnss",
            sequence_start=frame.sequence,
            sequence_end=frame.sequence + 1,
            timestamp_start_us=frame.timestamp_us,
            timestamp_end_us=frame.timestamp_us,
            label="position",
            payload={
                "latitude_deg": position.latitude_deg,
                "longitude_deg": position.longitude_deg,
                "altitude_m": position.altitude_m,
                "generator_seed": result.seed,
            },
        ))
    return samples, truth


def _build_gas(
    profile: dict[str, Any], root_seed: int
) -> tuple[list[ScenarioSample], list[GroundTruthEvent]]:
    config_data = profile["gas"]
    clock = profile["fixture_clock"]
    step_us = clock["gas_timestamp_step_us"]
    frame_count = (profile["duration_seconds"] * 1_000_000 + step_us - 1) // step_us
    channels = tuple(
        GasChannelConfig(
            kind=GasKind(item["kind"]),
            baseline_ppm=item["baseline_ppm"],
            maximum_ppm=item["maximum_ppm"],
            noise_amplitude_ppm=item["noise_amplitude_ppm"],
            uncertainty_ppm=item["uncertainty_ppm"],
            events=tuple(
                GasEventProfile(
                    event_id=event["event_id"],
                    start_sequence=event["start_sequence"],
                    end_sequence=event["end_sequence"],
                    peak_delta_ppm=event["peak_delta_ppm"],
                    shape=GasEventShape(event["shape"]),
                )
                for event in item.get("events", [])
            ),
        )
        for item in config_data["channels"]
    )
    generator_seed = _derived_seed(root_seed, profile["id"], "gas")
    result = generate_environment_events(GasSimulationConfig(
        seed=generator_seed,
        frame_count=frame_count,
        timestamp_step_us=step_us,
        channels=channels,
        configuration_id=1,
        scenario_label=config_data["scenario_label"],
    ))
    samples: list[ScenarioSample] = []
    truth: list[GroundTruthEvent] = []
    for frame in result.frames:
        for channel_index, observation in enumerate(frame.observations):
            samples.append(ScenarioSample(
                sensor_role="gas",
                sequence=frame.sequence * len(frame.observations) + channel_index,
                timestamp_us=frame.timestamp_us,
                source=observation.source,
                status=_status(observation.status),
                evidence_class=observation.evidence_class,
                payload={
                    "frame_sequence": frame.sequence,
                    "channel": observation.channel.value,
                    "role": observation.role,
                    "unit": observation.unit,
                    "value_ppm": observation.value_ppm,
                    "uncertainty_ppm": observation.uncertainty_ppm,
                    "configuration_id": observation.configuration_id,
                    "generator_seed": result.seed,
                },
            ))
        for ground_truth in frame.ground_truth:
            truth.append(GroundTruthEvent(
                sensor_role="gas",
                sequence_start=frame.sequence,
                sequence_end=frame.sequence + 1,
                timestamp_start_us=frame.timestamp_us,
                timestamp_end_us=frame.timestamp_us,
                label="gas_event_state",
                payload={
                    "channel": ground_truth.channel.value,
                    "event_active": ground_truth.event_active,
                    "event_delta_ppm": ground_truth.event_delta_ppm,
                    "generator_seed": result.seed,
                },
            ))
    return samples, truth


def run_profile(profile_id: str, version: int = 1, seed: int = 1) -> ScenarioRun:
    """Run one versioned ten-minute scenario with deterministic per-sensor seeds."""
    if type(seed) is not int or not 0 <= seed <= 0xFFFFFFFFFFFFFFFF:
        raise ValueError("seed must be an unsigned 64-bit integer")
    profile = load_profile(profile_id, version)
    ppg_samples, ppg_truth = _build_ppg(profile, seed)
    imu_samples, imu_truth = _build_imu(profile, seed)
    environment_samples = _build_environment(profile, seed)
    gnss_samples, gnss_truth = _build_gnss(profile, seed)
    gas_samples, gas_truth = _build_gas(profile, seed)
    samples = tuple(
        ppg_samples + imu_samples + environment_samples + gnss_samples + gas_samples
    )
    ground_truth = tuple(ppg_truth + imu_truth + gnss_truth + gas_truth)
    return ScenarioRun(
        profile_id=profile["id"],
        profile_version=profile["version"],
        seed=seed,
        duration_seconds=profile["duration_seconds"],
        sensor_roles=tuple(profile["sensor_roles"]),
        samples=samples,
        ground_truth=ground_truth,
        evidence_scope=profile["evidence_scope"],
        activation_allowed=profile["activation_allowed"],
    )
