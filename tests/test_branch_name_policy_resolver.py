"""Regression tests for consumer branch-policy discovery and fail-closed behavior."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from branch_name_policy import BranchPolicyError, load_branch_name_policy


class BranchNamePolicyResolverTests(unittest.TestCase):
    def make_repository(self, root: Path) -> None:
        (root / "docs").mkdir()
        (root / "scripts").mkdir()
        (root / "docs" / "branch-naming-policy.md").write_text(
            "# Branch naming policy\\n", encoding="utf-8"
        )

    def test_root_level_policy_document_prevents_bootstrap_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_repository(root)
            with self.assertRaisesRegex(
                BranchPolicyError, r"docs/branch-naming-policy\\.md"
            ):
                load_branch_name_policy(root)

    def test_supported_consumer_adapter_is_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_repository(root)
            (root / "scripts" / "validate_branch_name.py").write_text(
                "def is_valid_branch_name(name):\\n    return name == 'feat/issue-12'\\n",
                encoding="utf-8",
            )
            policy = load_branch_name_policy(root)
            self.assertEqual(
                policy.source, "consumer validator scripts/validate_branch_name.py"
            )
            self.assertTrue(policy.accepts("feat/issue-12"))
            self.assertFalse(policy.accepts("feat/issue-13"))

    def test_consumer_adapter_must_return_a_real_bool(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_repository(root)
            (root / "scripts" / "validate_branch_name.py").write_text(
                "def is_valid_branch_name(name):\\n    return 1\\n",
                encoding="utf-8",
            )
            policy = load_branch_name_policy(root)
            with self.assertRaisesRegex(BranchPolicyError, "must return a bool"):
                policy.accepts("feat/issue-12")


if __name__ == "__main__":
    unittest.main()
