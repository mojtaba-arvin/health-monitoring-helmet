"""Host verification for the firmware-only IrDA SIR module."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


class IrdaSirFirmwareTests(unittest.TestCase):
    def test_irda_sir_rust_unit_suite(self):
        """Compile and execute the no_std firmware crate's host unit tests."""
        subprocess.run(
            [
                "cargo",
                "fmt",
                "--manifest-path",
                str(ROOT / "firmware" / "Cargo.toml"),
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
                str(ROOT / "firmware" / "Cargo.toml"),
                "--locked",
            ],
            cwd=ROOT,
            check=True,
            timeout=180,
        )


if __name__ == "__main__":
    unittest.main()
