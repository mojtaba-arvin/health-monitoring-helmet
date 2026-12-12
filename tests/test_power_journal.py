"""Bind roadmap acceptance identifiers to executed Rust power-journal tests."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "firmware" / "Cargo.toml"


class PowerJournalFirmwareTests(unittest.TestCase):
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
        self.assertIn(f"power::journal::tests::{name} ... ok", self.rust_output)

    def test_power_journal_preserves_last_committed_record_at_every_interruption_point(self):
        self.assert_rust_test_passed("power_journal_preserves_last_committed_record_at_every_interruption_point")

    def test_power_journal_rejects_torn_corrupt_and_unknown_records(self):
        self.assert_rust_test_passed("power_journal_rejects_torn_corrupt_and_unknown_records")

    def test_power_journal_sequence_ordering_and_exhaustion_fail_closed(self):
        self.assert_rust_test_passed("power_journal_sequence_ordering_and_exhaustion_fail_closed")

    def test_power_warning_blocks_persistent_writes_without_final_flush(self):
        self.assert_rust_test_passed("power_warning_blocks_persistent_writes_without_final_flush")

    def test_power_recovery_emits_interrupted_session_boundary(self):
        self.assert_rust_test_passed("power_recovery_emits_interrupted_session_boundary")


if __name__ == "__main__":
    unittest.main()
