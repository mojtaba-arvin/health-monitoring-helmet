import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tools.experiment import ExperimentError, protocol_tag, verify_protocol, verify_timestamp


class ExperimentGateTests(unittest.TestCase):
    def test_protocol_tag_is_versioned(self):
        self.assertEqual(protocol_tag("baseline-hr"), "protocol/baseline-hr-v1")

    def test_timestamp_proof_is_mandatory(self):
        with patch("tools.experiment.ROOT", Path("/tmp/helmet-test")):
            with self.assertRaisesRegex(ExperimentError, "proof is missing"):
                verify_timestamp("baseline-hr")

    def test_timestamp_proof_must_verify(self):
        root = Path("/tmp/helmet-test")
        with patch("tools.experiment.ROOT", root), \
             patch.object(Path, "is_file", return_value=True), \
             patch("tools.experiment.run", return_value=SimpleNamespace(returncode=1)):
            with self.assertRaisesRegex(ExperimentError, "verification failed"):
                verify_timestamp("baseline-hr")

    def test_verify_only_checks_protocol_without_running_t4(self):
        with patch("tools.experiment.verify_protocol", return_value="protocol/baseline-hr-v1"), \
             patch("sys.argv", ["experiment.py", "baseline-hr", "--verify-only"]), \
             patch.dict("os.environ", {}, clear=True):
            from tools.experiment import main
            self.assertEqual(main(), 0)

    def test_invalid_id_is_rejected(self):
        with self.assertRaises(ExperimentError):
            protocol_tag("../raw-data")


if __name__ == "__main__":
    unittest.main()
