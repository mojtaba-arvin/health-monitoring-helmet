from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "crates" / "helmet-transport" / "Cargo.toml"


class TransportProviderTests(unittest.TestCase):
    def run_cargo(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        self.assertIsNotNone(shutil.which("cargo"), "Rust/Cargo must be available in CI")
        result = subprocess.run(
            ["cargo", *arguments],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=180,
        )
        if result.returncode != 0:
            self.fail(
                f"Cargo command failed ({result.returncode}): {' '.join(arguments)}"
                f"\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )
        return result

    def test_rust_contract_and_simulators_pass_offline_locked_suite(self) -> None:
        self.run_cargo("fmt", "--check", "--manifest-path", str(MANIFEST))
        self.run_cargo("fetch", "--locked", "--manifest-path", str(MANIFEST))
        self.run_cargo(
            "test",
            "--all-targets",
            "--offline",
            "--locked",
            "--manifest-path",
            str(MANIFEST),
        )

    def test_ble_wifi_lte_lora_scenarios_replay_and_remain_simulation_only(self) -> None:
        self.run_cargo("fetch", "--locked", "--manifest-path", str(MANIFEST))
        arguments = (
            "run",
            "--quiet",
            "--offline",
            "--locked",
            "--manifest-path",
            str(MANIFEST),
            "--example",
            "transport_matrix",
            "--",
            "20261222",
        )
        first = self.run_cargo(*arguments).stdout
        second = self.run_cargo(*arguments).stdout

        self.assertEqual(first, second)
        rows = [line.split("|") for line in first.splitlines() if line.strip()]
        self.assertEqual({row[0] for row in rows}, {"ble", "wifi", "lte", "lora"})
        self.assertEqual(len(rows), 4)
        for row in rows:
            self.assertEqual(len(row), 8)
            self.assertTrue(0 <= int(row[2]) <= 100)
            self.assertGreaterEqual(int(row[3]), 0)
            self.assertGreater(int(row[4]), 0)
            self.assertGreater(int(row[5]), 0)
            self.assertEqual(row[6], "1")
            self.assertEqual(row[7], "SOFTWARE_SIMULATION_ONLY")
        self.assertNotIn("PHYSICAL", first.upper())
        self.assertNotIn("MEASURED", first.upper())
        self.assertNotIn("CLINICAL", first.upper())


if __name__ == "__main__":
    unittest.main()
