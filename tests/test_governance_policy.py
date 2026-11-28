from __future__ import annotations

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
        self.assertIn("must not collect human data", agents)

    def test_merge_remains_evidence_and_dependency_gated_not_owner_gated(self):
        readiness = self.docs["docs/spec/AGENT-READINESS.md"]
        contract = self.docs["docs/spec/ENGINEERING-CONTRACT.md"]
        self.assertIn("canonical merge gate", readiness)
        self.assertIn("exact-head ci", contract)
        self.assertIn("dependency closure", contract)
        self.assertIn("no owner yes/no", contract)
        self.assertIn("no owner-attestation or delegated-approval comment is required", self.docs["docs/spec/ENGINEERING.md"])


if __name__ == "__main__":
    unittest.main()
