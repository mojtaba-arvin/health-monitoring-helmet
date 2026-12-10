from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "evidence" / "runs" / "m1-eval" / "build_evidence.py"
SPEC = importlib.util.spec_from_file_location("m1_build_evidence", BUILDER)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load M1 evidence builder")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class M1EvidenceInventoryTests(unittest.TestCase):
    def test_python_results_survive_interleaved_stdout_and_stderr(self):
        log = """test_first (test_module.Case.test_first) ... warning: diagnostic from test
additional diagnostic line
ok
test_second (test_module.Case.test_second) ... ok
test_third (test_module.Case.test_third)
GitHub may append the PR number to a valid squash-merge title.
... ok
"""
        self.assertEqual(
            MODULE.parse_inventory(log),
            [
                {"suite": "python", "name": "test_module.Case.test_first", "status": "passed"},
                {"suite": "python", "name": "test_module.Case.test_second", "status": "passed"},
                {"suite": "python", "name": "test_module.Case.test_third", "status": "passed"},
            ],
        )

    def test_python_failed_error_and_skipped_statuses_are_preserved(self):
        log = """test_failed (test_module.Case.test_failed) ... FAIL
test_error (test_module.Case.test_error) ... ERROR
test_skipped (test_module.Case.test_skipped) ... skipped 'not applicable'
test_delayed_skip (test_module.Case.test_delayed_skip)
output before skipped result
... skipped 'not applicable'
"""
        self.assertEqual(
            [item["status"] for item in MODULE.parse_inventory(log)],
            ["failed", "failed", "skipped", "skipped"],
        )

    def test_unittest_discovery_names_without_underscore_are_parsed(self):
        log = """testLegacyStyle (test_module.Case.testLegacyStyle) ... ok
test (test_module.Case.test) ... ok
testWithOutput (test_module.Case.testWithOutput)
diagnostic output between start and terminal result
... ok
"""
        self.assertEqual(
            MODULE.parse_inventory(log),
            [
                {"suite": "python", "name": "test_module.Case.testLegacyStyle", "status": "passed"},
                {"suite": "python", "name": "test_module.Case.test", "status": "passed"},
                {"suite": "python", "name": "test_module.Case.testWithOutput", "status": "passed"},
            ],
        )

    def test_rust_results_are_still_parsed_with_python_results(self):
        log = """test alert::tests::works ... ok
test_python (test_module.Case.test_python) ... ok
"""
        self.assertEqual(
            MODULE.parse_inventory(log),
            [
                {"suite": "rust", "name": "alert::tests::works", "status": "passed"},
                {"suite": "python", "name": "test_module.Case.test_python", "status": "passed"},
            ],
        )

    def test_python_status_suffix_after_output_is_recognized(self):
        log = """test_passed (test_module.Case.test_passed)
diagnostic output from the test ... ok
test_failed (test_module.Case.test_failed)
diagnostic output from the test ... FAIL
test_error (test_module.Case.test_error)
diagnostic output from the test ... ERROR
test_skipped (test_module.Case.test_skipped)
diagnostic output from the test ... skipped 'not applicable'
"""
        self.assertEqual(
            [item["status"] for item in MODULE.parse_inventory(log)],
            ["passed", "failed", "failed", "skipped"],
        )

    def test_unresolved_python_test_is_not_fabricated_as_passed(self):
        log = "test_pending (test_module.Case.test_pending) ... diagnostic without a terminal status\n"
        self.assertEqual(MODULE.parse_inventory(log), [])
        self.assertNotIn("test_pending", [item["name"] for item in MODULE.parse_inventory(log)])

    def test_output_ending_with_word_ok_is_not_a_terminal_status(self):
        log = """test_pending (test_module.Case.test_pending)
diagnostic says this should be okay
"""
        self.assertEqual(MODULE.parse_inventory(log), [])

    def test_new_test_start_before_previous_status_fails_closed_for_previous(self):
        log = """test_pending (test_module.Case.test_pending) ... diagnostic without status
test_next (test_module.Case.test_next) ... ok
"""
        self.assertEqual(
            MODULE.parse_inventory(log),
            [{"suite": "python", "name": "test_module.Case.test_next", "status": "passed"}],
        )


if __name__ == "__main__":
    unittest.main()
