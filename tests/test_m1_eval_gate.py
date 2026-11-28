import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from datetime import datetime, timezone

from tools import m1_eval_gate as gate


class M1EvaluationGateTests(unittest.TestCase):
    def test_m1_eval_registry_is_empty_and_schema_valid(self):
        data = json.loads(gate.REGISTRY.read_text(encoding="utf-8"))
        self.assertEqual(data, {"schema_version": 1, "experiments": {}})
        schema = json.loads((gate.ROOT / "eval/experiments/registry.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)
        self.assertEqual(schema["properties"]["experiments"]["type"], "object")

    def test_m1_eval_preflight_rejects_missing_signed_protocol(self):
        failure = __import__("subprocess").CompletedProcess([], 1, "", "unsigned tag")
        with patch.object(gate, "PROTOCOL", Path(__file__)), \
             patch.object(gate.subprocess, "run", return_value=failure):
            with self.assertRaisesRegex(gate.GateError, "signed protocol"):
                gate.preflight(gate.PROTOCOL_ID, gate.APPROVAL_SCOPE, "a" * 40)

    def test_m1_eval_preflight_rejects_missing_or_invalid_ots_proof(self):
        failure = __import__("subprocess").CompletedProcess([], 1, "", "proof is missing")
        with patch.object(gate, "PROTOCOL", Path(__file__)), \
             patch.object(gate.subprocess, "run", return_value=failure):
            with self.assertRaisesRegex(gate.GateError, "OpenTimestamps"):
                gate.preflight(gate.PROTOCOL_ID, gate.APPROVAL_SCOPE, "a" * 40)

    def test_m1_eval_preflight_requires_exact_owner_attestation(self):
        now = datetime.now(timezone.utc).isoformat()
        fields = {
            "task_id": gate.TASK_ID, "issue": str(gate.ISSUE), "decision": "approve",
            "scope": gate.APPROVAL_SCOPE, "source_sha": "a" * 40,
            "protocol_sha256": "b" * 64, "source": "ChatGPT conversation",
            "recorded_by": "ChatGPT agent", "approved_at": now,
        }
        body = gate.APPROVAL_MARKER + "\n" + "\n".join(f"{k}: {v}" for k, v in fields.items())
        owner_comment = {"user": {"login": gate.OWNER}, "body": body, "created_at": now}
        other_comment = {"user": {"login": "someone-else"}, "body": body, "created_at": now}
        self.assertTrue(gate.has_exact_approval([owner_comment], source_sha="a" * 40, protocol_sha256="b" * 64))
        self.assertFalse(gate.has_exact_approval([other_comment], source_sha="a" * 40, protocol_sha256="b" * 64))
        self.assertFalse(gate.has_exact_approval([owner_comment], source_sha="c" * 40, protocol_sha256="b" * 64))
        reject = dict(owner_comment, body=body.replace("decision: approve", "decision: reject"))
        self.assertFalse(gate.has_exact_approval([owner_comment, reject], source_sha="a" * 40, protocol_sha256="b" * 64))
        same_second_reject = dict(reject, created_at=now)
        self.assertFalse(gate.has_exact_approval([owner_comment, same_second_reject], source_sha="a" * 40, protocol_sha256="b" * 64))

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
        self.assertIn("issues: read", workflow)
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
        self.assertIn("no detector sensitivity", gate.APPROVAL_SCOPE)
        self.assertIn("false-alarm rate", gate.APPROVAL_SCOPE)
        self.assertIn("no detector", gate.APPROVAL_SCOPE)
        self.assertNotIn("event sensitivity", gate.APPROVAL_SCOPE.lower())

    def test_m1_eval_guard_is_in_plan_and_t4_depends_on_it(self):
        plan = json.loads((gate.ROOT / "docs/plan/plan.yaml").read_text(encoding="utf-8"))
        tasks = {item["id"]: item for item in plan["tasks"]}
        self.assertIn("M1-EVAL-GUARD", tasks["M1-EVAL"]["depends_on"])
        self.assertEqual(tasks["M1-EVAL-GUARD"]["issue"], 135)
        self.assertTrue(tasks["M1-EVAL"]["human_gate"])


if __name__ == "__main__":
    unittest.main()
