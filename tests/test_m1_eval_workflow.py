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

    def test_evidence_directory_is_uploaded_as_a_single_artifact_root(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        publisher = PUBLISHER.read_text(encoding="utf-8")
        self.assertIn("path: ${{ runner.temp }}/m1-eval-evidence/", workflow)
        self.assertIn('("manifest.json", "report.json", "test-inventory.json")', publisher)


if __name__ == "__main__":
    unittest.main()
