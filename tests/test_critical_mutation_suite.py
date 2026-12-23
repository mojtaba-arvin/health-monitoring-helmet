import json
from pathlib import Path
import re
import tempfile
import unittest

from eval.mutation.run import TOOL_VERSION, run_suite, surviving_mutants


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "eval" / "mutation" / "mutations.json"
EXPECTED_MUTANTS = {
    "fall_candidate_requires_both_signals",
    "motion_ordering_guard_inverted",
    "ppg_raw_saturation_guard_disabled",
    "fusion_cross_modal_skew_guard_disabled",
    "alert_remote_delivery_state_reversed",
}


class CriticalMutationSuiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory(prefix="helmet-mutation-") as directory:
            report_path = Path(directory) / "mutation-report.json"
            cls.report = run_suite(ROOT, MANIFEST, report_path)
            cls.persisted_report = json.loads(report_path.read_text(encoding="utf-8"))

    def test_mutation_suite_targets_declared_critical_modules(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        required = set(manifest["required_critical_modules"])
        declared = {item["target"] for item in manifest["mutations"]}
        self.assertTrue(required.issubset(declared))
        self.assertEqual(len(manifest["mutations"]), len(EXPECTED_MUTANTS))
        self.assertEqual({item["id"] for item in manifest["mutations"]}, EXPECTED_MUTANTS)

    def test_known_fault_injection_mutants_are_killed(self):
        self.assertTrue(self.report["baseline"]["passed"], self.report["baseline"])
        statuses = {item["id"]: item["status"] for item in self.report["results"]}
        self.assertEqual(set(statuses), EXPECTED_MUTANTS)
        self.assertEqual(set(statuses.values()), {"killed"}, self.report["results"])

    def test_surviving_mutants_are_reported_with_reason(self):
        synthetic = [
            {"id": "deliberate-survivor", "status": "survived", "reason": ""},
        ]
        survivors = surviving_mutants(synthetic)
        self.assertEqual(len(survivors), 1)
        self.assertEqual(survivors[0]["id"], "deliberate-survivor")
        self.assertTrue(survivors[0]["reason"])
        self.assertTrue(
            all(item.get("id") and item.get("reason") for item in self.report["surviving_mutants"])
        )

    def test_mutation_report_binds_source_and_tool_version(self):
        self.assertEqual(self.report["tool_version"], TOOL_VERSION)
        self.assertRegex(self.report["source_commit_sha"], re.compile(r"^[0-9a-f]{40}$"))
        self.assertRegex(self.report["manifest_sha256"], re.compile(r"^[0-9a-f]{64}$"))
        self.assertEqual(self.persisted_report["manifest_sha256"], self.report["manifest_sha256"])
        self.assertTrue(self.report["source_file_sha256"])

    def test_mutation_metrics_are_not_presented_as_clinical_or_safety_validation(self):
        self.assertEqual(
            self.report["evidence_scope"],
            "software_mutation_sensitivity_only",
        )
        self.assertTrue(any("not clinical" in item for item in self.report["limitations"]))
        self.assertTrue(any("not safety validation" in item for item in self.report["limitations"]))
        self.assertNotIn("mutation_score", self.report)
        self.assertNotIn("safety_score", self.report)

    def test_all_mutated_sources_are_restored_byte_for_byte(self):
        for result in self.report["results"]:
            self.assertEqual(result["status"], "killed", result)
            self.assertEqual(result["source_sha256"], result["restored_sha256"], result)


if __name__ == "__main__":
    unittest.main()
