from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from sim.physiology.imu import FallPhase, FallTrajectoryConfig, MotionState, MotionStateSegment
from sim.signals.imu_motion import ImuFaultInjection, ImuMotionConfig, generate_imu_motion
from sim.signals.model import InputStatus
from sim.signals.ppg_waveform import PpgChannelFault, PpgWaveformConfig, generate_ppg_waveform

RUNNER_MANIFEST = ROOT / "eval" / "signal-simulation" / "Cargo.toml"


def _enum_value(value: Any) -> str:
    return str(getattr(value, "value", value)).lower()


def _channel_value(channel: Any) -> tuple[int, str]:
    sample = channel.sample
    if sample is None:
        status = channel.unavailable_status
        return 0, _enum_value(status)
    return int(sample.raw_count), _enum_value(sample.metadata.status)


def _build_scenarios(seed: int) -> tuple[list[tuple[str, Any]], list[tuple[str, Any]]]:
    ppg_scenarios = [
        (
            "ppg-60",
            generate_ppg_waveform(
                PpgWaveformConfig(
                    seed=seed,
                    frame_count=1200,
                    sampling_rate_hz=100,
                    pulse_rate_bpm=60.0,
                    configuration_id=86141,
                    red_channel_id=1,
                    infrared_channel_id=2,
                    red_led_slot_id=1,
                    infrared_led_slot_id=2,
                    thermal_noise_stddev_counts=0.0,
                )
            ),
        ),
        (
            "ppg-90",
            generate_ppg_waveform(
                PpgWaveformConfig(
                    seed=seed + 1,
                    frame_count=1200,
                    sampling_rate_hz=100,
                    pulse_rate_bpm=90.0,
                    configuration_id=86141,
                    red_channel_id=1,
                    infrared_channel_id=2,
                    red_led_slot_id=1,
                    infrared_led_slot_id=2,
                    thermal_noise_stddev_counts=0.0,
                )
            ),
        ),
        (
            "ppg-low-quality",
            generate_ppg_waveform(
                PpgWaveformConfig(
                    seed=seed + 2,
                    frame_count=1200,
                    sampling_rate_hz=100,
                    pulse_rate_bpm=72.0,
                    configuration_id=86141,
                    red_channel_id=1,
                    infrared_channel_id=2,
                    red_led_slot_id=1,
                    infrared_led_slot_id=2,
                    thermal_noise_stddev_counts=0.0,
                    faults=(
                        PpgChannelFault(
                            channel="red",
                            sequence=200,
                            status=InputStatus.MISSING,
                        ),
                    ),
                )
            ),
        ),
    ]

    imu_scenarios = [
        (
            "imu-standing",
            generate_imu_motion(
                ImuMotionConfig(
                    seed=seed + 3,
                    frame_count=80,
                    timestamp_step_us=10_000,
                    configuration_id=9,
                    motion_state=MotionState.STANDING,
                )
            ),
        ),
        (
            "imu-fall",
            generate_imu_motion(
                ImuMotionConfig(
                    seed=seed + 4,
                    frame_count=80,
                    timestamp_step_us=10_000,
                    configuration_id=9,
                    motion_state=MotionState.FALL,
                    state_segments=(
                        MotionStateSegment(
                            start_sequence=0,
                            end_sequence=80,
                            state=MotionState.FALL,
                        ),
                    ),
                    fall_trajectory=FallTrajectoryConfig(
                        freefall_start_sequence=30,
                        freefall_end_sequence=35,
                        impact_end_sequence=40,
                    ),
                )
            ),
        ),
        (
            "imu-missing",
            generate_imu_motion(
                ImuMotionConfig(
                    seed=seed + 5,
                    frame_count=80,
                    timestamp_step_us=10_000,
                    configuration_id=9,
                    motion_state=MotionState.STANDING,
                    faults=(
                        ImuFaultInjection(
                            sequence=15,
                            status=InputStatus.MISSING,
                        ),
                    ),
                )
            ),
        ),
    ]
    return ppg_scenarios, imu_scenarios


def _build_payload(
    ppg_scenarios: list[tuple[str, Any]],
    imu_scenarios: list[tuple[str, Any]],
) -> str:
    lines: list[str] = []
    for scenario_id, result in ppg_scenarios:
        for frame in result.frames:
            estimator_input = frame.estimator_input
            red_raw, red_status = _channel_value(estimator_input.red)
            infrared_raw, infrared_status = _channel_value(estimator_input.infrared)
            lines.append(
                "|".join(
                    (
                        "P",
                        scenario_id,
                        str(estimator_input.sequence),
                        str(estimator_input.timestamp_us),
                        str(red_raw),
                        red_status,
                        str(infrared_raw),
                        infrared_status,
                    )
                )
            )

    for scenario_id, result in imu_scenarios:
        for frame_index, frame in enumerate(result.frames):
            estimator_input = frame.estimator_input
            sample = estimator_input.sample
            if sample is None:
                acceleration = (0, 0, 0)
                angular_rate = (0, 0, 0)
                status = _enum_value(estimator_input.unavailable_status)
            else:
                acceleration = tuple(int(value) for value in sample.acceleration_counts)
                angular_rate = tuple(int(value) for value in sample.angular_rate_counts)
                status = _enum_value(sample.metadata.status)
            lines.append(
                "|".join(
                    (
                        "I",
                        scenario_id,
                        # ChannelRead carries sample/status only; preserve the frame timeline even when the sample is missing.
                        str(frame_index),
                        str(frame_index * result.timestamp_step_us),
                        *(str(value) for value in acceleration),
                        *(str(value) for value in angular_rate),
                        status,
                    )
                )
            )
    return "\n".join(lines) + "\n"


