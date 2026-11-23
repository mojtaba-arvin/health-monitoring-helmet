import unittest
from pathlib import Path
class MergeScriptTests(unittest.TestCase):
    def test_script_is_fail_closed_and_squash_only(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("set -euo pipefail",text)
        self.assertIn("--squash --delete-branch",text)
        self.assertIn("blocked-human",text)
        self.assertIn("t0-passed",text)
        self.assertIn("helmet-t0:",text)
        self.assertIn("t0_command: just check",text)
        self.assertIn("gh pr update-branch",text)
        self.assertIn("rerun local T0",text)
        self.assertIn("research",text)
        self.assertIn("declared ADR",text)
    def test_script_serializes_merges(self):
        text=(Path(__file__).resolve().parents[1]/"tools"/"merge.sh").read_text(encoding="utf-8")
        self.assertIn("flock -x 9",text)
if __name__=="__main__": unittest.main()
