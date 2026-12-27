"""Additional regression coverage for the consumer branch-name policy adapter."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from branch_name_policy import BranchPolicyError, load_branch_name_policy
from check_branch_name import validate
from validate_branch_name import is_valid_branch_name


class ConsumerBranchNamePolicyTests(unittest.TestCase):
    def test_adapter_returns_bool_for_canonical_and_reserved_names(self):
        self.assertIs(is_valid_branch_name("fix/issue-1447"), True)
        self.assertIs(is_valid_branch_name("feat/issue-1447"), True)
        self.assertIs(is_valid_branch_name("work/issue-1447-execution"), True)

    def test_adapter_rejects_noncanonical_human_names(self):
        for name in (
            "main",
            "HEAD",
            "feat/issue-0",
            "feature/issue-1447",
            "feat/issue-1447-arbitrary-slug",
            "agent/issue-1447",
        ):
            with self.subTest(name=name):
                self.assertIs(is_valid_branch_name(name), False)

    def test_adapter_matches_the_existing_local_validator(self):
        samples = (
            "fix/issue-1447",
            "work/issue-1447-execution",
            "feat/issue-1447-arbitrary-slug",
            "feat/issue-919-priority-preserving-transport-failover",
            "agent/issue-1447",
            "main",
        )
        for name in samples:
            with self.subTest(name=name):
                self.assertEqual(is_valid_branch_name(name), not validate(name))

    def test_adapter_preserves_the_exact_legacy_allowlist(self):
        data = json.loads(
            (ROOT / ".orchestrator" / "legacy-branch-refs.json").read_text(
                encoding="utf-8"
            )
        )
        for name in data["legacy_branch_refs"]:
            with self.subTest(name=name):
                self.assertIs(is_valid_branch_name(name), True)
        self.assertIs(
            is_valid_branch_name("feat/issue-999999-not-allowlisted"),
            False,
        )

    def test_resolver_selects_the_consumer_adapter(self):
        policy = load_branch_name_policy(ROOT)
        self.assertEqual(
            policy.source,
            "consumer validator scripts/validate_branch_name.py",
        )
        self.assertIs(policy.accepts("fix/issue-1447"), True)
        self.assertIs(policy.accepts("fix/issue-1447-extra"), False)

    def test_resolver_recognizes_top_level_policy_and_fails_closed_without_adapter(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "docs").mkdir()
            (root / "scripts").mkdir()
            (root / "docs" / "branch-naming-policy.md").write_text(
                "# Local branch naming policy\n",
                encoding="utf-8",
            )
            with self.assertRaises(BranchPolicyError):
                load_branch_name_policy(root)

    def test_resolver_fails_closed_when_consumer_adapter_returns_wrong_type(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scripts").mkdir()
            (root / "docs").mkdir()
            (root / "docs" / "branch-naming-policy.md").write_text(
                "# Local branch naming policy\n",
                encoding="utf-8",
            )
            (root / "scripts" / "validate_branch_name.py").write_text(
                "def is_valid_branch_name(name):\n    return []\n",
                encoding="utf-8",
            )
            policy = load_branch_name_policy(root)
            with self.assertRaises(BranchPolicyError):
                policy.accepts("fix/issue-1447")


if __name__ == "__main__":
    unittest.main()
