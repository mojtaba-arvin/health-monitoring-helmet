from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "crates" / "helmet-transport" / "Cargo.toml"


class TransportFailoverTests(unittest.TestCase):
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

    def test_failover_controller_contract_and_deterministic_rust_tests(self) -> None:
        self.run_cargo("fmt", "--check", "--manifest-path", str(MANIFEST))
        self.run_cargo(
            "test",
            "--all-targets",
            "--offline",
            "--locked",
            "--manifest-path",
            str(MANIFEST),
            "failover::tests",
        )


if __name__ == "__main__":
    unittest.main()
