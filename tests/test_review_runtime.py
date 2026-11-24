import unittest

from tools.review_runtime import comment_matches, is_safety_relevant, validate_review_report


class ReviewRuntimeTests(unittest.TestCase):
    def test_safety_paths_require_independent_reviewer(self):
        self.assertTrue(is_safety_relevant(["crates/helmet-core/src/lib.rs"]))
        self.assertTrue(is_safety_relevant(["docs/adr/0012-alert-thresholds.md"]))
        self.assertTrue(is_safety_relevant(["firmware/src/main.rs"]))
        self.assertTrue(is_safety_relevant(["crates/helmet-hal/src/lib.rs"]))
        self.assertFalse(is_safety_relevant(["tools/budget.py", "docs/README.md"]))

    def test_reviewer_report_requires_distinct_identity_and_exact_sha(self):
        report = {"reviewer_id": "reviewer-2", "implementer_id": "worker-1",
                  "reviewed_sha": "a" * 40, "independent": True,
                  "test_command": "just check", "test_result": "passed",
                  "summary": "Reproduced the regression test and reviewed the changed safety logic."}
        self.assertIsNone(validate_review_report(report, "a" * 40, "worker-1"))
        self.assertIsNotNone(validate_review_report(report, "b" * 40, "worker-1"))
        report["reviewer_id"] = "worker-1"
        self.assertIsNotNone(validate_review_report(report, "a" * 40, "worker-1"))

    def test_review_comment_must_be_non_author_and_exact_sha(self):
        report = {"reviewer_id": "reviewer-2", "implementer_id": "worker-1",
                  "reviewed_sha": "a" * 40, "test_command": "cargo test", "test_result": "passed"}
        comment = {"author": {"login": "reviewer-bot"},
                   "body": "review: agent-independent-review\nindependent: true\nreviewer_id: reviewer-2\nimplementer_id: worker-1\n"
                           + "reviewed_sha: " + "a" * 40 + "\ntest_result: passed\ntest_command: cargo test"}
        self.assertTrue(comment_matches(comment, "mojtaba-arvin", report))
        self.assertFalse(comment_matches(comment, "reviewer-bot", report))
        self.assertFalse(comment_matches(comment, "mojtaba-arvin", {**report, "reviewed_sha": "b" * 40}))
        self.assertFalse(comment_matches(comment, "mojtaba-arvin", {**report, "implementer_id": "worker-2"}))

    def test_reviewer_report_requires_reproduced_test(self):
        report = {"reviewer_id": "reviewer-2", "implementer_id": "worker-1",
                  "reviewed_sha": "a" * 40, "independent": True,
                  "test_command": "just check", "test_result": "failed",
                  "summary": "Test failed."}
        self.assertIsNotNone(validate_review_report(report, "a" * 40, "worker-1"))


if __name__ == "__main__":
    unittest.main()
