from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from sim.physiology.imu import FallPhase, FallTrajectoryConfig, MotionState
from sim.signals.imu_motion import ImuMotionConfig, generate_imu_motion
from sim.signals.model import ImuSample, InputStatus

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "sensor-imu-icm42686"
MANIFEST = EXAMPLE / "Cargo.toml"
FIXTURE = EXAMPLE / "fixtures" / "stage1-fall-v1.json"
SOURCE = EXAMPLE / "src" / "main.rs"


def stage1_config() -> ImuMotionConfig:
    return ImuMotionConfig(
        seed=20261225,
        frame_count=6,
        timestamp_step_us=10_000,
        motion_state=MotionState.FALL,
        scenario_version=1,
        configuration_id=42,
        acceleration_noise_stddev_counts=0.0,
        angular_rate_noise_stddev_counts=0.0,
        fall_trajectory=FallTrajectoryConfig(
            freefall_start_sequence=1,
            freefall_end_sequence=3,
            impact_end_sequence=4,
        ),
    )


def run_cargo(*arguments: str) -> subprocess.CompletedProcess[str]:
    if shutil.which("cargo") is None:
        raise AssertionError("Rust/Cargo must be installed in CI")
    environment = os.environ.copy()
    environment["CARGO_TARGET_DIR"] = str(ROOT / "target")
    return subprocess.run(
        ["cargo", *arguments],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


class Icm42686ExampleTests(unittest.TestCase):
    def test_motion_scenario_uses_stage1_simulator_and_independent_truth(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        result = generate_imu_motion(stage1_config())
        self.assertEqual(result.evidence_scope, "SOFTWARE_SIMULATION_ONLY")
        self.assertEqual(fixture["evidence_scope"], result.evidence_scope)

        samples = []
        truth = []
        for frame in result.frames:
            sample = frame.estimator_input.sample
            self.assertIsInstance(sample, ImuSample)
            self.assertEqual(sample.metadata.status, InputStatus.VALID)
            self.assertFalse(hasattr(sample, "ground_truth"))
            self.assertFalse(hasattr(frame.estimator_input, "ground_truth"))
            self.assertFalse(hasattr(frame.estimator_input, "fall_detected"))
            samples.append(
                {
                    "sequence": sample.metadata.sequence,
                    "timestamp_us": sample.metadata.timestamp_us,
                    "status": sample.metadata.status.value,
                    "acceleration_counts": list(sample.acceleration_counts),
                    "angular_rate_counts": list(sample.angular_rate_counts),
                    "configuration_id": sample.configuration_id,
                }
            )
            expected = frame.ground_truth
            truth.append(
                {
                    "sequence": expected.sequence,
                    "timestamp_us": expected.timestamp_us,
                    "seed": expected.seed,
                    "scenario_version": expected.scenario_version,
                    "motion_state": expected.motion_state.value,
                    "fall_phase": expected.fall_phase.value,
                }
            )

        self.assertEqual(fixture["samples"], samples)
        self.assertEqual(fixture["ground_truth"], truth)
        self.assertEqual(
            [item["fall_phase"] for item in truth],
            [
                FallPhase.PRE_EVENT.value,
                FallPhase.FREEFALL.value,
                FallPhase.FREEFALL.value,
                FallPhase.IMPACT.value,
                FallPhase.STILLNESS.value,
                FallPhase.STILLNESS.value,
            ],
        )
        self.assertTrue(all(item["motion_state"] == MotionState.FALL.value for item in truth))
        self.assertFalse(hasattr(result, "detector_output"))

    def test_rust_fifo_fixture_matches_stage1_estimator_input_only(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        source = SOURCE.read_text(encoding="utf-8")
        pattern = re.compile(
            r"Stage1RawSample\s*\{\s*sequence:\s*([\d_]+),\s*"
            r"timestamp_us:\s*([\d_]+),\s*"
            r"acceleration_counts:\s*\[([-\d_,\s]+)\],\s*"
            r"angular_rate_counts:\s*\[([-\d_,\s]+)\],\s*"
            r"configuration_id:\s*([\d_]+),\s*\}",
            re.MULTILINE,
        )

        def number(value: str) -> int:
            return int(value.replace("_", ""))

        def vector(value: str) -> list[int]:
            return [number(part.strip()) for part in value.split(",")]

        rust_samples = [
            {
                "sequence": number(match.group(1)),
                "timestamp_us": number(match.group(2)),
                "acceleration_counts": vector(match.group(3)),
                "angular_rate_counts": vector(match.group(4)),
                "configuration_id": number(match.group(5)),
            }
            for match in pattern.finditer(source)
        ]
        expected = [
            {
                key: sample[key]
                for key in (
                    "sequence",
                    "timestamp_us",
                    "acceleration_counts",
                    "angular_rate_counts",
                    "configuration_id",
                )
            }
            for sample in fixture["samples"]
        ]
        self.assertEqual(len(rust_samples), 6)
        self.assertEqual(rust_samples, expected)
        self.assertIn("ground_truth_consumed_by_driver=false", source)
        self.assertNotIn("ground_truth:", source)

    def test_spi_configuration_is_profile_bound_and_validated(self):
        source = SOURCE.read_text(encoding="utf-8")
        for expected in (
            "test_spi_configuration_is_profile_bound_and_validated",
            "SPI_PROFILE_CONFIG",
            "Icm42686SpiTransport::new",
            "ICM42686_MAX_SPI_FREQUENCY_HZ",
            "SpiMode::Mode0",
            "chip_select_active_low: true",
            "DriverFault::InvalidSpiConfiguration",
            "DriverFault::InvalidBounds",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

    def test_fifo_burst_limits_are_enforced(self):
        source = SOURCE.read_text(encoding="utf-8")
        for expected in (
            "test_fifo_burst_limits_are_enforced",
            "ICM42686_FIFO_PACKET_BYTES",
            "DriverFault::TransferTooLarge",
            "fifo_watermark_bytes",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

    def test_example_does_not_promote_synthetic_motion_to_physical_or_safety_evidence(self):
        manifest = MANIFEST.read_text(encoding="utf-8")
        lock = (EXAMPLE / "Cargo.lock").read_text(encoding="utf-8")
        readme = (EXAMPLE / "README.md").read_text(encoding="utf-8").lower()
        self.assertIn('rust-version = "1.88.0"', manifest)
        self.assertIn('helmet-drivers-imu-icm42686 = { path = "../../crates/helmet-drivers-imu-icm42686" }', manifest)
        self.assertIn('name = "helmet-drivers-imu-icm42686"', lock)
        for expected in (
            "software_simulation_only",
            "physical_imu=unverified",
            "fall_detection=not_evaluated",
            "ground_truth labels",
            "does not estimate orientation",
            "no physical sensor",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, readme)

        tested = run_cargo(
            "test",
            "--manifest-path",
            str(MANIFEST),
            "--locked",
            "--offline",
            "--quiet",
        )
        self.assertEqual(
            tested.returncode,
            0,
            msg=f"cargo test failed:\n{tested.stdout}\n{tested.stderr}",
        )

        command = (
            "run",
            "--manifest-path",
            str(MANIFEST),
            "--locked",
            "--offline",
            "--quiet",
        )
        first = run_cargo(*command)
        second = run_cargo(*command)
        self.assertEqual(first.returncode, 0, msg=first.stderr)
        self.assertEqual(second.returncode, 0, msg=second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        for expected in (
            "sensor=ICM-42686-P",
            "transport=SPI",
            "spi_profile=host-sim-mode0-1mhz",
            "configuration_id=42",
            "accel_full_scale_g=16",
            "gyro_full_scale_dps_x100=200000",
            "odr_millihz=100000",
            "fifo_packet_bytes=16",
            "fifo_burst_limit_bytes=16",
            "motion_scenario=stage1-fall-v1",
            "ground_truth_consumed_by_driver=false",
            "sample_count=6",
            "evidence_scope=SOFTWARE_SIMULATION_ONLY",
            "physical_imu=UNVERIFIED",
            "fall_detection=NOT_EVALUATED",
            "sample_0_accel_counts=[0, 0, 16000]",
            "sample_1_accel_counts=[0, 0, 800]",
            "sample_3_accel_counts=[0, 0, 24000]",
            "sample_3_gyro_counts=[0, 0, 12000]",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, first.stdout)


if __name__ == "__main__":
    unittest.main()
