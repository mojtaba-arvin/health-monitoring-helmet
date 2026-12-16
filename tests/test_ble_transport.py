from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "crates" / "helmet-transport-ble" / "Cargo.toml"


class BleTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        commands = [
            [
                "cargo",
                "fmt",
                "--manifest-path",
                str(MANIFEST),
                "--all",
                "--",
                "--check",
            ],
            [
                "cargo",
                "clippy",
                "--manifest-path",
                str(MANIFEST),
                "--all-targets",
                "--locked",
                "--offline",
                "--",
                "-D",
                "warnings",
            ],
            [
                "cargo",
                "test",
                "--manifest-path",
                str(MANIFEST),
                "--locked",
                "--offline",
            ],
            # Prefetch the exact embedded-target dependency set with the pinned
            # toolchain; subsequent cross-target checks remain strictly offline.
            [
                "cargo",
                "+1.88.0",
                "fetch",
                "--manifest-path",
                str(MANIFEST),
                "--target",
                "thumbv8m.main-none-eabihf",
                "--locked",
            ],
            [
                "cargo",
                "+1.88.0",
                "check",
                "--manifest-path",
                str(MANIFEST),
                "--target",
                "thumbv8m.main-none-eabihf",
                "--locked",
                "--offline",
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
            msg=f"BLE transport Rust checks failed:\n{self.output}",
        )

    def test_ble_transport_fragmentation_and_reconnect(self):
        self._assert_cargo_checks_passed()
        self.assertIn("ble_transport_fragmentation_and_reconnect", self.output)

    def test_ble_profile_is_optional_and_authenticated(self):
        self._assert_cargo_checks_passed()
        self.assertIn("ble_profile_is_optional_and_authenticated", self.output)


if __name__ == "__main__":
    unittest.main()
