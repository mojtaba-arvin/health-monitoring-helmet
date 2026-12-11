import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.results_from_manifests import ResultsError, check_tables, render_claim, write_tables


class ResultsFromManifestsTests(unittest.TestCase):
    def claim(self, label="implementation-verification"):
        return {
            "id": "C-001",
            "statement": "A reproducible metric was produced.",
            "label": label,
        }

    def record(self):
        return {"code_sha": "a" * 40, "manifest_sha256": "b" * 64}

    def manifest(self, level="simulation"):
        return {
            "experiment": {
                "id": "baseline-hr",
                "protocol_id": "baseline-hr",
                "protocol_tag": "protocol/baseline-hr-v1",
                "validation_level": level,
                "metrics": [{
                    "name": "f1",
                    "value": 0.912345678901,
                    "unit": "ratio",
                    "confidence_interval": {"lower": 0.88, "upper": 0.94},
                }],
            }
        }

    def test_simulation_table_uses_implementation_label(self):
        rendered = render_claim(self.claim(), self.record(), self.manifest())
        self.assertIn("LABEL: implementation-verification", rendered)
        self.assertIn("0.9123456789", rendered)
        self.assertIn("protocol/baseline-hr-v1", rendered)

    def test_implementation_table_handles_absent_metrics_and_protocol_tag(self):
        data = self.manifest("implementation")
        data["experiment"].pop("metrics")
        data["experiment"].pop("protocol_tag")
        rendered = render_claim(self.claim(), self.record(), data)
        self.assertIn("Protocol: baseline-hr (hash-bound; no tag supplied)", rendered)
        self.assertIn("No quantitative metrics reported; this is an implementation-verification claim.", rendered)
        self.assertNotIn("| Metric | Value |", rendered)

    def test_simulation_claim_cannot_omit_metrics(self):
        data = self.manifest("simulation")
        data["experiment"].pop("metrics")
        with self.assertRaisesRegex(ResultsError, "only implementation-verification claims"):
            render_claim(self.claim(), self.record(), data)
    def test_physiological_table_has_distinct_label(self):
        rendered = render_claim(self.claim("physiological-validation"), self.record(), self.manifest("physiological"))
        self.assertIn("LABEL: physiological-validation", rendered)

    def test_generated_tables_are_deterministic_and_checkable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            expected = {"C-001.md": render_claim(self.claim(), self.record(), self.manifest())}
            write_tables(root, expected)
            check_tables(root, expected)
            (root / "docs/results/C-001.md").write_text("hand-entered result", encoding="utf-8")
            with self.assertRaisesRegex(ResultsError, "hand-edited"):
                check_tables(root, expected)

    def test_unexpected_manual_result_table_fails_check(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "docs/results"
            output.mkdir(parents=True)
            (output / "manual.md").write_text("LABEL: implementation-verification", encoding="utf-8")
            with self.assertRaisesRegex(ResultsError, "unexpected"):
                check_tables(root, {})


if __name__ == "__main__":
    unittest.main()
