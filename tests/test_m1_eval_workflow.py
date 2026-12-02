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

    def test_temporary_dispatch_fallback_is_path_and_commit_marker_scoped(self):
        workflow = (ROOT / ".github" / "workflows" / "m1-evaluation-dispatch.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", workflow)
        self.assertIn("Keep the temporary trigger branch-only", workflow)
        self.assertNotIn("paths:", workflow)
        self.assertIn("branches:\n      - main", workflow)
        self.assertIn("evaluate-manual:", workflow)
        self.assertIn("experiment_id: ${{ github.event.inputs.experiment_id }}", workflow)
        self.assertIn("scope: ${{ github.event.inputs.scope }}", workflow)
        self.assertIn("evaluate-one-shot:", workflow)
        self.assertIn("github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'", workflow)
        self.assertIn("github.event_name == 'push' && github.ref == 'refs/heads/main'", workflow)
        self.assertIn("contains(github.event.head_commit.message, '[run-m1-eval]')", workflow)
        self.assertIn("experiment_id: m1-baseline", workflow)
        self.assertIn("scope: \"M1-EVAL:", workflow)
        one_shot = workflow.split("evaluate-one-shot:", 1)[1]
        self.assertNotIn("inputs.experiment_id", one_shot)
        self.assertNotIn("inputs.scope", one_shot)

    def test_evidence_directory_is_uploaded_as_a_single_artifact_root(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        publisher = PUBLISHER.read_text(encoding="utf-8")
        self.assertIn("path: ${{ runner.temp }}/m1-eval-evidence/", workflow)
        self.assertIn('("manifest.json", "report.json", "test-inventory.json")', publisher)


if __name__ == "__main__":
    unittest.main()
