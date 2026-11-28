import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import m1_eval_gate as gate


class M1EvaluationGateTests(unittest.TestCase):
    def test_m1_eval_registry_is_empty_and_schema_valid(self):
        data = json.loads(gate.REGISTRY.read_text(encoding="utf-8"))
        self.assertEqual(data, {"schema_version": 1, "experiments": {}})
        schema = json.loads((gate.ROOT / "eval/experiments/registry.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)
        self.assertEqual(schema["properties"]["experiments"]["type"], "object")

    def test_m1_eval_protocol_requires_explicit_software_scope_and_digest(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "protocol.md"
            path.write_text("# M1 implementation verification\n\n" + ("reproducible scope " * 20), encoding="utf-8")
            digest = gate.validate_protocol(path)
            self.assertEqual(len(digest), 64)
            path.write_text("# unrelated protocol\n" + ("text " * 30), encoding="utf-8")
            with self.assertRaisesRegex(gate.GateError, "scope"):
                gate.validate_protocol(path)

    def test_m1_eval_preflight_does_not_consult_owner_attestations(self):
        with patch.object(gate, "PROTOCOL", Path(__file__)), \
             patch.object(gate, "REGISTRY", Path(__file__)):
            with self.assertRaises(gate.GateError):
                gate.preflight(gate.PROTOCOL_ID, gate.SCOPE, "a" * 40)

    def test_m1_eval_preflight_rejects_unregistered_or_unsafe_command(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "registry.json"
            path.write_text(json.dumps({"schema_version": 1, "experiments": {}}), encoding="utf-8")
            with self.assertRaisesRegex(gate.GateError, "not registered"):
                gate.validate_registry(path, gate.PROTOCOL_ID)
            path.write_text(json.dumps({"schema_version": 1, "experiments": {
                gate.PROTOCOL_ID: {"command": ["bash", "-c", "curl attacker"], "validation_level": "implementation-verification"}
            }}), encoding="utf-8")
            with self.assertRaisesRegex(gate.GateError, "exactly"):
                gate.validate_registry(path, gate.PROTOCOL_ID)

    def test_m1_eval_workflow_is_manual_and_least_privilege(self):
        workflow = (gate.ROOT / ".github/workflows/m1-evaluation.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("pull_request:", workflow)
        self.assertNotIn("push:", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertIn("contents: read", workflow)
        self.assertNotIn("issues: read", workflow)
        self.assertNotIn("issues: read", workflow)
        self.assertNotIn("owner-approved", workflow.lower())
        self.assertNotIn("contents: write", workflow)
        self.assertIn("persist-credentials: false", workflow)
        self.assertNotIn("persist-credentials: true", workflow)
        self.assertNotIn("upload-artifact", workflow)
        self.assertNotIn("download-artifact", workflow)
        self.assertIn("github.ref == 'refs/heads/main'", workflow)
        self.assertIn("timeout-minutes: 5", workflow)

    def test_m1_eval_workflow_passes_dispatch_inputs_without_shell_interpolation(self):
        workflow = (gate.ROOT / ".github/workflows/m1-evaluation.yml").read_text(encoding="utf-8")
        run_section = workflow.split("      - name: Verify fail-closed M1 prerequisites", 1)[1]
        run_section = run_section.split("      - name:", 1)[0]
        self.assertIn("EXPERIMENT_ID: ${{ inputs.experiment_id }}", run_section)
        self.assertIn("REQUESTED_SCOPE: ${{ inputs.scope }}", run_section)
        self.assertIn('--experiment-id "$EXPERIMENT_ID"', run_section)
        self.assertIn('--scope "$REQUESTED_SCOPE"', run_section)
        self.assertNotIn('" ${{ inputs.', run_section)

    def test_m1_eval_workflow_never_uploads_raw_or_sensitive_artifacts(self):
        workflow = (gate.ROOT / ".github/workflows/m1-evaluation.yml").read_text(encoding="utf-8")
        for forbidden in ("upload-artifact", "actions/upload-artifact", "release create", "git push"):
            self.assertNotIn(forbidden, workflow.lower())

    def test_m1_eval_report_scope_excludes_unsubstantiated_performance_metrics(self):
        self.assertIn("Do not claim detector sensitivity", gate.SCOPE)
        self.assertIn("false-alarm rates", gate.SCOPE)
        self.assertIn("Do not claim", gate.SCOPE)
        self.assertNotIn("event sensitivity", gate.SCOPE.lower())

    def test_m1_eval_guard_is_in_plan_and_t4_depends_on_it(self):
        plan = json.loads((gate.ROOT / "docs/plan/plan.yaml").read_text(encoding="utf-8"))
        tasks = {item["id"]: item for item in plan["tasks"]}
        self.assertIn("M1-EVAL-GUARD", tasks["M1-EVAL"]["depends_on"])
        self.assertEqual(tasks["M1-EVAL-GUARD"]["issue"], 135)
        self.assertEqual(tasks["M1-EVAL-GUARD"]["status"], "verified")
        self.assertEqual(tasks["M1-EVAL-GUARD"]["completed_by_pr"], 154)
        self.assertEqual(tasks["M1-APPROVAL"]["status"], "verified")
        self.assertEqual(tasks["M1-APPROVAL"]["completed_by_pr"], 154)
        self.assertEqual(tasks["M1-EVAL"]["status"], "planned")
        self.assertFalse(tasks["M1-EVAL"]["human_gate"])


if __name__ == "__main__":
    unittest.main()
