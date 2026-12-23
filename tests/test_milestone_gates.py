import importlib.util
import json
import unittest
from pathlib import Path

from tools.task_graph import load_plan
from unittest.mock import patch

PLAN_PATH = Path(__file__).resolve().parents[1] / "docs" / "plan" / "plan.yaml"
GATES_PATH = Path(__file__).resolve().parents[1] / "tools" / "gates.py"
GATES_SPEC = importlib.util.spec_from_file_location("helmet_gates", GATES_PATH)
GATES = importlib.util.module_from_spec(GATES_SPEC)
GATES_SPEC.loader.exec_module(GATES)


def tasks():
    return {task["id"]: task for task in load_plan(PLAN_PATH)["tasks"]}


class MilestoneAcceptanceTests(unittest.TestCase):
    def test_m0_entry_gate_check(self):
        self.assertIn("M0-RECIPES", tasks()["M0-ENTRY"]["depends_on"])

    def test_m0_closeout_gate_dependencies_match_owner_decisions(self):
        deps = set(tasks()["M0-CLOSEOUT"]["depends_on"])
        self.assertEqual(deps, {"M0-ENTRY", "M0-BOOTSTRAP", "M0-ONBOARDING"})

    def test_m0_bootstrap_readback_recorded(self):
        status = (PLAN_PATH.parents[1] / "STATUS.md").read_text(encoding="utf-8")
        self.assertIn("Owner live readback confirmed", status)

    def test_onboarding_protocol_is_read_only_and_checkout_optional(self):
        protocol = (PLAN_PATH.parents[1] / "spec" / "ONBOARDING-TEST.md").read_text(encoding="utf-8")
        self.assertIn("authenticated **read-only** access", protocol)
        self.assertIn("local clone", protocol)
        self.assertIn("local checkout is optional, never a prerequisite", protocol)
        self.assertIn("UNVERIFIED — access prerequisite not met", protocol)
        acceptance = tasks()["M0-ONBOARDING"]["acceptance"]
        self.assertEqual(acceptance, [
            "test_onboarding_protocol_is_read_only_and_checkout_optional",
            "test_m0_onboarding_waits_for_seeded_plan_and_bootstrap",
        ])
        self.assertNotIn("test_independent_onboarding_report", acceptance)
        self.assertIn("def test_onboarding_protocol_is_read_only_and_checkout_optional(", Path(__file__).read_text(encoding="utf-8"))

    def test_m0_onboarding_waits_for_seeded_plan_and_bootstrap(self):
        self.assertEqual(set(tasks()["M0-ONBOARDING"]["depends_on"]), {"M0-PLAN", "M0-BOOTSTRAP"})

    def test_m1_entry_gate_check(self):
        self.assertIn("M0-CLOSEOUT", tasks()["M1-ENTRY"]["depends_on"])

    def test_m1_acceptance_reconciliation(self):
        deps = set(tasks()["M1-GATE"]["depends_on"])
        self.assertTrue({"M1-CORE", "M1-HAL", "M1-SIM", "M1-PY", "M1-EVAL", "M1-ALERT-FSM"} <= deps)

    def test_evidence_merge_closes_m1_then_m2_entry_through_gate_tool(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "m1-m2-gate-acceptance.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_run:", workflow)
        self.assertNotIn("workflow_dispatch:", workflow)
        self.assertIn("issues: write", workflow)
        self.assertEqual(workflow.count("GH_TOKEN: ${{ github.token }}"), 5)
        self.assertIn("Authorized merge gate", workflow)
        self.assertIn("startsWith(github.event.workflow_run.head_branch, 'evidence/m1-eval-')", workflow)
        self.assertIn("if [[ \"$state\" == \"OPEN\" ]]; then", workflow)
        self.assertIn("gh api \"repos/$GITHUB_REPOSITORY/issues/64\" -X PATCH -f state=closed -f state_reason=completed", workflow)
        self.assertLess(workflow.index("issues/64"), workflow.index("python3 tools/gates.py --repo \"$GITHUB_REPOSITORY\" --task M1-GATE --close"))
        self.assertIn("python3 tools/gates.py --repo \"$GITHUB_REPOSITORY\" --task M1-GATE --close", workflow)
        self.assertIn("needs: [gate-m1]", workflow)
        self.assertIn("python3 tools/gates.py --repo \"$GITHUB_REPOSITORY\" --task M2-ENTRY --close", workflow)

    def test_m2_gate_workflow_only_accepts_gate_evidence_branch(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "m1-m2-gate-acceptance.yml").read_text(encoding="utf-8")
        self.assertIn("startsWith(github.event.workflow_run.head_branch, 'evidence/m2-gate-')", workflow)
        self.assertNotIn("startsWith(github.event.workflow_run.head_branch, 'evidence/m2-')", workflow)

    def test_m2_entry_gate_check(self):
        self.assertIn("M1-GATE", tasks()["M2-ENTRY"]["depends_on"])

    def test_m2_acceptance_reconciliation(self):
        deps = set(tasks()["M2-GATE"]["depends_on"])
        self.assertTrue({"M2-PROTO", "M2-FIRMWARE", "M2-GATE-AUTOMATION"} <= deps)

    def test_m2_gate_acceptance_workflow(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "m1-m2-gate-acceptance.yml").read_text(encoding="utf-8")
        self.assertIn("gate-m2:", workflow)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", workflow)
        self.assertIn("startsWith(github.event.workflow_run.head_branch, 'evidence/m2-gate-')", workflow)
        self.assertIn('python3 tools/gates.py --repo "$GITHUB_REPOSITORY" --task M2-GATE --close', workflow)
        self.assertIn("M2-GATE-AUTOMATION", tasks()["M2-GATE"]["depends_on"])

    def test_m3_entry_closes_only_after_m2_gate_acceptance(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "m1-m2-gate-acceptance.yml").read_text(encoding="utf-8")
        self.assertIn("gate-m3-entry:", workflow)
        self.assertIn("needs: [gate-m2]", workflow)
        self.assertNotIn("--task M3-GATE --close", workflow)
        self.assertIn("if: needs.gate-m2.result == 'success'", workflow)
        self.assertIn('python3 tools/gates.py --repo "$GITHUB_REPOSITORY" --task M3-ENTRY --close', workflow)

    def test_tier2_workflow_exposes_gateway_run_correlation(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci-tier2.yml").read_text(encoding="utf-8")
        self.assertIn("gateway_request_id:", workflow)
        self.assertIn("inputs.gateway_request_id", workflow)
        self.assertIn("[gateway_request_id=${{ inputs.gateway_request_id }}]", workflow)
        self.assertIn("Optional Gateway request ID used to correlate the dispatched run", workflow)
        self.assertIn("run-name:", workflow)
        self.assertIn("GATEWAY_REQUEST_ID:", workflow)
        self.assertIn("Gateway request ID:", workflow)

    def test_m3_entry_gate_check(self):
        self.assertIn("M2-GATE", tasks()["M3-ENTRY"]["depends_on"])

    def test_m3_acceptance_reconciliation(self):
        deps = set(tasks()["M3-GATE"]["depends_on"])
        self.assertTrue({"M3-GATEWAY", "M3-DASHBOARD", "M3-E2E"} <= deps)

    def test_m4_entry_gate_check(self):
        self.assertIn("M3-GATE", tasks()["M4-ENTRY"]["depends_on"])

    def test_m4_acceptance_reconciliation(self):
        dependencies = set(tasks()["M4-GATE"]["depends_on"])
        self.assertTrue({"M4-HIL", "M4-POWER-HIL", "M4-IRDA-SIR-HIL"} <= dependencies)
        for task_id in ("M4-POWER-HIL", "M4-IRDA-SIR-HIL"):
            self.assertIn("M4-HIL", tasks()[task_id]["depends_on"])
            self.assertTrue(tasks()[task_id]["evidence_required"])
        self.assertIn("M4-GATE", tasks()["M5-ENTRY"]["depends_on"])

    def test_m5_entry_gate_check(self):
        self.assertIn("M4-GATE", tasks()["M5-ENTRY"]["depends_on"])

    def test_m5_acceptance_reconciliation(self):
        self.assertIn("M5-PAPER", tasks()["M5-GATE"]["depends_on"])


class IdempotentGateClosureTests(unittest.TestCase):
    def test_already_closed_gate_is_left_unchanged(self):
        issue = {"number": 12, "state": "closed"}
        with patch.object(GATES, "gh") as gh:
            self.assertFalse(GATES.close_issue_if_open(issue, "owner/repo"))
        gh.assert_not_called()

    def test_open_gate_is_closed(self):
        issue = {"number": 12, "state": "open"}
        with patch.object(GATES, "gh") as gh:
            self.assertTrue(GATES.close_issue_if_open(issue, "owner/repo"))
        gh.assert_called_once_with([
            "issue", "close", "12", "--repo", "owner/repo", "--reason", "completed"
        ])

    def test_unknown_gate_state_fails_closed(self):
        issue = {"number": 12, "state": "unknown"}
        with patch.object(GATES, "gh") as gh:
            with self.assertRaisesRegex(GATES.GateError, "unsupported state"):
                GATES.close_issue_if_open(issue, "owner/repo")
        gh.assert_not_called()


if __name__ == "__main__":
    unittest.main()
