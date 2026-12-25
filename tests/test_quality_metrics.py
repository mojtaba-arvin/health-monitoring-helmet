from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from tools.quality.metrics import (
    analyze_sources, evaluate_report, load_policy, sonar_payload, validate_policy,
)

ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / "tools" / "quality" / "thresholds.json"


class QualityMetricsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(POLICY_PATH)

    def test_quality_metrics_report_complexity_function_size_and_duplication(self) -> None:
        repeated = """    if value > 1:
        value += 1
    if value > 2:
        value += 2
    if value > 3:
        value += 3
    if value > 4:
        value += 4
"""
        first = "def complicated(value):\n" + repeated + "    return value\n"
        second = "def repeated(value):\n" + repeated + "    return value\n"
        report = analyze_sources({"api/first.py": first, "api/second.py": second}, self.policy)
        self.assertEqual(2, report["summary"]["function_count"])
        self.assertGreater(report["summary"]["max_cognitive_complexity"], 0)
        self.assertGreater(report["summary"]["max_cyclomatic_complexity"], 1)
        self.assertGreater(report["summary"]["max_function_lines"], 5)
        self.assertGreater(report["summary"]["duplicate_block_count"], 0)
        violations = evaluate_report(report, self.policy)
        self.assertTrue(any(item["metric"] == "duplication" for item in violations))
        self.assertEqual(len(violations), len(sonar_payload(violations)["issues"]))

    def test_quality_gate_has_versioned_thresholds_and_scoped_exemptions(self) -> None:
        self.assertEqual(1, self.policy["schema_version"])
        self.assertEqual("1.0.0", self.policy["policy_version"])
        policy = copy.deepcopy(self.policy)
        policy["thresholds"]["max_function_lines"] = 4
        policy["exemptions"] = [{
            "metric": "function_lines", "path": "api/sample.py", "symbol": "approved",
            "max_value": 20, "reason": "Temporary legacy adapter linked to Issue #1023.",
            "expires_on": "2099-12-31",
        }]
        validate_policy(policy)
        source = (
            "def approved(value):\n"
            "    first = value + 1\n"
            "    second = first + 1\n"
            "    third = second + 1\n"
            "    return third\n\n"
            "def not_approved(value):\n"
            "    first = value + 1\n"
            "    second = first + 1\n"
            "    third = second + 1\n"
            "    return third\n"
        )
        report = analyze_sources({"api/sample.py": source}, policy)
        violations = evaluate_report(report, policy)
        self.assertTrue(any(item["symbol"] == "not_approved" for item in violations))
        self.assertFalse(any(item["symbol"] == "approved" for item in violations))
        policy["exemptions"][0]["path"] = "api/*.py"
        with self.assertRaises(ValueError):
            validate_policy(policy)


    def test_quality_gate_orders_shared_ci_script_owner(self) -> None:
        plan = json.loads(
            (ROOT / "docs" / "plan" / "tasks" / "m4-post-1090-platform-quality.json").read_text(
                encoding="utf-8"
            )
        )
        task = next(item for item in plan["tasks"] if item["id"] == "M4-FND-MAINTAINABILITY")
        self.assertIn("M4-IMU-ICM42686", task["depends_on"])
        self.assertIn("tools/ci_check.sh", task["paths"])

    def test_pr_checklist_covers_security_tests_docs_accessibility_and_architecture(self) -> None:
        template = (ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8").lower()
        checklist = (ROOT / "docs" / "engineering" / "PR_CHECKLIST.md").read_text(encoding="utf-8").lower()
        for term in ("security", "tests", "documentation", "accessibility", "architecture"):
            self.assertIn(term, template)
            self.assertIn(term, checklist)
        self.assertIn("- [ ]", template)
        self.assertIn("maintainability", checklist)

    def test_tech_debt_register_links_to_actionable_issues(self) -> None:
        register = (ROOT / "docs" / "engineering" / "technical-debt.md").read_text(encoding="utf-8")
        rows = [line for line in register.splitlines() if line.startswith("| TD-")]
        self.assertTrue(rows)
        for row in rows:
            self.assertRegex(row, r"https://github\.com/mojtaba-arvin/health-monitoring-helmet/issues/[1-9][0-9]*")
            self.assertRegex(row, r"\| P[0-3] \|")
            self.assertRegex(row, r"20[0-9]{2}-[0-9]{2}-[0-9]{2}")

    def test_architecture_review_checklist_is_versioned_and_reproducible(self) -> None:
        checklist = (ROOT / "docs" / "engineering" / "architecture-review-checklist.md").read_text(encoding="utf-8")
        self.assertIn("Version: 1.0.0", checklist)
        self.assertIn("Cadence: quarterly", checklist)
        self.assertIn("Review record", checklist)
        self.assertIn("docs/engineering/reviews/YYYY-QN.md", checklist)
        self.assertIn("- [ ]", checklist)


if __name__ == "__main__":
    unittest.main()
