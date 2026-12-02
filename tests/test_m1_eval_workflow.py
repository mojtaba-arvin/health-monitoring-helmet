from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "m1-evaluation.yml"
DISPATCH = ROOT / ".github" / "workflows" / "m1-evaluation-dispatch.yml"
PUBLISHER = ROOT / "evidence" / "runs" / "m1-eval" / "publish_evidence.py"


class M1EvaluationWorkflowTests(unittest.TestCase):
    def test_verification_container_installs_pinned_yaml_test_dependency(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("python3 -m pip install --no-deps PyYAML==6.0.2", workflow)
        self.assertIn("import yaml", workflow)
        self.assertLess(workflow.index("python3 -m pip install --no-deps PyYAML==6.0.2"), workflow.index("Run the one registered deterministic verification command"))

    def test_cleanup_removes_one_shot_trigger_and_preserves_manual_dispatch(self):
        workflow = DISPATCH.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("workflow_run:", workflow)
        self.assertNotIn("evaluate-after-authorized-merge:", workflow)
        self.assertNotIn("evaluate-one-shot:", workflow)
        self.assertNotIn("[run-m1-eval]", workflow)
        self.assertIn("evaluate-manual:", workflow)
        self.assertIn("github.event.inputs.experiment_id", workflow)
        self.assertIn("github.event.inputs.scope", workflow)
        self.assertIn("if: github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'", workflow)

    def test_evidence_directory_is_uploaded_as_a_single_artifact_root(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        publisher = PUBLISHER.read_text(encoding="utf-8")
        self.assertIn("path: ${{ runner.temp }}/m1-eval-evidence/", workflow)
        self.assertIn('("manifest.json", "report.json", "test-inventory.json")', publisher)


if __name__ == "__main__":
    unittest.main()
