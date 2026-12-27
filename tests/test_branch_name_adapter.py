"""Tests for the repository branch-policy adapter contract."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from check_branch_name import validate
from validate_branch_name import is_valid_branch_name


class BranchNameAdapterTests(unittest.TestCase):
    def test_adapter_returns_bool_and_matches_repository_validator(self):
        names = (
            "feat/issue-973",
            "fix/issue-1452",
            "work/issue-973-execution",
            "feat/issue-919-priority-preserving-transport-failover",
            "feat/issue-973-with-slug",
            "work/issue-973",
            "agent/worker",
            "main",
        )
        for name in names:
            with self.subTest(name=name):
                self.assertIs(type(is_valid_branch_name(name)), bool)
                self.assertEqual(is_valid_branch_name(name), not validate(name))

    def test_non_string_inputs_are_rejected_without_raising(self):
        for name in (None, 42, [], {}):
            with self.subTest(name=name):
                self.assertIs(is_valid_branch_name(name), False)

    def test_canonical_and_reserved_execution_refs_are_accepted(self):
        self.assertTrue(is_valid_branch_name("feat/issue-973"))
        self.assertTrue(is_valid_branch_name("work/issue-973-execution"))
        self.assertTrue(
            is_valid_branch_name("feat/issue-919-priority-preserving-transport-failover")
        )

    def test_slugs_and_arbitrary_work_refs_remain_rejected(self):
        self.assertFalse(is_valid_branch_name("feat/issue-973-tracing"))
        self.assertFalse(is_valid_branch_name("work/issue-973"))
        self.assertFalse(is_valid_branch_name("agent/worker"))
        self.assertFalse(is_valid_branch_name("feat/issue-919-unlisted-legacy-slug"))


if __name__ == "__main__":
    unittest.main()
