from __future__ import annotations

import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIRMWARE_MANIFEST = ROOT / "firmware" / "Cargo.toml"
ACQUISITION = ROOT / "firmware" / "src" / "acquisition" / "mod.rs"
TIMEBASE = ROOT / "crates" / "helmet-hal" / "src" / "timebase.rs"


class SensorAcquisitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.acquisition_source = ACQUISITION.read_text(encoding="utf-8")
        cls.timebase_source = TIMEBASE.read_text(encoding="utf-8")
        cls.format_result = subprocess.run(
            [
                "rustfmt",
                "--edition",
                "2021",
                "--check",
                "--config",
                "skip_children=true",
                str(ROOT / "firmware" / "src" / "acquisition" / "mod.rs"),
                str(ROOT / "firmware" / "tests" / "acquisition.rs"),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if cls.format_result.returncode != 0:
            raise AssertionError(
                "firmware rustfmt check failed\\n"
                + cls.format_result.stdout
                + cls.format_result.stderr
            )
        cls.result = subprocess.run(
            [
                "cargo",
                "test",
                "--manifest-path",
                str(FIRMWARE_MANIFEST),
                "--features",
                "nrf52840",
                "--all-targets",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        if cls.result.returncode != 0:
            raise AssertionError(
                "firmware acquisition tests failed\n"
                + cls.result.stdout
                + cls.result.stderr
            )

    def test_multi_instance_sensor_acquisition(self) -> None:
        self.assertEqual(self.format_result.returncode, 0)
        self.assertIn("test_multi_instance_sensor_acquisition ... ok", self.result.stdout)
        self.assertIn(
            "pub struct AcquisitionEngine<const SENSORS: usize, const QUEUE: usize>",
            self.acquisition_source,
        )
        self.assertIn("pub enum SensorRole", self.acquisition_source)
        self.assertIn("pub enum CompletionSource", self.acquisition_source)
        self.assertIn("pub enum AcquisitionSample", self.acquisition_source)

    def test_acquisition_timebase_and_overflow(self) -> None:
        self.assertIn("test_acquisition_timebase_and_overflow ... ok", self.result.stdout)
        self.assertIn("pub struct ClockDomain", self.timebase_source)
        self.assertIn("pub struct MonotonicTimebase", self.timebase_source)
        self.assertIn("TimebaseError::TimestampOverflow", self.timebase_source)
        self.assertIn("TimebaseError::InsufficientResolution", self.timebase_source)

    def test_queue_backpressure_missed_slots_and_shutdown_are_explicit(self) -> None:
        self.assertIn("queue_backpressure_is_explicit_and_retryable ... ok", self.result.stdout)
        self.assertIn("missed_slots_shutdown_and_recovery_are_observable ... ok", self.result.stdout)
        self.assertIn(
            "device_timestamp_regression_is_rejected_and_explicit_recovery_reanchors ... ok",
            self.result.stdout,
        )
        self.assertIn(
            "profile_schedule_validation_and_duplicate_instances_fail_closed ... ok",
            self.result.stdout,
        )
        self.assertIn(
            "scheduler_period_table_preserves_deadlines_without_catch_up_bursts ... ok",
            self.result.stdout,
        )
        self.assertIn(
            "simulator_device_faults_are_never_queued_as_valid_samples ... ok",
            self.result.stdout,
        )
        self.assertIn("pub fn mark_missed", self.acquisition_source)
        self.assertIn("pub fn shutdown", self.acquisition_source)
        self.assertIn("pub fn recover", self.acquisition_source)
        self.assertIn("pub fn queued", self.acquisition_source)

    def test_acquisition_is_fixed_capacity_and_does_not_invent_rates(self) -> None:
        self.assertNotIn("Vec<", self.acquisition_source)
        self.assertNotIn("Box<", self.acquisition_source)
        self.assertNotIn("unsafe", self.acquisition_source)
        self.assertIn("pub period_us: u64", self.acquisition_source)
        self.assertIn("pub configuration_id: u32", self.acquisition_source)


if __name__ == "__main__":
    unittest.main()
