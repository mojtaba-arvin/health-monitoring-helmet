from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ACTIVE_POLICY_DOCS = (
    "AGENTS.md",
    "docs/spec/HUMAN-GATES.md",
    "docs/spec/AGENT-READINESS.md",
    "docs/spec/ACCEPTANCE.md",
    "docs/spec/ENGINEERING.md",
    "docs/spec/ENGINEERING-CONTRACT.md",
    "docs/spec/COVERAGE-MATRIX.md",
    "gateway/README.md",
)


class GovernancePolicyConsistencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.docs = {
            path: (ROOT / path).read_text(encoding="utf-8").lower()
            for path in ACTIVE_POLICY_DOCS
        }

    def test_active_docs_do_not_reintroduce_mechanical_owner_gates(self):
        stale_phrases = (
            "request a human decision",
            "all applicable human approvals",
            "merged only with explicit owner authorization",
            "human-approved retention",
            "retention/deletion policies require the relevant human approvals",
            "owner-attestation gate means human decision only",
            "sensitive owner decision in chatgpt only",
            "sensitive decisions are handled through explicit evidence-based decision in chatgpt",
            "the owner approves only genuinely sensitive scope boundaries",
        )
        for path, text in self.docs.items():
            for phrase in stale_phrases:
                with self.subTest(path=path, phrase=phrase):
                    self.assertNotIn(phrase, text)

    def test_canonical_policy_allows_evidence_backed_agent_decisions(self):
        agents = self.docs["AGENTS.md"]
        policy = self.docs["docs/spec/HUMAN-GATES.md"]
        adr = (ROOT / "docs/adr/0017-evidence-based-agent-decisions.md").read_text(
            encoding="utf-8"
        ).lower()
        readiness = self.docs["docs/spec/AGENT-READINESS.md"]
        self.assertIn("no routine or sensitive engineering decision requires a separate owner yes/no", agents)
        self.assertIn("does not use mechanical human gates", policy)
        self.assertIn("no mechanical owner gate", adr)
        self.assertIn("no separate owner yes/no", readiness)

    def test_external_authorizations_remain_explicit(self):
        policy = self.docs["docs/spec/HUMAN-GATES.md"]
        agents = self.docs["AGENTS.md"]
        for prerequisite in (
            "ethics-board",
            "participant consent",
            "lawful basis",
            "data-owner permission",
            "procurement/payment authorization",
            "physical access",
        ):
            with self.subTest(prerequisite=prerequisite):
                self.assertIn(prerequisite, policy)
        self.assertIn("ethics-board", agents)
        self.assertIn("privacy/legal", agents)
        self.assertIn("do not collect human data", agents)

    def test_agent_readiness_matches_current_contract_and_branch_lifecycle(self):
        readiness = self.docs["docs/spec/AGENT-READINESS.md"]
        contract = (ROOT / "AGENT-CONTRACT.md").read_text(encoding="utf-8").lower()
        lifecycle = (
            ROOT / "skills/branch-lifecycle-governance/SKILL.md"
        ).read_text(encoding="utf-8").lower()
        customization = (
            ROOT / "agent-customizations/skills/branch-lifecycle.md"
        ).read_text(encoding="utf-8").lower()
        self.assertIn("<type>/issue-<number>-<slug>", readiness)
        self.assertIn("never create new `agent/*` branches", readiness)
        self.assertIn("agent-customizations/skills/branch-lifecycle.md", readiness)
        self.assertIn("do not archive branch refs/tags", readiness)
        self.assertNotIn("create `agent/<issue>-<slug>`", readiness)
        self.assertIn("archived historical snapshot", readiness)
        self.assertIn("must not be updated for routine", readiness)
        self.assertIn("draft pr early", readiness)
        self.assertIn("mark it ready for review when the change set is coherent", readiness)
        self.assertIn("do not merge until exact-head ci and all required gates pass", readiness)
        self.assertIn("m0 foundation closeout is complete", readiness)
        self.assertNotIn("m0 foundation closeout remains the immediate bootstrap gate", readiness)
        self.assertIn("no repository-wide or per-agent numerical branch/pr capacity limit", contract)
        self.assertIn("never create agent/* branches", contract)
        self.assertIn("new branch format: <type>/issue-<number>-<slug>", lifecycle)
        self.assertIn("draft pr early", lifecycle)
        self.assertIn("do not archive branches", customization)
        self.assertIn("wanted but incomplete", customization)
        self.assertIn("unused, superseded, duplicate", customization)
        self.assertIn("never bulk-delete", customization)
        self.assertIn("no numerical branch or pr capacity limit", customization)
        plan = json.loads((ROOT / "docs/plan/plan.yaml").read_text(encoding="utf-8"))
        task = next(item for item in plan["tasks"] if item["id"] == "M4-AGENT-READINESS-RECONCILE")
        self.assertEqual(task["issue"], 557)
        self.assertIn("agent-customizations/skills/branch-lifecycle.md", task["paths"])

    def test_merge_remains_evidence_and_dependency_gated_not_owner_gated(self):
        readiness = self.docs["docs/spec/AGENT-READINESS.md"]
        contract = self.docs["docs/spec/ENGINEERING-CONTRACT.md"]
        self.assertIn("canonical merge gate", readiness)
        self.assertIn("exact-head ci", contract)
        self.assertIn("dependency closure", contract)
        self.assertIn("no owner yes/no", contract)
        self.assertIn("no owner-attestation or delegated-approval comment is required", self.docs["docs/spec/ENGINEERING.md"])


    def test_milestone_acceptance_authority_is_consistent(self):
        engineering = self.docs["docs/spec/ENGINEERING.md"]
        acceptance = self.docs["docs/spec/ACCEPTANCE.md"]
        adr = (
            ROOT / "docs/adr/0024-milestone-acceptance-and-evidence-authority.md"
        ).read_text(encoding="utf-8").lower()
        plan = json.loads(
            (ROOT / "docs/plan/plan.yaml").read_text(encoding="utf-8")
        )
        self.assertIn("not a second or hidden milestone gate", acceptance)
        self.assertIn("explicit gate task in", engineering)
        self.assertIn("m0 acceptance reconciliation is explicitly not an m0 exit gate", engineering)
        self.assertIn("m0 remains accepted and must not be reopened", adr)
        self.assertIn("remains an archived historical snapshot", adr)
        tasks = {task["id"]: task for task in plan["tasks"]}
        self.assertEqual(tasks["M0-CLOSEOUT"]["status"], "verified")
        self.assertEqual(tasks["M1-GATE"]["status"], "verified")
        self.assertEqual(tasks["M2-GATE"]["status"], "verified")
        self.assertEqual(tasks["M3-GATE"]["status"], "verified")

    def test_live_repository_governance_facts_are_not_stale(self):
        engineering = self.docs["docs/spec/ENGINEERING.md"]
        matrix = self.docs["docs/spec/COVERAGE-MATRIX.md"]
        self.assertNotIn("repository remains private", engineering)
        self.assertNotIn("private github free plan", matrix)
        self.assertIn("repository is public", engineering)
        self.assertIn("protection.enabled=false", engineering)
        self.assertIn("required_status_checks.enforcement_level=off", engineering)
        self.assertIn("rulesets are therefore unverified", engineering)
        self.assertIn("rulesets are unverified", matrix)
        self.assertIn("main-guard is detective only", matrix)
        self.assertIn("native github milestone objects m0–m3 still have `state=open`", matrix)
        self.assertIn("issues:read", matrix)
        self.assertIn("issues:write", matrix)

    def test_m1_evaluation_coverage_matches_indexed_evidence(self):
        index_path = ROOT / "evidence/index.jsonl"
        entries = [
            json.loads(line)
            for line in index_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        indexed = {entry["run_id"]: entry for entry in entries}
        first_id = 46863264729
        second_id = 47263788501
        self.assertEqual(indexed[first_id]["status"], "success")
        self.assertEqual(indexed[second_id]["status"], "success")
        first = json.loads(
            (ROOT / "evidence/runs/m1-eval/46863264729/manifest.json").read_text(
                encoding="utf-8"
            )
        )
        second = json.loads(
            (ROOT / "evidence/runs/m1-eval/47263788501/manifest.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(first["experiment"]["metrics"][0]["value"], 368)
        self.assertEqual(first["experiment"]["metrics"][1]["value"], 0)
        self.assertEqual(first["experiment"]["metrics"][2]["value"], 0)
        self.assertEqual(second["experiment"]["metrics"][0]["value"], 404)
        self.assertEqual(second["experiment"]["metrics"][1]["value"], 0)
        self.assertEqual(second["experiment"]["metrics"][2]["value"], 1)
        self.assertEqual(first["experiment"]["validation_level"], "implementation")
        self.assertEqual(second["experiment"]["validation_level"], "implementation")
        matrix = self.docs["docs/spec/COVERAGE-MATRIX.md"]
        self.assertIn(str(first_id), matrix)
        self.assertIn(str(second_id), matrix)
        self.assertNotIn("no m1 evaluation run", matrix)
        self.assertIn("t4 experiment #64 remains unrun", matrix)

    def test_m5_ethics_adr_path_is_unique(self):
        plan = json.loads(
            (ROOT / "docs/plan/plan.yaml").read_text(encoding="utf-8")
        )
        task = next(task for task in plan["tasks"] if task["id"] == "M5-ETHICS")
        expected = "docs/adr/0027-ethics-and-data-rights.md"
        self.assertEqual(task["paths"], [expected])
        adr_paths = {
            path.relative_to(ROOT).as_posix()
            for path in (ROOT / "docs/adr").glob("*.md")
        }
        self.assertIn("docs/adr/0011-irda-sir-controller.md", adr_paths)
        self.assertIn("docs/adr/0025-shared-plan-registry-paths.md", adr_paths)
        self.assertIn("docs/adr/0026-post-merge-main-guard.md", adr_paths)
        self.assertNotIn("docs/adr/0011-ethics-and-data-rights.md", adr_paths)
        self.assertNotIn("docs/adr/0025-ethics-and-data-rights.md", adr_paths)
        self.assertNotIn("docs/adr/0026-ethics-and-data-rights.md", adr_paths)
        self.assertIn(expected, adr_paths)
        adr_text = (ROOT / expected).read_text(encoding="utf-8")
        self.assertIn("PREPARATORY DRAFT", adr_text)
        self.assertIn("NOT_GRANTED", adr_text)
        self.assertIn("PR #576", adr_text)
        self.assertIn("remains a PREPARATORY DRAFT", adr_text)
        tasks = {item["id"]: item for item in plan["tasks"]}
        self.assertIn("M5-DATA-FLOW-PREP", tasks["M5-ETHICS"]["depends_on"])
        self.assertIn("M5-PRIVACY-MATRIX-PREP", tasks["M5-ETHICS"]["depends_on"])

    def test_shared_registry_path_policy_is_documented_without_hardware_dependency(self):
        contract = (ROOT / "AGENT-CONTRACT.md").read_text(encoding="utf-8").lower()
        plan = json.loads(
            (ROOT / "docs/plan/plan.yaml").read_text(encoding="utf-8")
        )
        task = next(
            task for task in plan["tasks"] if task["id"] == "M4-GOVERNANCE-RECONCILE"
        )
        self.assertIn("shared registry paths", contract)
        self.assertIn("docs/plan/plan.yaml", contract)
        self.assertIn("tests/test_seed_plan.py", contract)
        self.assertNotIn("M4-POWER-HIL", task["depends_on"])
        self.assertNotIn("M4-HIL", task["depends_on"])
        self.assertIn("docs/plan/plan.yaml", task["paths"])
        self.assertIn("tests/test_seed_plan.py", task["paths"])

    def test_m4_software_acceptance_rows_have_merged_prs(self):
        plan = json.loads(
            (ROOT / "docs/plan/plan.yaml").read_text(encoding="utf-8")
        )
        tasks = {task["issue"]: task for task in plan["tasks"]}
        self.assertEqual(tasks[528]["status"], "verified")
        self.assertEqual(tasks[528]["completed_by_pr"], 532)
        self.assertEqual(tasks[529]["status"], "verified")
        self.assertEqual(tasks[529]["completed_by_pr"], 533)
        self.assertEqual(tasks[80]["status"], "planned")
        self.assertEqual(tasks[195]["status"], "planned")
        self.assertEqual(tasks[196]["status"], "planned")
        self.assertEqual(tasks[81]["status"], "planned")
        acceptance = self.docs["docs/spec/ACCEPTANCE.md"]
        self.assertIn("issue #528, pr #532", acceptance)
        self.assertIn("issue #529, pr #533", acceptance)


if __name__ == "__main__":
    unittest.main()