def _run_rust(payload: str) -> tuple[dict[str, list[str]], dict[str, dict[str, str]], dict[str, list[dict[str, Any]]]]:
    completed = subprocess.run(
        [
            "cargo",
            "run",
            "--quiet",
            "--manifest-path",
            str(RUNNER_MANIFEST),
            "--offline",
            "--locked",
        ],
        cwd=ROOT,
        input=payload,
        text=True,
        capture_output=True,
        check=False,
        timeout=120,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "signal evaluation runner failed\n"
            f"stdout:\n{completed.stdout}\n"
            f"stderr:\n{completed.stderr}"
        )

    versions: dict[str, list[str]] = {}
    ppg_results: dict[str, dict[str, str]] = {}
    imu_results: dict[str, list[dict[str, Any]]] = {}
    for line in completed.stdout.splitlines():
        fields = line.split("|")
        if fields[0] == "V":
            versions[fields[1]] = fields[2:]
        elif fields[0] == "R":
            if len(fields) != 13:
                raise RuntimeError(f"invalid PPG result record: {line}")
            ppg_results[fields[1]] = {
                "red_quality": fields[2],
                "red_invalid_samples": fields[3],
                "red_missing_samples": fields[4],
                "infrared_quality": fields[5],
                "infrared_invalid_samples": fields[6],
                "infrared_missing_samples": fields[7],
                "heart_rate_status": fields[8],
                "heart_rate_millibpm": fields[9],
                "heart_rate_confidence": fields[10],
                "heart_rate_interval_count": fields[11],
                "spo2_status": fields[12],
            }
        elif fields[0] == "M":
            if len(fields) != 6:
                raise RuntimeError(f"invalid IMU result record: {line}")
            imu_results.setdefault(fields[1], []).append(
                {
                    "sequence": int(fields[2]),
                    "motion_status": fields[3],
                    "fall_state": fields[4],
                    "candidate_event": fields[5] == "true",
                }
            )
        else:
            raise RuntimeError(f"unknown runner output record: {line}")
    return versions, ppg_results, imu_results


