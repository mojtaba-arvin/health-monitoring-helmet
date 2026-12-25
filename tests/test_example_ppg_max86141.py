from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "sensor-ppg-max86141"
MANIFEST = EXAMPLE / "Cargo.toml"
FIXTURE = EXAMPLE / "fixtures" / "max86141-host-sim-v1.json"
README = EXAMPLE / "README.md"
SOURCE = EXAMPLE / "src" / "main.rs"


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


class Max86141PpgExampleTests(unittest.TestCase):
    def test_example_readme_has_configuration_and_interface_diagram(self):
        readme = README.read_text(encoding="utf-8").lower()
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.assertIn("flowchart lr", readme)
        for expected in (
            "max86141 / rev. 5, 2023-08-24",
            "spi mode 0",
            "1 mhz",
            "cs1",
            "386 bytes",
            "fifo word / capacity",
            "configuration id",
            "led sequence registers",
            "led current registers",
            "mock and fault fixtures",
            "software_simulation_only",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, readme)
        self.assertEqual(fixture["evidence_scope"], "SOFTWARE_SIMULATION_ONLY")
        self.assertEqual(fixture["spi_profile"]["max_transfer_bytes"], 386)
        self.assertEqual(fixture["optical_config"]["configuration_id"], 42)
        self.assertEqual(fixture["optical_config"]["led_current_registers"], [0, 0, 0])

    def test_example_has_mock_register_and_fault_fixtures(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        source = SOURCE.read_text(encoding="utf-8")
        expected_faults = {
            "part_id_mismatch": "PartIdMismatch",
            "reset_timeout": "ResetTimeout",
            "fifo_overflow": "FifoOverflow",
            "unsupported_tag": "UnsupportedTag",
            "transport_timeout": "TransportTimeout",
        }
        actual_faults = {
            item["name"]: item["expected_fault"]
            for item in fixture["fault_fixtures"]
        }
        self.assertEqual(actual_faults, expected_faults)

        for expected in (
            "test_example_has_mock_register_and_fault_fixtures",
            "REG_PART_ID",
            "REG_REVISION_ID",
            "REG_FIFO_OVERFLOW_COUNTER",
            "fail_next_transfer",
            "reset_self_clears",
            "DriverFault::PartIdMismatch",
            "DriverFault::ResetTimeout",
            "DriverFault::FifoOverflow",
            "DriverFault::UnsupportedTag",
            "DriverFault::TransportTimeout",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

        fifo_const = re.search(
            r"const FIFO_WORDS: \[u32; 3\] = \[(.*?)\];", source, re.DOTALL
        )
        self.assertIsNotNone(fifo_const)
        encoded_words = [
            (int(tag), int(raw.replace("_", ""), 16))
            for tag, raw in re.findall(
                r"fifo_word\((\d+),\s*0x([0-9a-fA-F_]+)\)", fifo_const.group(1)
            )
        ]
        expected_words = [
            (item["tag"], item["raw_count"]) for item in fixture["fifo_words"]
        ]
        self.assertEqual(encoded_words, expected_words)

    def test_example_uses_raw_fifo_and_quality_status_contract(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("PpgPort", source)
        self.assertIn("PpgSample", source)
        self.assertIn("raw_count", source)
        self.assertIn("InputStatus::Saturated", source)
        self.assertIn("SampleRead::Sample", source)
        self.assertEqual(
            [item["status"] for item in fixture["fifo_words"]],
            ["Valid", "Valid", "Saturated"],
        )
        self.assertEqual(
            [(item["channel_id"], item["led_slot_id"]) for item in fixture["fifo_words"]],
            [(1, 1), (2, 1), (1, 2)],
        )

    def test_example_never_claims_physiological_accuracy(self):
        readme = README.read_text(encoding="utf-8").lower()
        for expected in (
            "physiological_accuracy=not_claimed",
            "heart_rate_bpm",
            "not_derived",
            "spo2_percent",
            "no calibration",
            "no human-subject evidence",
            "software_simulation_only",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, readme)
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("physiological_accuracy=NOT_CLAIMED", source)
        self.assertIn("heart_rate_bpm=NOT_DERIVED", source)
        self.assertIn("spo2_percent=NOT_DERIVED", source)
        executed = run_cargo(
            "run",
            "--manifest-path",
            str(MANIFEST),
            "--locked",
            "--offline",
            "--quiet",
        )
        self.assertEqual(executed.returncode, 0, msg=executed.stderr)
        self.assertIn("heart_rate_bpm=NOT_DERIVED", executed.stdout)
        self.assertIn("spo2_percent=NOT_DERIVED", executed.stdout)
        self.assertNotIn("heart_rate_bpm=72", executed.stdout)
        self.assertNotIn("spo2_percent=98", executed.stdout)

    def test_example_builds_for_supported_targets_without_sensor(self):
        manifest = MANIFEST.read_text(encoding="utf-8")
        lock = (EXAMPLE / "Cargo.lock").read_text(encoding="utf-8")
        self.assertIn('rust-version = "1.88.0"', manifest)
        self.assertIn('name = "helmet-drivers-ppg-max86141"', lock)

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
            "sensor=MAX86141",
            "datasheet_revision=MAX86141 Rev. 5, 2023-08-24",
            "part_id=0x25",
            "transport=SPI",
            "spi_profile=host-sim-mode0-1mhz",
            "configuration_id=42",
            "fifo_word_bytes=3",
            "max_fifo_words=128",
            "max_fifo_transfer_bytes=386",
            "sample_count=3",
            "evidence_scope=SOFTWARE_SIMULATION_ONLY",
            "physical_ppg=UNVERIFIED",
            "physiological_accuracy=NOT_CLAIMED",
            "heart_rate_bpm=NOT_DERIVED",
            "spo2_percent=NOT_DERIVED",
            "sample_0_channel_id=1",
            "sample_0_led_slot_id=1",
            "sample_0_raw_count=74565",
            "sample_0_status=Valid",
            "sample_1_channel_id=2",
            "sample_1_raw_count=344865",
            "sample_2_channel_id=1",
            "sample_2_led_slot_id=2",
            "sample_2_raw_count=524287",
            "sample_2_status=Saturated",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, first.stdout)


if __name__ == "__main__":
    unittest.main()
