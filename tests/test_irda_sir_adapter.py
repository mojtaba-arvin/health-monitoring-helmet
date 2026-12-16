from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADAPTER_MANIFEST = ROOT / "crates" / "helmet-transport-irda-sir" / "Cargo.toml"
FIRMWARE_MANIFEST = ROOT / "firmware" / "Cargo.toml"
ADAPTER_SOURCE = ROOT / "crates" / "helmet-transport-irda-sir" / "src" / "lib.rs"
ENGINE_SOURCE = ROOT / "firmware" / "irda_sir" / "mod.rs"


class IrdaSirAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        commands = [
            [
                "cargo", "fmt", "--manifest-path", str(ADAPTER_MANIFEST),
                "--all", "--", "--check",
            ],
            [
                "cargo", "clippy", "--manifest-path", str(ADAPTER_MANIFEST),
                "--all-targets", "--locked", "--offline", "--", "-D", "warnings",
            ],
            [
                "cargo", "test", "--manifest-path", str(ADAPTER_MANIFEST),
                "--locked", "--offline",
            ],
            # Prefetch the pinned lockfile before the offline embedded-target check.
            [
                "cargo", "+1.88.0", "fetch", "--manifest-path", str(ADAPTER_MANIFEST),
                "--locked",
            ],
            [
                "cargo", "+1.88.0", "check", "--manifest-path", str(ADAPTER_MANIFEST),
                "--target", "thumbv8m.main-none-eabihf", "--locked", "--offline",
            ],
            # Keep formatting enforcement scoped to the firmware module owned by this task.
            # The full firmware tests and embedded-target check still validate integration.
            [
                "rustfmt", "--edition", "2021", "--check", str(ENGINE_SOURCE),
            ],
            [
                "cargo", "test", "--manifest-path", str(FIRMWARE_MANIFEST),
                "--locked", "--offline",
            ],
            # Firmware has its own lockfile; prefetch it independently.
            [
                "cargo", "+1.88.0", "fetch", "--manifest-path", str(FIRMWARE_MANIFEST),
                "--locked",
            ],
            [
                "cargo", "+1.88.0", "check", "--manifest-path", str(FIRMWARE_MANIFEST),
                "--target", "thumbv8m.main-none-eabihf", "--locked", "--offline",
            ],
        ]
        output = []
        cls.failure = None
        for command in commands:
            result = subprocess.run(
                command,
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
                timeout=300,
            )
            output.append(
                "$ " + " ".join(command) + "\n" + result.stdout + "\n" + result.stderr
            )
            if result.returncode:
                cls.failure = result.returncode
                break
        cls.output = "\n".join(output)

    def _assert_cargo_checks_passed(self):
        self.assertIsNone(
            self.failure,
            msg=f"IrDA SIR adapter Rust checks failed:\n{self.output}",
        )

    def test_irda_adapter_timing_and_fault_contract(self):
        self._assert_cargo_checks_passed()
        self.assertIn("adapter_schedules_complete_tx_in_hardware", self.output)
        self.assertIn("receive_pulses_are_aligned_to_the_profile_frame_origin", self.output)
        self.assertIn("malformed_edges_and_suspend_discard_partial_receive_state", self.output)
        self.assertIn("controller_capture_overrun_faults_and_aborts_partial_frame", self.output)
        self.assertIn("frame_timeout_discards_partial_receive_state", self.output)

    def test_irda_requires_profile_declared_timer(self):
        self._assert_cargo_checks_passed()
        self.assertIn("timer_frequency_must_match_the_selected_timing_profile", self.output)
        self.assertIn("selected_device_must_declare_the_exact_timer_route", self.output)
        self.assertIn("TimerCapture", ADAPTER_SOURCE.read_text())
        self.assertIn("TimerOutput", ADAPTER_SOURCE.read_text())
        self.assertIn("GpioOutput", ADAPTER_SOURCE.read_text())

    def test_irda_simulator_is_not_physical_support(self):
        self._assert_cargo_checks_passed()
        self.assertIn("ProfileDeclaredSoftwareOnly", ADAPTER_SOURCE.read_text())
        self.assertIn("physical optical support is unverified", ADAPTER_SOURCE.read_text())

    def test_irda_reuses_existing_pulse_engine_without_duplicate_codec(self):
        self._assert_cargo_checks_passed()
        engine = ENGINE_SOURCE.read_text()
        normalized = " ".join(engine.split())
        self.assertIn("helmet_transport_irda_sir::SirPulseEngine for IrdaSirAdapter", normalized)
        self.assertIn("encode_byte(byte, frame_offset_ticks, timing, output)", engine)


if __name__ == "__main__":
    unittest.main()