def evaluate(seed: int = 20261222) -> dict[str, Any]:
    ppg_scenarios, imu_scenarios = _build_scenarios(seed)
    payload = _build_payload(ppg_scenarios, imu_scenarios)
    versions, ppg_results, imu_results = _run_rust(payload)

    truth_rates = {
        scenario_id: float(result.frames[0].latent_truth.pulse_rate_bpm)
        for scenario_id, result in ppg_scenarios
        if scenario_id in {"ppg-60", "ppg-90"}
    }
    heart_rate_errors: list[float] = []
    for scenario_id, truth_rate in truth_rates.items():
        result = ppg_results[scenario_id]
        if result["heart_rate_status"] == "available":
            estimate = int(result["heart_rate_millibpm"]) / 1000.0
            heart_rate_errors.append(abs(estimate - truth_rate))

    clean_scenario_count = len(truth_rates)
    heart_rate_coverage = (
        len(heart_rate_errors) / clean_scenario_count if clean_scenario_count else 0.0
    )
    heart_rate_mae = (
        sum(heart_rate_errors) / len(heart_rate_errors) if heart_rate_errors else None
    )
    heart_rate_rmse = (
        math.sqrt(sum(error * error for error in heart_rate_errors) / len(heart_rate_errors))
        if heart_rate_errors
        else None
    )

    low_quality = ppg_results["ppg-low-quality"]
    quality_rejection_count = int(
        low_quality["red_quality"] != "Good"
        and low_quality["heart_rate_status"] != "available"
    )
    spo2_numeric_estimates = sum(
        1 for result in ppg_results.values() if result["spo2_status"] == "available"
    )
    spo2_missing_calibration_count = sum(
        1 for result in ppg_results.values()
        if "MissingCalibrationContext" in result["spo2_status"]
    )

    imu_by_id = {scenario_id: result for scenario_id, result in imu_scenarios}
    all_imu_rows = [row for rows in imu_results.values() for row in rows]
    motion_unavailable_samples = sum(
        1 for row in all_imu_rows if "Unavailable" in row["motion_status"]
    )
    motion_valid_samples = sum(
        1 for row in all_imu_rows if row["motion_status"] == "Valid"
    )
    predicted_events = [
        (scenario_id, row["sequence"])
        for scenario_id, rows in imu_results.items()
        for row in rows
        if row["candidate_event"]
    ]
    fall_truth_sequences = {
        frame_index
        for frame_index, frame in enumerate(imu_by_id["imu-fall"].frames)
        if frame.ground_truth.fall_phase == FallPhase.IMPACT
    }
    true_positives = sum(
        1
        for scenario_id, sequence in predicted_events
        if scenario_id == "imu-fall" and sequence in fall_truth_sequences
    )
    false_positives = len(predicted_events) - true_positives
    false_negatives = int(bool(fall_truth_sequences) and true_positives == 0)
    precision = (
        true_positives / (true_positives + false_positives)
        if true_positives + false_positives
        else 0.0
    )
    recall = (
        true_positives / (true_positives + false_negatives)
        if true_positives + false_negatives
        else 0.0
    )
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )

    ratio_statuses = sorted(
        {
            str(getattr(result.ratio_target.verification_status, "value", result.ratio_target.verification_status)).upper()
            for _, result in ppg_scenarios
        }
    )
    config_description = {
        "ppg": {
            "sampling_rate_hz": 100,
            "frame_count": 1200,
            "pulse_rates_bpm": [60.0, 90.0, 72.0],
            "configuration_id": 86141,
            "quality_config_id": 5,
            "heart_rate_algorithm_id": 31,
            "heart_rate_algorithm_version": 1,
            "fault": "one missing red-channel sample in ppg-low-quality",
        },
        "imu": {
            "frame_count": 80,
            "timestamp_step_us": 10000,
            "configuration_id": 9,
            "fall_freefall_start": 30,
            "fall_freefall_end": 35,
            "fall_impact_end": 40,
            "fall_candidate_config_version": 1,
            "fault": "one missing sample in imu-missing",
        },
    }
    configuration_sha256 = hashlib.sha256(
        json.dumps(config_description, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    ppg_scenario_reports = []
    for scenario_id, result in ppg_scenarios:
        outcome = ppg_results[scenario_id]
        ppg_scenario_reports.append(
            {
                "scenario_id": scenario_id,
                "seed": result.seed,
                "truth_pulse_rate_bpm": (
                    float(result.frames[0].latent_truth.pulse_rate_bpm)
                    if scenario_id in truth_rates or scenario_id == "ppg-low-quality"
                    else None
                ),
                **outcome,
            }
        )

    imu_scenario_reports = []
    for scenario_id, result in imu_scenarios:
        rows = imu_results[scenario_id]
        imu_scenario_reports.append(
            {
                "scenario_id": scenario_id,
                "seed": result.seed,
                "scenario_version": result.scenario_version,
                "sample_count": len(rows),
                "candidate_event_sequences": [
                    row["sequence"] for row in rows if row["candidate_event"]
                ],
                "unavailable_sample_count": sum(
                    1 for row in rows if "Unavailable" in row["motion_status"]
                ),
                "ground_truth_impact_sequences": [
                    frame_index
                    for frame_index, frame in enumerate(result.frames)
                    if frame.ground_truth.fall_phase == FallPhase.IMPACT
                ],
            }
        )

    return {
        "schema_version": 1,
        "seed": seed,
        "evidence_scope": "SOFTWARE_SIMULATION_ONLY",
        "clinical_validation": False,
        "truth_separation": {
            "estimator_inputs_exclude_latent_truth": True,
            "truth_used_only_for_scoring": True,
        },
        "simulator_versions": {
            "ppg_generator": ppg_scenarios[0][1].generator_version,
            "imu_scenario": imu_scenarios[0][1].scenario_version,
        },
        "algorithm_versions": versions,
        "input_sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        "configuration_sha256": configuration_sha256,
        "metrics": {
            "heart_rate_mae_bpm": round(heart_rate_mae, 6) if heart_rate_mae is not None else None,
            "heart_rate_rmse_bpm": round(heart_rate_rmse, 6) if heart_rate_rmse is not None else None,
            "heart_rate_coverage": round(heart_rate_coverage, 6),
            "quality_rejection_count": quality_rejection_count,
            "spo2_numeric_estimates": spo2_numeric_estimates,
            "spo2_missing_calibration_count": spo2_missing_calibration_count,
            "motion_valid_samples": motion_valid_samples,
            "motion_unavailable_samples": motion_unavailable_samples,
            "fall_candidate_event_count": len(predicted_events),
            "fall_truth_event_count": int(bool(fall_truth_sequences)),
            "fall_candidate_precision": round(precision, 6),
            "fall_candidate_recall": round(recall, 6),
            "fall_candidate_f1": round(f1, 6),
        },
        "spo2": {
            "numeric_estimates": spo2_numeric_estimates,
            "unavailable_statuses": sorted({result["spo2_status"] for result in ppg_results.values()}),
            "synthetic_ratio_target_statuses": ratio_statuses,
        },
        "scenarios": {
            "ppg": ppg_scenario_reports,
            "imu": imu_scenario_reports,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run seeded signal-pipeline software evaluation.")
    parser.add_argument("--seed", type=int, default=20261222)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.seed), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
