from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "m1-evaluation.yml"
PUBLISHER = ROOT / "evidence" / "runs" / "m1-eval" / "publish_evidence.py"


class M1EvaluationWorkflowTests(unittest.TestCase):
    def test_verification_container_installs_pinned_yaml_test_dependency(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("python3 -m pip install --no-deps PyYAML==6.0.2", workflow)
        self.assertIn("import yaml", workflow)
        self.assertLess(workflow.index("python3 -m pip install --no-deps PyYAML==6.0.2"), workflow.index("Run the one registered deterministic verification command"))

    def test_one_shot_evaluation_runs_after_the_authorized_merge_gate(self):
        workflow = (ROOT / ".github" / "workflows" / "m1-evaluation-dispatch.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("workflow_run:", workflow)
        self.assertIn("Authorized merge gate", workflow)
        self.assertIn("types:\n      - completed", workflow)
        self.assertIn("evaluate-manual:", workflow)
        self.assertIn("github.event.inputs.experiment_id", workflow)
        self.assertIn("github.event.inputs.scope", workflow)
        self.assertIn("evaluate-after-authorized-merge:", workflow)
        self.assertIn("github.event.workflow_run.name == 'Authorized merge gate'", workflow)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", workflow)
        self.assertIn("github.event.workflow_run.head_branch == 'fix/issue-278-trigger-m1-after-authorized-merge'", workflow)
        self.assertIn("experiment_id: m1-baseline", workflow)
        one_shot = workflow.split("evaluate-after-authorized-merge:", 1)[1]
        self.assertNotIn("inputs.", one_shot)

    def test_evidence_directory_is_uploaded_as_a_single_artifact_root(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        publisher = PUBLISHER.read_text(encoding="utf-8")
        self.assertIn("path: ${{ runner.temp }}/m1-eval-evidence/", workflow)
        self.assertIn('("manifest.json", "report.json", "test-inventory.json")', publisher)


if __name__ == "__main__":
    unittest.main()
