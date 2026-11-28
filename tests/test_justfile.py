import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JUSTFILE = ROOT / "justfile"


class JustfileTests(unittest.TestCase):
    def setUp(self):
        self.text = JUSTFILE.read_text(encoding="utf-8")

    def test_just_gate_runs_milestone_gate(self):
        self.assertIn('gate task:', self.text)
        self.assertIn('python3 tools/gates.py --task "{{task}}" --close', self.text)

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

    def test_justfile_has_no_project_specific_budget_enforcement(self):
        self.assertNotIn("tools/budget.py", self.text)
        self.assertNotIn("budget tier", self.text)
        self.assertNotIn("budget-manual", self.text)
        orchestrator = (ROOT / "tools" / "orchestrate.py").read_text(encoding="utf-8")
        self.assertNotIn("tools/budget.py", orchestrator)

    def test_just_exp_refuses_without_signed_protocol_and_evidence_workflow(self):
        self.assertIn('tools/experiment.py "{{id}}" --verify-only', self.text)
        self.assertIn("Confirmatory scientific T4 experiments", self.text)
        self.assertIn("signed preregistration", self.text)
        self.assertIn("M1 software verification uses its separate hash-identified workflow", self.text)
        self.assertNotIn("tools/budget.py", self.text)


    def test_check_uses_the_shared_canonical_ci_script(self):
        self.assertIn("check:\n    bash tools/ci_check.sh", self.text)
        script = (ROOT / "tools" / "ci_check.sh").read_text(encoding="utf-8")
        for command in (
            "tools/size_guard.py",
            "cargo fmt --all -- --check",
            "cargo clippy --workspace --all-targets --locked -- -D warnings",
            "cargo test --workspace --locked",
            "python3 -m compileall -q tools tests",
            "python3 -m unittest discover -s tests -v",
            "python3 tools/evidence validate",
            "python3 tools/results_from_manifests.py --check",
            "python3 tools/trace.py",
            "python3 tools/docs_check.py",
        ):
            with self.subTest(command=command):
                self.assertIn(command, script)


if __name__ == "__main__":
    unittest.main()
