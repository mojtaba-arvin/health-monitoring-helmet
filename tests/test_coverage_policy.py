from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from tools import coverage_policy


class CoveragePolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir()
        self.lcov = self.root / "coverage.lcov"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write_source(self, relative: str, source: str) -> None:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")

    def write_lcov(self, content: str) -> None:
        self.lcov.write_text(content, encoding="utf-8")

    def test_inline_cfg_test_module_is_excluded(self) -> None:
        path = "crates/helmet-core/src/lib.rs"
        self.write_source(
            path,
            "pub fn core() -> bool {\n"
            "    true\n"
            "}\n"
            "\n"
            "#[cfg(test)]\n"
            "mod tests {\n"
            "    #[test]\n"
            "    fn test_core() { assert!(super::core()); }\n"
            "}\n",
        )
        self.write_lcov(
            f"TN:\nSF:{self.root / path}\n"
            "DA:1,1\nDA:2,1\nDA:3,1\nDA:5,1\nDA:6,1\nDA:7,1\nDA:8,1\n"
            "BRDA:1,0,0,1\nBRDA:6,0,1,1\nend_of_record\n"
        )

        report = coverage_policy.build_report(self.lcov, self.root, "abc123", "cargo-llvm-cov 0.9.4")

        self.assertEqual(report["core"]["lines_found"], 3)
        self.assertEqual(report["core"]["lines_covered"], 3)
        self.assertEqual(report["core"]["branches_found"], 1)
        self.assertEqual(report["core"]["branches_covered"], 1)
        self.assertIn(path, report["exclusions"]["inline_test_files"])

    def test_test_directories_and_non_workspace_crates_are_excluded(self) -> None:
        self.write_source("crates/helmet-core/src/lib.rs", "pub fn core() {}\n")
        self.write_source("crates/helmet-core/tests/integration.rs", "fn integration() {}\n")
        self.write_source("crates/helmet-bsp-esp32s3/src/lib.rs", "pub fn board() {}\n")
        self.write_source("docs/example.rs", "fn docs_only() {}\n")
        self.write_lcov(
            f"SF:{self.root / 'crates/helmet-core/src/lib.rs'}\nDA:1,1\nend_of_record\n"
            f"SF:{self.root / 'crates/helmet-core/tests/integration.rs'}\nDA:1,1\nend_of_record\n"
            f"SF:{self.root / 'crates/helmet-bsp-esp32s3/src/lib.rs'}\nDA:1,1\nend_of_record\n"
            f"SF:{self.root / 'docs/example.rs'}\nDA:1,1\nend_of_record\n"
        )

        report = coverage_policy.build_report(self.lcov, self.root, "abc123", "cargo-llvm-cov 0.9.4")

        self.assertEqual(report["repository"]["files"], 1)
        self.assertEqual(report["repository"]["lines_found"], 1)
        self.assertEqual(set(report["modules"]), {"rust:helmet-core"})

    def test_core_and_workspace_measures_are_separate(self) -> None:
        self.write_source("crates/helmet-core/src/lib.rs", "pub fn core() {}\n")
        self.write_source(
            "crates/helmet-location/src/lib.rs",
            "pub fn first() {}\npub fn second() {}\n",
        )
        self.write_lcov(
            f"SF:{self.root / 'crates/helmet-core/src/lib.rs'}\nDA:1,1\nend_of_record\n"
            f"SF:{self.root / 'crates/helmet-location/src/lib.rs'}\nDA:1,1\nDA:2,0\nend_of_record\n"
        )

        report = coverage_policy.build_report(self.lcov, self.root, "abc123", "cargo-llvm-cov 0.9.4")

        self.assertEqual(report["core"]["lines_found"], 1)
        self.assertEqual(report["core"]["line_percent"], 100.0)
        self.assertEqual(report["repository"]["lines_found"], 3)
        self.assertEqual(report["repository"]["lines_covered"], 2)
        self.assertEqual(report["modules"]["rust:helmet-location"]["line_percent"], 50.0)

    def test_test_only_records_do_not_increase_repository_coverage(self) -> None:
        self.write_source("crates/helmet-core/src/lib.rs", "pub fn core() {}\n")
        self.write_source("crates/helmet-core/tests/test_only.rs", "fn test_only() {}\n")
        self.write_lcov(
            f"SF:{self.root / 'crates/helmet-core/src/lib.rs'}\nDA:1,1\nend_of_record\n"
            f"SF:{self.root / 'crates/helmet-core/tests/test_only.rs'}\nDA:1,1\nend_of_record\n"
        )

        report = coverage_policy.build_report(self.lcov, self.root, "abc123", "cargo-llvm-cov 0.9.4")

        self.assertEqual(report["repository"]["lines_found"], 1)
        self.assertEqual(report["repository"]["lines_covered"], 1)

    def test_per_module_regressions_are_reported_but_thresholds_are_non_binding(self) -> None:
        self.write_source("crates/helmet-core/src/lib.rs", "pub fn first() {}\npub fn second() {}\n")
        self.write_lcov(
            f"SF:{self.root / 'crates/helmet-core/src/lib.rs'}\nDA:1,1\nDA:2,0\nend_of_record\n"
        )
        baseline = self.root / "baseline.json"
        baseline.write_text(
            json.dumps({
                "source_sha": "previous",
                "report_schema_version": coverage_policy.REPORT_SCHEMA_VERSION,
                "policy_version": coverage_policy.POLICY_VERSION,
                "exclusions_version": coverage_policy.EXCLUSIONS_VERSION,
                "tool_versions": {"cargo_llvm_cov": "cargo-llvm-cov 0.9.4", "python": None},
                "modules": {
                    "rust:helmet-core": {
                        "lines_found": 2,
                        "lines_covered": 2,
                        "line_percent": 100.0,
                        "branches_found": 0,
                        "branches_covered": 0,
                        "branch_percent": None,
                    }
                },
            }),
            encoding="utf-8",
        )

        report = coverage_policy.build_report(
            self.lcov,
            self.root,
            "abc123",
            "cargo-llvm-cov 0.9.4",
            baseline,
            baseline_run_id="52734357426",
        )

        self.assertEqual(report["baseline"]["status"], "available")
        self.assertEqual(report["baseline"]["run_id"], "52734357426")
        self.assertEqual(report["baseline"]["source_sha"], "previous")
        self.assertTrue(any(item["module"] == "rust:helmet-core" for item in report["regressions"]))
        self.assertFalse(report["candidate_thresholds"]["binding"])
        self.assertEqual(report["candidate_thresholds"]["core_line_percent"], 80.0)

    def test_missing_baseline_is_reported_without_failure(self) -> None:
        self.write_source("crates/helmet-core/src/lib.rs", "pub fn core() {}\n")
        self.write_lcov(f"SF:{self.root / 'crates/helmet-core/src/lib.rs'}\nDA:1,1\nend_of_record\n")

        report = coverage_policy.build_report(
            self.lcov, self.root, "abc123", "cargo-llvm-cov 0.9.4", self.root / "missing.json"
        )

        self.assertEqual(report["baseline"]["status"], "unavailable")
        self.assertIsNone(report["baseline"]["run_id"])
        self.assertEqual(report["regressions"], [])

    def test_external_source_paths_are_rejected(self) -> None:
        self.assertIsNone(
            coverage_policy.normalize_source_path(
                "/tmp/unrelated/crates/helmet-core/src/lib.rs", self.root
            )
        )

    def test_lcov_duplicate_records_merge_without_double_counting(self) -> None:
        records = self.root / "duplicate.lcov"
        records.write_text(
            "SF:crates/helmet-core/src/lib.rs\nDA:1,0\nend_of_record\n"
            "SF:crates/helmet-core/src/lib.rs\nDA:1,1\nBRDA:2,0,0,1\nend_of_record\n",
            encoding="utf-8",
        )
        parsed = coverage_policy.parse_lcov(records)

        self.assertEqual(parsed["crates/helmet-core/src/lib.rs"]["lines"], {1: 1})
        self.assertEqual(parsed["crates/helmet-core/src/lib.rs"]["branches"], {(2, "0", "0"): 1})


    def test_python_production_scope_excludes_tests_and_docs(self) -> None:
        self.assertFalse(coverage_policy.is_excluded_python_path("tools/coverage_policy.py"))
        self.assertTrue(coverage_policy.is_excluded_python_path(".agents/skills/example.py"))
        self.assertTrue(coverage_policy.is_excluded_python_path("tests/test_coverage_policy.py"))
        self.assertTrue(coverage_policy.is_excluded_python_path("docs/example.py"))

    def test_python_line_metrics_count_only_executable_source_lines(self) -> None:
        item = coverage_policy.python_file_metrics({1: 1, 2: 1, 3: 1}, {1, 3})
        self.assertEqual(item["lines_found"], 3)
        self.assertEqual(item["lines_covered"], 2)
        self.assertEqual(item["line_percent"], 66.67)
        self.assertEqual(item["branches_found"], 0)


    def test_stdlib_trace_loader_avoids_tools_trace_shadowing(self) -> None:
        stdlib_trace = coverage_policy.load_stdlib_trace()
        self.assertTrue(hasattr(stdlib_trace, "Trace"))
        self.assertTrue(str(stdlib_trace.__file__).endswith("trace.py"))


    def test_baseline_run_id_requires_numeric_id_and_downloaded_report(self) -> None:
        with self.assertRaisesRegex(ValueError, "decimal digits only"):
            coverage_policy.build_report(
                self.lcov,
                self.root,
                "abc123",
                "cargo-llvm-cov 0.9.4",
                baseline_run_id="not-a-run",
            )
        with self.assertRaisesRegex(ValueError, "requires a downloaded baseline report"):
            coverage_policy.build_report(
                self.lcov,
                self.root,
                "abc123",
                "cargo-llvm-cov 0.9.4",
                baseline_run_id="52734357426",
            )

    def test_workflow_baseline_readback_uses_completed_runs_and_exact_source_pin(self) -> None:
        workflow = (REPO_ROOT / ".github/workflows/coverage.yml").read_text(encoding="utf-8")

        self.assertIn("baseline_run_id:", workflow)
        self.assertIn("baseline_source_sha:", workflow)
        self.assertIn("status=completed", workflow)
        self.assertIn('.conclusion == "success"', workflow)
        self.assertIn('.head_branch == "main"', workflow)
        self.assertIn(".head_sha == $expected_source_sha", workflow)
        self.assertIn('gh run download "$baseline_run_id"', workflow)
        self.assertIn('--baseline-run-id "$BASELINE_RUN_ID"', workflow)
        self.assertNotIn("status=success&per_page=1", workflow)


if __name__ == "__main__":
    unittest.main()
