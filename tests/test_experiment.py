import json
import tempfile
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


    def test_protocol_tag_signature_check(self):
        root = Path("/tmp/helmet-protocol-test")
        successful = SimpleNamespace(returncode=0, stdout="", stderr="")
        with patch("tools.experiment.ROOT", root):
            with patch.object(Path, "is_file", side_effect=lambda path: path.name in {"m1-baseline.md", "m1-baseline.ots"}):
                with patch("tools.experiment.run", side_effect=[successful, successful, successful]) as run:
                    self.assertEqual(verify_protocol("m1-baseline"), "protocol/m1-baseline-v1")
                    self.assertEqual(
                        run.call_args_list[1].args[0],
                        ["git", "tag", "-v", "protocol/m1-baseline-v1"],
                    )
                    self.assertEqual(run.call_args_list[2].args[0][:2], ["ots", "verify"])

        with patch("tools.experiment.ROOT", root):
            with patch.object(Path, "is_file", side_effect=lambda path: path.name in {"m1-baseline.md", "m1-baseline.ots"}):
                with patch("tools.experiment.run", side_effect=[
                    successful,
                    SimpleNamespace(returncode=1, stdout="", stderr="bad signature"),
                ]):
                    with self.assertRaisesRegex(ExperimentError, "unsigned"):
                        verify_protocol("m1-baseline")

    def test_implementation_verification_uses_protocol_hash_without_signature_or_timestamp(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            protocol = root / "evidence/protocols/m1-baseline.md"
            protocol.parent.mkdir(parents=True)
            protocol.write_text("# M1 implementation verification\n" + ("scope " * 30), encoding="utf-8")
            registry = root / "eval/experiments/registry.json"
            registry.parent.mkdir(parents=True)
            registry.write_text(json.dumps({"schema_version": 1, "experiments": {
                "m1-baseline": {"command": ["just", "check"], "validation_level": "implementation-verification"}
            }}), encoding="utf-8")
            with patch("tools.experiment.ROOT", root):
                result = verify_protocol("m1-baseline")
            self.assertTrue(result.startswith("sha256:"))
            self.assertEqual(len(result), 7 + 64)
    def test_implementation_verification_cannot_run_outside_dedicated_workflow(self):
        with patch("tools.experiment.verify_protocol", return_value="sha256:" + "a" * 64), patch("sys.argv", ["experiment.py", "m1-baseline"]), patch.dict("os.environ", {"HELMET_EVIDENCE_WORKFLOW": "1"}), patch("tools.experiment.run") as run:
            from tools.experiment import main
            self.assertEqual(main(), 2)
            run.assert_not_called()
    def test_experiment_requires_protocol(self):
        with patch("tools.experiment.verify_protocol", side_effect=ExperimentError("protocol file is missing")):
            with patch("tools.experiment.run") as run:
                with patch("sys.argv", ["experiment.py", "m1-baseline"]):
                    from tools.experiment import main
                    self.assertEqual(main(), 2)
                    run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
