import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JUSTFILE = ROOT / "justfile"


class JustfileTests(unittest.TestCase):
    def setUp(self):
        self.text = JUSTFILE.read_text(encoding="utf-8")

    def test_just_plan_runs_idempotent_seeder(self):
        self.assertIn("plan:\n    python3 tools/seed-plan.py", self.text)
        self.assertIn("def upsert_issue", (ROOT / "tools" / "seed-plan.py").read_text(encoding="utf-8"))

    def test_just_next_returns_ready_set(self):
        self.assertIn("next:\n    python3 tools/orchestrate.py next --json", self.text)

    def test_just_sweep_uses_serialized_merge_gate(self):
        self.assertIn("sweep:\n    python3 tools/orchestrate.py sweep", self.text)
        merge = (ROOT / "tools" / "merge.sh").read_text(encoding="utf-8")
        self.assertIn('LOCK_DIR="${ROOT}/.orchestrator/merge.lock.d', merge)
        self.assertIn('mkdir "$LOCK_DIR"', merge)
        self.assertIn("trap cleanup_lock EXIT INT TERM", merge)
        self.assertIn("gh pr merge", merge)

    def test_just_work_uses_worker_runtime(self):
        self.assertIn("work:\n    python3 tools/orchestrate.py work --loop", self.text)
        worker = (ROOT / "tools" / "worker_runtime.py").read_text(encoding="utf-8")
        self.assertIn("HELMET_AGENT_COMMAND", worker)

    def test_just_budget_fails_closed_on_unverified_usage(self):
        self.assertIn('budget tier="T1":', self.text)
        self.assertIn('tools/budget.py --repo "mojtaba-arvin/health-monitoring-helmet" --tier "{{tier}}" --set-mode', self.text)
        budget = (ROOT / "tools" / "budget.py").read_text(encoding="utf-8")
        self.assertIn("trusted usage, scope, and monthly budget are unverified", budget)

    def test_just_exp_refuses_without_signed_protocol_and_evidence_workflow(self):
        self.assertIn('tools/experiment.py "{{id}}" --verify-only', self.text)
        self.assertIn("--tier T4 --protocol-tag", self.text)
        self.assertIn("T4 remains disabled until the dedicated evidence workflow", self.text)


if __name__ == "__main__":
    unittest.main()
