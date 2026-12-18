import importlib.util
from pathlib import Path
import unittest
ROOT = Path(__file__).resolve().parents[1]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
branch = load("branch_validator", "scripts/check_branch_name.py")
commit = load("commit_validator", "scripts/check_commit_message.py")
class BranchNameTests(unittest.TestCase):
    def test_valid_branch(self):
        self.assertEqual([], branch.validate("feat/issue-741-restore-validators"))
    def test_accepts_canonical_work_execution_branch(self):
        self.assertEqual([], branch.validate("work/issue-760-execution"))
    def test_rejects_noncanonical_work_slugs(self):
        self.assertTrue(branch.validate("work/issue-760-tenant-profile-isolation"))
        self.assertTrue(branch.validate("work/issue-760-execution-extra"))
        self.assertTrue(branch.validate("work/issue-0-execution"))
    def test_rejects_bad_type_and_case(self):
        self.assertTrue(branch.validate("feature/issue-741-Restore-Validators"))
    def test_rejects_agent_namespace(self):
        self.assertTrue(branch.validate("agent/issue-741-restore-validators"))
    def test_rejects_missing_issue(self):
        self.assertTrue(branch.validate("chore/restore-validators"))
class CommitMessageTests(unittest.TestCase):
    def test_valid_complete_message(self):
        self.assertEqual([], commit.validate("chore(governance): establish validator bootstrap procedure\n\nRecord the one-time bootstrap boundary and restore canonical validators.\n\nIssue: #741"))
    def test_accepts_pr_title_subject(self):
        self.assertEqual([], commit.validate_subject("chore(governance): restore branch and commit validators"))

    def test_rejects_invalid_pr_title_subject(self):
        self.assertTrue(commit.validate_subject("chore: restore validators"))

    def test_rejects_missing_scope(self):
        self.assertTrue(commit.validate("chore: restore validators\n\nIssue: #741"))
    def test_rejects_missing_issue_trailer(self):
        self.assertTrue(commit.validate("chore(governance): restore validators"))
    def test_rejects_malformed_trailer(self):
        self.assertTrue(commit.validate("chore(governance): restore validators\n\nIssue: 741"))
    def test_rejects_overlong_subject(self):
        self.assertTrue(commit.validate("chore(governance): " + "a" * 90 + "\n\nIssue: #741"))
    def test_rejects_period(self):
        self.assertTrue(commit.validate("chore(governance): restore validators.\n\nIssue: #741"))
if __name__ == "__main__": unittest.main()
