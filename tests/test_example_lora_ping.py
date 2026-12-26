from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "lora-sx1262-ping"
MANIFEST = EXAMPLE / "Cargo.toml"


class LoraPingExampleTests(unittest.TestCase):
    def run_cargo(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        self.assertIsNotNone(shutil.which("cargo"), "Rust/Cargo must be installed in CI")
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

    def test_lora_ping_builds_without_radio_hardware(self):
        manifest = MANIFEST.read_text(encoding="utf-8")
        self.assertIn('rust-version = "1.88.0"', manifest)
        self.assertIn('helmet-bsp-stm32wl55jc = { path = "../../crates/helmet-bsp-stm32wl55jc" }', manifest)
        self.assertIn('helmet-transport = { path = "../../crates/helmet-transport" }', manifest)

        tested = self.run_cargo(
            "test",
            "--manifest-path",
            str(MANIFEST),
            "--quiet",
        )
        self.assertEqual(
            tested.returncode,
            0,
            msg=f"cargo test failed:\n{tested.stdout}\n{tested.stderr}",
        )

        command = ("run", "--manifest-path", str(MANIFEST), "--quiet")
        first = self.run_cargo(*command)
        second = self.run_cargo(*command)
        self.assertEqual(first.returncode, 0, msg=first.stderr)
        self.assertEqual(second.returncode, 0, msg=second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        for expected in (
            "board_profile=stm32wl55jc-compile-only",
            "board_physical_status=UNVERIFIED",
            "transport=lora",
            "pong=PONG:demo-001",
            "latency_ms=42",
            "loss=packet_lost",
            "reconnect_attempts=1",
            "region=LAB-TEST-REGION",
            "duty_cycle_permille=100",
            "rf_range=UNVERIFIED",
            "evidence_scope=SOFTWARE_SIMULATION_ONLY",
            "activation_allowed=false",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, first.stdout)

    def test_lora_payload_and_profile_limits_are_enforced(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "test_lora_payload_and_profile_limits_are_enforced",
            "ProfileError::PayloadTooLarge",
            "ProfileError::AirtimeTooLong",
            "ProfileError::DutyCycleExceeded",
            "RadioOperationError::FrameTooLarge",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

    def test_virtual_radio_models_loss_delay_and_reconnect_deterministically(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "test_virtual_radio_models_loss_delay_and_reconnect_deterministically",
            "TransportError::PacketLost",
            "TransportError::ReconnectExhausted",
            "estimated_latency_ms",
            "reconnect_success_permille",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

    def test_duty_cycle_and_region_constraints_are_profile_inputs_not_guessed(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
        self.assertIn("region_id: String", source)
        self.assertIn("duty_cycle_permille: u16", source)
        self.assertIn("test_duty_cycle_and_region_constraints_are_profile_inputs_not_guessed", source)
        self.assertIn("LAB-TEST-REGION", readme)
        self.assertIn("not an EU868, US915, or other regulatory allowance", readme)
        self.assertNotIn("Region::Eu868", source)
        self.assertNotIn("Region::Us915", source)

    def test_example_marks_rf_range_unverified(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
        self.assertIn("rf_range_m: None", source)
        self.assertIn("test_example_marks_rf_range_unverified", source)
        self.assertIn("rf_range=UNVERIFIED", source)
        self.assertIn("rf_range=UNVERIFIED", readme)

    def test_example_uses_project_owned_interfaces_without_physical_io(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "SubGhzRadio",
            "LoRaConfig",
            "VirtualSx1262",
            "TransportProvider",
            "TransportKind::Lora",
            "SimulatedTransport",
            "validate_compile_profile",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)
        for forbidden in ("spidev", "TcpStream", "serialport", "embedded_hal::spi"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
