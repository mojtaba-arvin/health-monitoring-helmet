"""Tests for the consumer branch-name policy adapter and resolver."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.branch_name_policy import BranchPolicyError, load_branch_name_policy
from scripts.check_branch_name import validate
from scripts.validate_branch_name import is_valid_branch_name

ROOT = Path(__file__).resolve().parents[1]


class ConsumerBranchNamePolicyTests(unittest.TestCase):
    def test_adapter_returns_bool_for_canonical_and_reserved_names(self):
        self.assertIs(is_valid_branch_name("fix/issue-1449"), True)
        self.assertIs(is_valid_branch_name("feat/issue-1449"), True)
        self.assertIs(is_valid_branch_name("work/issue-1449-execution"), True)

    def test_adapter_accepts_only_configured_dependabot_ecosystems(self):
        self.assertIs(
            is_valid_branch_name(
                "dependabot/cargo/firmware/firmware-cargo-patch-minor-f6f34e6609"
            ),
            True,
        )
        self.assertIs(
            is_valid_branch_name("dependabot/docker/rust-1.100-bookworm"),
            True,
        )
        self.assertIs(
            is_valid_branch_name("dependabot/pip/pyarrow-27.0.0"),
            True,
        )
        self.assertIs(
            is_valid_branch_name("dependabot/github_actions/actions/checkout-7.0.1"),
            True,
        )
        self.assertIs(
            is_valid_branch_name("dependabot/github_actions/actions/setup-go-7.1.0"),
            True,
        )
        self.assertIs(
            is_valid_branch_name("dependabot/github_actions/actions-patch-minor-11186f23a4"),
            True,
        )
        self.assertIs(is_valid_branch_name("dependabot/unknown/package-1.0"), False)

    def test_adapter_rejects_noncanonical_human_names(self):
        for name in (
            "main",
            "HEAD",
            "feat/issue-0",
            "feature/issue-1449",
            "feat/issue-1449-arbitrary-slug",
            "agent/issue-1449",
        ):
            with self.subTest(name=name):
                self.assertIs(is_valid_branch_name(name), False)

    def test_adapter_matches_the_existing_local_validator(self):
        samples = (
            "fix/issue-1449",
            "work/issue-1449-execution",
            "feat/issue-1449-arbitrary-slug",
            "feat/issue-919-priority-preserving-transport-failover",
            "agent/issue-1449",
            "main",
        )
        for name in samples:
            with self.subTest(name=name):
                self.assertEqual(is_valid_branch_name(name), not validate(name))

    def test_exact_issue_1046_replacement_ref_is_temporarily_allowed(self):
        self.assertIs(is_valid_branch_name("feat/issue-1046-recovery-1"), True)
        for name in (
            "feat/issue-1046-recovery",
            "feat/issue-1046-recovery-2",
            "feat/issue-1046-recovery-1-extra",
        ):
            with self.subTest(name=name):
                self.assertIs(is_valid_branch_name(name), False)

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
        self.assertIs(policy.accepts("fix/issue-1449"), True)
        self.assertIs(policy.accepts("fix/issue-1449-extra"), False)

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
                policy.accepts("fix/issue-1449")

    def test_branch_lifecycle_customization_matches_canonical_no_slug_policy(self):
        guidance = (
            ROOT / "agent-customizations" / "skills" / "branch-lifecycle.md"
        ).read_text(encoding="utf-8")
        self.assertIn("`<type>/issue-<number>`", guidance)
        self.assertNotIn("issue-<number>-<slug>", guidance)
        self.assertIn(".orchestrator/legacy-branch-refs.json", guidance)


if __name__ == "__main__":
    unittest.main()
