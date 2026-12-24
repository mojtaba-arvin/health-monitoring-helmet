import importlib.util
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import m1_eval_gate as gate
from tools.task_graph import load_plan

BUILDER_PATH = gate.ROOT / "evidence/runs/m1-eval/build_evidence.py"
SPEC = importlib.util.spec_from_file_location("m1_eval_evidence_builder", BUILDER_PATH)
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


class M1EvaluationGateTests(unittest.TestCase):
    def test_m1_eval_registry_registers_only_the_deterministic_command(self):
        data = json.loads(gate.REGISTRY.read_text(encoding="utf-8"))
        self.assertEqual(data, {
            "schema_version": 1,
            "experiments": {
                "m1-baseline": {
                    "command": ["just", "check"],
                    "validation_level": "implementation-verification",
                }
            },
        })
        schema = json.loads((gate.ROOT / "eval/experiments/registry.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)
        self.assertEqual(schema["properties"]["experiments"]["type"], "object")
        self.assertEqual(gate.validate_registry(gate.REGISTRY, gate.PROTOCOL_ID), ["just", "check"])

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
        self.assertNotIn("\npush:", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertIn("permissions: {}", workflow)
        self.assertIn("contents: read", workflow)
        self.assertIn("contents: write", workflow)
        self.assertIn("pull-requests: write", workflow)
        self.assertNotIn("issues: write", workflow)
        self.assertNotIn("id-token: write", workflow)
        self.assertNotIn("owner-approved", workflow.lower())
        self.assertIn("persist-credentials: false", workflow)
        self.assertIn("github.ref == 'refs/heads/main'", workflow)
        self.assertIn("timeout-minutes: 60", workflow)
        self.assertIn("python:3.11.18-bookworm@sha256:", workflow)
        self.assertIn("6aeece6993e902708983b209d04c0d1dbb14ebb405ddb87def578d41f920f56d", workflow)
        self.assertIn("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", workflow)
        self.assertIn("actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9", workflow)
        self.assertIn("actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333", workflow)

    def test_m1_eval_workflow_passes_dispatch_inputs_without_shell_interpolation(self):
        workflow = (gate.ROOT / ".github/workflows/m1-evaluation.yml").read_text(encoding="utf-8")
        run_section = workflow.split("      - name: Verify fail-closed M1 prerequisites", 1)[1]
        run_section = run_section.split("      - name:", 1)[0]
        self.assertIn("EXPERIMENT_ID: ${{ inputs.experiment_id }}", run_section)
        self.assertIn("REQUESTED_SCOPE: ${{ inputs.scope }}", run_section)
        self.assertIn('--experiment-id "$EXPERIMENT_ID"', run_section)
        self.assertIn('--scope "$REQUESTED_SCOPE"', run_section)
        self.assertNotIn('" ${{ inputs.', run_section)

    def test_m1_eval_workflow_runs_only_the_registered_verification_command(self):
        workflow = (gate.ROOT / ".github/workflows/m1-evaluation.yml").read_text(encoding="utf-8")
        run_section = workflow.split("      - name: Run the one registered deterministic verification command", 1)[1]
        run_section = run_section.split("      - name:", 1)[0]
        self.assertIn("just check", run_section)
        self.assertEqual(run_section.count("just check"), 1)
        self.assertNotIn("cargo test", run_section)
        self.assertNotIn("unittest", run_section)

    def test_m1_eval_workflow_uploads_only_sanitized_evidence_outputs(self):
        workflow = (gate.ROOT / ".github/workflows/m1-evaluation.yml").read_text(encoding="utf-8")
        self.assertIn("actions/upload-artifact@", workflow)
        self.assertIn("actions/download-artifact@", workflow)
        self.assertIn("retention-days: 30", workflow)
        for forbidden in ("Cargo.lock", "target/", ".env", "release create"):
            self.assertNotIn(forbidden, workflow)
        self.assertIn("manifest.json", workflow)
        self.assertIn("report.json", workflow)
        self.assertIn("test-inventory.json", workflow)
        upload_section = workflow.split("      - name: Upload sanitized manifest", 1)[1].split("      - name:", 1)[0]
        self.assertNotIn("m1-just-check.log", upload_section)
        self.assertNotIn("Cargo.lock", upload_section)
        self.assertIn("--label evidence-required", workflow)
        self.assertIn("git push --set-upstream origin", workflow)
        self.assertNotIn("git push origin main", workflow)

    def test_m1_eval_evidence_parser_reports_replay_and_fault_injection_tests(self):
        log = "\n".join([
            "test sim::replay::seeded_replay ... ok",
            "test_seeded_simulation_replay (tests.test_simulator.SimulatorTests.test_seeded_simulation_replay) ... ok",
            "test_sensor_fault_injection (tests.test_simulator.SimulatorTests.test_sensor_fault_injection) ... ok",
            "test_other_contract (tests.test_contracts.ContractTests.test_other_contract) ... FAIL",
        ])
        inventory = BUILDER.parse_inventory(log)
        self.assertEqual(len(inventory), 4)
        self.assertEqual([item["status"] for item in inventory], ["passed", "passed", "passed", "failed"])
        self.assertIn("test_seeded_simulation_replay", [item["name"].split(".")[-1] for item in inventory])
        self.assertIn("test_sensor_fault_injection", [item["name"].split(".")[-1] for item in inventory])

    def test_m1_eval_inventory_parser_preserves_python_failures_and_skips(self):
        log = "\n".join([
            "test_transport_error (tests.test_transport.TransportTests.test_transport_error) ... ERROR",
            "test_hardware_only_case (tests.test_hardware.HardwareTests.test_hardware_only_case) ... skipped 'requires physical hardware'",
        ])
        inventory = BUILDER.parse_inventory(log)
        self.assertEqual(
            [(item["suite"], item["status"]) for item in inventory],
            [("python", "failed"), ("python", "skipped")],
        )

    def test_m1_eval_report_scope_excludes_unsubstantiated_performance_metrics(self):
        self.assertIn("Do not claim detector sensitivity", gate.SCOPE)
        self.assertIn("false-alarm rates", gate.SCOPE)
        self.assertIn("Do not claim", gate.SCOPE)
        self.assertNotIn("event sensitivity", gate.SCOPE.lower())

    def test_m1_eval_protocol_does_not_require_signature_or_external_timestamp(self):
        protocol = (gate.ROOT / "evidence/protocols/m1-baseline.md").read_text(encoding="utf-8").lower()
        self.assertIn("cryptographic signature", protocol)
        self.assertIn("not prerequisites", protocol)
        self.assertIn("external timestamp", protocol)
        self.assertIn("just check", protocol)

    def test_m1_eval_guard_is_in_plan_and_t4_depends_on_it(self):
        plan = load_plan(gate.ROOT / "docs/plan/plan.yaml")
        tasks = {item["id"]: item for item in plan["tasks"]}
        self.assertIn("M1-EVAL-GUARD", tasks["M1-EVAL"]["depends_on"])
        self.assertEqual(tasks["M1-EVAL-GUARD"]["issue"], 255)
        self.assertEqual(tasks["M1-EVAL-GUARD"]["status"], "verified")
        self.assertEqual(tasks["M1-EVAL-GUARD"]["completed_by_pr"], 154)
        self.assertEqual(tasks["M1-APPROVAL"]["status"], "verified")
        self.assertEqual(tasks["M1-APPROVAL"]["completed_by_pr"], 154)
        self.assertEqual(tasks["M1-EVAL"]["status"], "verified")
        self.assertEqual(tasks["M1-EVAL"]["completed_by_pr"], 296)
        self.assertFalse(tasks["M1-EVAL"]["human_gate"])
        self.assertIn("evidence/runs/m1-eval/", tasks["M1-EVAL"]["paths"])


if __name__ == "__main__":
    unittest.main()
