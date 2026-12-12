"""Bind roadmap acceptance identifiers to executed Rust IrDA SIR unit tests."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "firmware" / "Cargo.toml"


class IrdaSirFirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run(
            ["cargo", "test", "--manifest-path", str(MANIFEST), "--locked"],
            cwd=ROOT,
            check=True,
            timeout=180,
            capture_output=True,
            text=True,
        )
        cls.rust_output = result.stdout + result.stderr

    def assert_rust_test_passed(self, name):
        self.assertIn(f"irda_sir::tests::{name} ... ok", self.rust_output)

    def test_sir_tx_tick_schedule_is_deterministic_and_bounded(self):
        self.assert_rust_test_passed("sir_tx_tick_schedule_is_deterministic_and_bounded")

    def test_sir_rx_decode_accepts_declared_jitter_and_rejects_invalid_edges(self):
        self.assert_rust_test_passed("sir_rx_decode_accepts_declared_jitter_and_rejects_invalid_edges")

    def test_sir_capture_and_frame_buffers_are_bounded_and_fail_closed(self):
        self.assert_rust_test_passed("sir_capture_and_frame_buffers_are_bounded_and_fail_closed")

    def test_sir_timeout_reset_echo_and_resynchronization_are_deterministic(self):
        self.assert_rust_test_passed("sir_timeout_reset_echo_and_resynchronization_are_deterministic")

    def test_sir_handoff_emits_only_complete_protocol_frames(self):
        self.assert_rust_test_passed("sir_handoff_emits_only_complete_protocol_frames")


if __name__ == "__main__":
    unittest.main()
