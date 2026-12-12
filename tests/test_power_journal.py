"""Host verification for power-fail-safe firmware journal and recovery."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIRMWARE_MANIFEST = ROOT / "firmware" / "Cargo.toml"


class PowerJournalFirmwareTests(unittest.TestCase):
    def test_power_journal_rust_unit_suite(self):
        """Format and execute the no_std firmware journal fault-injection tests."""
        subprocess.run(
            [
                "cargo",
                "fmt",
                "--manifest-path",
                str(FIRMWARE_MANIFEST),
                "--",
                "--check",
            ],
            cwd=ROOT,
            check=True,
            timeout=60,
        )
        subprocess.run(
            [
                "cargo",
                "test",
                "--manifest-path",
                str(FIRMWARE_MANIFEST),
                "--locked",
            ],
            cwd=ROOT,
            check=True,
            timeout=180,
        )


if __name__ == "__main__":
    unittest.main()
