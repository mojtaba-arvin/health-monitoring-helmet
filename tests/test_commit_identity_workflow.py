from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "commit-identity.yml"


class CommitIdentityWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.source = WORKFLOW.read_text(encoding="utf-8")

    def test_commit_identity_runs_on_commit_lifecycle_events(self):
        match = re.search(
            r"pull_request_target:\s*\n\s+types:\s*\[([^\]]+)\]",
            self.source,
        )
        self.assertIsNotNone(match)
        events = [event.strip() for event in match.group(1).split(",")]
        self.assertEqual(
            events,
            ["opened", "ready_for_review", "synchronize", "reopened"],
        )

    def test_metadata_only_events_do_not_retrigger_commit_identity(self):
        match = re.search(
            r"pull_request_target:\s*\n\s+types:\s*\[([^\]]+)\]",
            self.source,
        )
        self.assertIsNotNone(match)
        events = {event.strip() for event in match.group(1).split(",")}
        self.assertTrue({"opened", "synchronize", "reopened"} <= events)
        self.assertTrue({"edited", "labeled", "unlabeled"}.isdisjoint(events))

    def test_commit_author_validation_remains_required(self):
        self.assertIn("name: Validate pull request commit authors", self.source)
        self.assertIn("python3 scripts/check_commit_identity.py", self.source)
        self.assertIn("contents: read", self.source)
        self.assertIn("pull-requests: read", self.source)


if __name__ == "__main__":
    unittest.main()
