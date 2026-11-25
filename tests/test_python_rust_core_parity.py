import sys
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "crates" / "helmet-py" / "python"))

from helmet_py import Observation, validate_batch


class PythonRustCoreParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result = subprocess.run(
            ["cargo", "build", "-p", "helmet-py", "--locked"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Rust bridge build failed: {result.stderr}")

    def test_python_rust_core_parity(self):
        cases = [
            Observation(None, (1, 1), "valid"),
            Observation((1, 1), (2, 2), "valid"),
            Observation((1, 1), (2, 2), "stale"),
            Observation((1, 1), (2, 2), "missing"),
            Observation((1, 1), (2, 2), "invalid"),
            Observation((1, 1), (2, 2), "saturated"),
            Observation((2, 1), (1, 2), "valid"),
            Observation((1, 2), (2, 2), "valid"),
            Observation((1, 1), (2, 2), "transport_fault"),
            Observation((1, 1), (2, 2), "device_fault"),
            Observation((1, 1), (2, 2), "fifo_overrun"),
        ]
        expected = [
            None,
            None,
            "InputFault:Stale",
            "InputFault:Missing",
            "InputFault:Invalid",
            "InputFault:Saturated",
            "NonMonotonicTimestamp",
            "NonIncreasingSequence",
            "InputFault:TransportFault",
            "InputFault:DeviceFault",
            "InputFault:FifoOverrun",
        ]
        self.assertEqual(validate_batch(cases), expected)

    def test_batch_uses_one_rust_process_for_many_observations(self):
        cases = [
            Observation(None, (1, 1), "valid"),
            Observation((1, 1), (2, 2), "valid"),
        ]
        with patch("helmet_py._binary_path", return_value=Path("/tmp/helmet-py")):
            with patch(
                "helmet_py.subprocess.run",
                return_value=SimpleNamespace(returncode=0, stdout="0\n0\n", stderr=""),
            ) as run:
                self.assertEqual(validate_batch(cases), [None, None])
                run.assert_called_once()

    def test_unknown_status_is_rejected_before_crossing_boundary(self):
        with patch("helmet_py.subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "unknown input status"):
                validate_batch([Observation(None, (1, 1), "invented")])
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
