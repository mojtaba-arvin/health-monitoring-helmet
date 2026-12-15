from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "crates" / "helmet-transport-ble" / "Cargo.toml"


class BleTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = subprocess.run(
            [
                "cargo",
                "test",
                "--manifest-path",
                str(MANIFEST),
                "--locked",
                "--offline",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=300,
        )

    def _assert_cargo_tests_passed(self):
        self.assertEqual(
            self.result.returncode,
            0,
            msg=f"BLE transport Rust tests failed:\n{self.result.stdout}\n{self.result.stderr}",
        )

    def test_ble_transport_fragmentation_and_reconnect(self):
        self._assert_cargo_tests_passed()
        self.assertIn("ble_transport_fragmentation_and_reconnect", self.result.stdout)

    def test_ble_profile_is_optional_and_authenticated(self):
        self._assert_cargo_tests_passed()
        self.assertIn("ble_profile_is_optional_and_authenticated", self.result.stdout)


if __name__ == "__main__":
    unittest.main()
