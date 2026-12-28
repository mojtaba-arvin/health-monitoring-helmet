import importlib.util
import subprocess
import tempfile
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import patch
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
        self.assertEqual([], branch.validate("feat/issue-741"))

    def test_accepts_configured_dependabot_automation_branches(self):
        for name in (
            "dependabot/cargo/firmware/firmware-cargo-patch-minor-f6f34e6609",
            "dependabot/docker/rust-1.100-bookworm",
            "dependabot/pip/pyarrow-27.0.0",
            "dependabot/github-actions/actions/checkout-7",
        ):
            with self.subTest(name=name):
                self.assertEqual([], branch.validate(name))

    def test_rejects_malformed_or_unconfigured_dependabot_branches(self):
        for name in (
            "dependabot/unknown/package-1.0.0",
            "dependabot/cargo/",
            "dependabot/cargo//package",
            "dependabot/cargo/../package",
            "dependabot/cargo/Package-1.0.0",
            "dependabot/pip/package name",
            "dependabot/pip/package/",
            "dependabot",
        ):
            with self.subTest(name=name):
                self.assertTrue(branch.validate(name))
    def test_accepts_allowlisted_legacy_branch(self):
        self.assertEqual(
            [], branch.validate("feat/issue-919-priority-preserving-transport-failover")
        )

    def test_rejects_unallowlisted_slug(self):
        self.assertTrue(branch.validate("feat/issue-742-arbitrary-slug"))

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

    def test_accepts_conventional_style_commit_type(self):
        message = "style(core): format shared error taxonomy\n\nIssue: #915"
        self.assertEqual([], commit.validate(message))
        self.assertEqual([], commit.validate_subject("style(core): format shared error taxonomy"))


    def test_rejects_invalid_pr_title_subject(self):
        self.assertTrue(commit.validate_subject("chore: restore validators"))

    def test_rejects_missing_scope(self):
        self.assertTrue(commit.validate("chore: restore validators\n\nIssue: #741"))
    def test_rejects_missing_issue_trailer(self):
        self.assertTrue(commit.validate("chore(governance): restore validators"))
    def test_accepts_exact_dependabot_commit_format_for_configured_updates(self):
        samples = (
            """chore(firmware-deps): bump embassy-time

Bumps the firmware-cargo-patch-minor group in /firmware with 1 update.

---
updated-dependencies:
- dependency-name: embassy-time
  dependency-version: 0.5.2
  dependency-type: direct:production
  update-type: version-update:semver-patch
  dependency-group: firmware-cargo-patch-minor
...

Signed-off-by: dependabot[bot] <support@github.com>""",
            """chore(container-deps): bump rust from 1.99-bookworm to 1.100-bookworm

Bumps rust from 1.99-bookworm to 1.100-bookworm.

---
updated-dependencies:
- dependency-name: rust
  dependency-version: 1.100-bookworm
  dependency-type: direct:production
...

Signed-off-by: dependabot[bot] <support@github.com>""",
            """chore(python-deps): bump pyarrow from 26.0.1 to 27.0.0

Bumps pyarrow from 26.0.1 to 27.0.0.

---
updated-dependencies:
- dependency-name: pyarrow
  dependency-version: 27.0.0
  dependency-type: direct:production
  update-type: version-update:semver-major
...

Signed-off-by: dependabot[bot] <support@github.com>""",
            """chore(actions): bump subosito/flutter-action

Bumps the actions-patch-minor group with 1 update: [subosito/flutter-action](https://github.com/subosito/flutter-action).

---
updated-dependencies:
- dependency-name: subosito/flutter-action
  dependency-version: 2.24.0
  dependency-type: direct:production
  update-type: version-update:semver-minor
  dependency-group: actions-patch-minor
...

Signed-off-by: dependabot[bot] <support@github.com>""",
        )
        for message in samples:
            with self.subTest(subject=message.splitlines()[0]):
                self.assertEqual(
                    [],
                    commit.validate_dependabot_commit(
                        commit.DEPENDABOT_BOT_EMAIL,
                        message,
                    ),
                )

    def test_dependabot_exception_rejects_lookalike_authors_and_malformed_metadata(self):
        valid = """chore(python-deps): bump pyarrow from 26.0.1 to 27.0.0

---
updated-dependencies:
- dependency-name: pyarrow
  dependency-version: 27.0.0
  dependency-type: direct:production
...

Signed-off-by: dependabot[bot] <support@github.com>"""
        self.assertTrue(
            commit.validate_dependabot_commit("other-bot@example.com", valid)
        )
        self.assertTrue(
            commit.validate_dependabot_commit(
                commit.DEPENDABOT_BOT_EMAIL,
                valid.replace("dependency-version: 27.0.0", "dependency-version: ../27.0.0"),
            )
        )
        self.assertTrue(
            commit.validate_dependabot_commit(
                commit.DEPENDABOT_BOT_EMAIL,
                valid.replace(
                    "Signed-off-by: dependabot[bot] <support@github.com>",
                    "Signed-off-by: other-bot <other@example.com>",
                ),
            )
        )
        self.assertTrue(
            commit.validate_dependabot_commit(
                commit.DEPENDABOT_BOT_EMAIL,
                valid.replace("updated-dependencies:", "other-metadata:"),
            )
        )

    def test_ordinary_commit_policy_still_requires_issue_trailer(self):
        message = """chore(python-deps): bump pyarrow from 26.0.1 to 27.0.0

---
updated-dependencies:
- dependency-name: pyarrow
  dependency-version: 27.0.0
...

Signed-off-by: dependabot[bot] <support@github.com>"""
        self.assertTrue(commit.validate(message))
    def test_rejects_malformed_trailer(self):
        self.assertTrue(commit.validate("chore(governance): restore validators\n\nIssue: 741"))
    def test_rejects_overlong_subject(self):
        self.assertTrue(commit.validate("chore(governance): " + "a" * 90 + "\n\nIssue: #741"))
    def test_gateway_merge_requires_explicit_mode_and_exact_branch(self):
        branch_name = "docs/closeout-issue-917-task-graph"
        message = f"Merge branch 'main' into {branch_name}"
        self.assertTrue(commit.validate(message))
        self.assertEqual(
            [],
            commit.validate(
                message,
                allow_gateway_merge=True,
                expected_branch=branch_name,
            ),
        )
        self.assertTrue(
            commit.validate(
                message,
                allow_gateway_merge=True,
                expected_branch="docs/different-branch",
            )
        )
        self.assertTrue(
            commit.validate(
                message + "\nextra body",
                allow_gateway_merge=True,
                expected_branch=branch_name,
            )
        )

    def test_gateway_merge_metadata_requires_exact_bot_and_two_parents(self):
        main_sha = "b" * 40
        ancestry = lambda ancestor, descendant: ancestor == descendant
        self.assertTrue(
            commit.is_gateway_merge_commit(
                commit.GATEWAY_BOT_EMAIL,
                ["a" * 40, main_sha],
                main_sha,
                main_sha=main_sha,
                is_ancestor=ancestry,
            )
        )
        self.assertFalse(
            commit.is_gateway_merge_commit(
                "human@example.com",
                ["a" * 40, main_sha],
                main_sha,
                main_sha=main_sha,
                is_ancestor=ancestry,
            )
        )
        self.assertFalse(
            commit.is_gateway_merge_commit(
                commit.GATEWAY_BOT_EMAIL,
                ["a" * 40],
                main_sha,
                main_sha=main_sha,
                is_ancestor=ancestry,
            )
        )
        self.assertFalse(
            commit.is_gateway_merge_commit(
                commit.GATEWAY_BOT_EMAIL,
                ["a" * 40, main_sha, "c" * 40],
                main_sha,
                main_sha=main_sha,
                is_ancestor=ancestry,
            )
        )

    def test_gateway_merge_requires_second_parent_on_current_main_history(self):
        base_sha = "a" * 40
        historical_main = "b" * 40
        main_sha = "c" * 40
        feature_sha = "d" * 40
        main_ancestry = {
            (base_sha, main_sha),
            (historical_main, main_sha),
            (main_sha, main_sha),
        }
        is_ancestor = lambda ancestor, descendant: (ancestor, descendant) in main_ancestry

        self.assertTrue(
            commit.is_gateway_merge_commit(
                commit.GATEWAY_BOT_EMAIL,
                ["e" * 40, main_sha],
                base_sha,
                main_sha=main_sha,
                is_ancestor=is_ancestor,
            )
        )
        self.assertTrue(
            commit.is_gateway_merge_commit(
                commit.GATEWAY_BOT_EMAIL,
                ["e" * 40, historical_main],
                base_sha,
                main_sha=main_sha,
                is_ancestor=is_ancestor,
            )
        )
        self.assertFalse(
            commit.is_gateway_merge_commit(
                commit.GATEWAY_BOT_EMAIL,
                ["e" * 40, feature_sha],
                base_sha,
                main_sha=main_sha,
                is_ancestor=is_ancestor,
            )
        )
        self.assertFalse(
            commit.is_gateway_merge_commit(
                commit.GATEWAY_BOT_EMAIL,
                ["e" * 40, main_sha],
                feature_sha,
                main_sha=main_sha,
                is_ancestor=is_ancestor,
            )
        )

    def test_current_main_sha_fetches_and_verifies_remote_ref(self):
        main_sha = "f" * 40
        with patch.object(commit.subprocess, "run") as run:
            run.side_effect = [
                SimpleNamespace(returncode=0, stdout="false\n", stderr=""),
                SimpleNamespace(returncode=0, stdout="", stderr=""),
                SimpleNamespace(returncode=0, stdout=main_sha + "\n", stderr=""),
                SimpleNamespace(returncode=0, stdout=main_sha + "\trefs/heads/main\n", stderr=""),
            ]
            self.assertEqual(commit._current_main_sha(), main_sha)
        self.assertEqual(
            run.call_args_list[0].args[0],
            ["git", "rev-parse", "--is-shallow-repository"],
        )
        self.assertEqual(
            run.call_args_list[2].args[0],
            ["git", "fetch", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main"],
        )
        self.assertEqual(
            run.call_args_list[2].args[0],
            ["git", "rev-parse", "--verify", "refs/remotes/origin/main"],
        )
        self.assertEqual(
            run.call_args_list[3].args[0],
            ["git", "ls-remote", "--heads", "origin", "refs/heads/main"],
        )

    def test_current_main_sha_fails_closed_when_fetch_fails(self):
        with patch.object(commit.subprocess, "run") as run:
            run.side_effect = [
                SimpleNamespace(returncode=0, stdout="false\\n", stderr=""),
                SimpleNamespace(returncode=128, stdout="", stderr="fetch failed"),
            ]
            self.assertIsNone(commit._current_main_sha())
        self.assertEqual(run.call_count, 2)

    def test_current_main_sha_unshallows_and_forces_remote_ref(self):
        main_sha = "f" * 40
        with patch.object(commit.subprocess, "run") as run:
            run.side_effect = [
                SimpleNamespace(returncode=0, stdout="true\n", stderr=""),
                SimpleNamespace(returncode=0, stdout="", stderr=""),
                SimpleNamespace(returncode=0, stdout=main_sha + "\n", stderr=""),
                SimpleNamespace(returncode=0, stdout=main_sha + "\trefs/heads/main\n", stderr=""),
            ]
            self.assertEqual(commit._current_main_sha(), main_sha)
        self.assertEqual(
            run.call_args_list[1].args[0],
            ["git", "fetch", "--unshallow", "--no-tags", "origin", "+refs/heads/main:refs/remotes/origin/main"],
        )

    def test_current_main_sha_rejects_mismatched_live_remote_ref(self):
        local_sha = "f" * 40
        remote_sha = "e" * 40
        with patch.object(commit.subprocess, "run") as run:
            run.side_effect = [
                SimpleNamespace(returncode=0, stdout="false\n", stderr=""),
                SimpleNamespace(returncode=0, stdout="", stderr=""),
                SimpleNamespace(returncode=0, stdout=local_sha + "\n", stderr=""),
                SimpleNamespace(returncode=0, stdout=remote_sha + "\trefs/heads/main\n", stderr=""),
            ]
            self.assertIsNone(commit._current_main_sha())

    def test_current_main_sha_refreshes_diverged_remote_tracking_ref(self):
        def git(*args, cwd=None):
            result = subprocess.run(
                ["git", *args],
                cwd=cwd,
                check=True,
                capture_output=True,
                text=True,
            )
            return result.stdout.strip()

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            remote = root / "remote.git"
            writer = root / "writer"
            local = root / "local"
            git("init", "--bare", "--initial-branch=main", str(remote))
            git("init", "--initial-branch=main", str(writer))
            git("config", "user.name", "CI test", cwd=writer)
            git("config", "user.email", "ci-test@example.com", cwd=writer)
            (writer / "base.txt").write_text("base\n", encoding="utf-8")
            git("add", "base.txt", cwd=writer)
            git("commit", "-m", "base", cwd=writer)
            git("remote", "add", "origin", str(remote), cwd=writer)
            git("push", "-u", "origin", "main", cwd=writer)
            git("clone", str(remote), str(local))
            git("config", "user.name", "CI test", cwd=local)
            git("config", "user.email", "ci-test@example.com", cwd=local)
            (local / "local-only.txt").write_text("stale local ref\n", encoding="utf-8")
            git("add", "local-only.txt", cwd=local)
            git("commit", "-m", "local divergence", cwd=local)
            stale_sha = git("rev-parse", "HEAD", cwd=local)
            git("update-ref", "refs/remotes/origin/main", stale_sha, cwd=local)

            (writer / "remote-only.txt").write_text("remote advance\n", encoding="utf-8")
            git("add", "remote-only.txt", cwd=writer)
            git("commit", "-m", "remote advance", cwd=writer)
            git("push", "origin", "main", cwd=writer)
            live_sha = git("rev-parse", "HEAD", cwd=writer)

            self.assertNotEqual(stale_sha, live_sha)
            self.assertEqual(commit._current_main_sha(cwd=local), live_sha)
            self.assertEqual(
                git("rev-parse", "refs/remotes/origin/main", cwd=local),
                live_sha,
            )

    def test_gateway_merge_requires_main_parent_in_second_position(self):
        base_sha = "c" * 40
        main_sha = "c" * 40
        self.assertFalse(
            commit.is_gateway_merge_commit(
                commit.GATEWAY_BOT_EMAIL,
                [main_sha, "a" * 40],
                base_sha,
                main_sha=main_sha,
                is_ancestor=lambda ancestor, descendant: ancestor == descendant,
            )
        )

    def test_gateway_merge_failure_reason_identifies_unavailable_main_ancestry(self):
        base_sha = "a" * 40
        main_sha = "c" * 40
        second_parent = "b" * 40
        ancestry = {
            (base_sha, main_sha),
            (main_sha, main_sha),
        }
        reason = commit.gateway_merge_failure_reason(
            commit.GATEWAY_BOT_EMAIL,
            ["d" * 40, second_parent],
            base_sha,
            main_sha=main_sha,
            is_ancestor=lambda ancestor, descendant: (ancestor, descendant) in ancestry,
        )
        self.assertEqual(
            "second parent is not an ancestor of the validated main snapshot",
            reason,
        )

    def test_gateway_merge_failure_reason_accepts_historical_main_parents(self):
        base_sha = "a" * 40
        main_sha = "c" * 40
        historical_parent = "b" * 40
        ancestry = {
            (base_sha, main_sha),
            (historical_parent, main_sha),
        }
        self.assertIsNone(
            commit.gateway_merge_failure_reason(
                commit.GATEWAY_BOT_EMAIL,
                ["d" * 40, historical_parent],
                base_sha,
                main_sha=main_sha,
                is_ancestor=lambda ancestor, descendant: (ancestor, descendant) in ancestry,
            )
        )

    def test_ci_pr_wires_gateway_merge_exception_behind_metadata_gate(self):
        workflow = (ROOT / ".github" / "workflows" / "ci-pr.yml").read_text(encoding="utf-8")
        self.assertIn("--is-gateway-merge", workflow)
        self.assertIn("--allow-gateway-merge", workflow)
        self.assertIn('git cat-file -p "$commit_sha" | awk', workflow)
        self.assertIn('$1 == "parent" { print $2 }', workflow)
        self.assertIn("git show -s --format=%ae", workflow)
        self.assertIn('--parent-shas "$parent1,$parent2"', workflow)
        self.assertIn('--base-sha "$BASE_SHA"', workflow)
        self.assertIn('--main-sha "$MAIN_SHA"', workflow)
        self.assertIn('git fetch --no-tags origin +refs/heads/main:refs/remotes/origin/main', workflow)
        self.assertIn('git ls-remote --heads origin refs/heads/main', workflow)
        self.assertIn('captured_pr_base_sha=', workflow)
        self.assertIn('validated_main_snapshot_sha=', workflow)
        self.assertIn('git merge-base --is-ancestor "$BASE_SHA" "$MAIN_SHA"', workflow)
        self.assertIn('--allow-dependabot-commit', workflow)
        self.assertIn('49699333+dependabot[bot]@users.noreply.github.com', workflow)

    def test_rejects_period(self):
        self.assertTrue(commit.validate("chore(governance): restore validators.\n\nIssue: #741"))
if __name__ == "__main__": unittest.main()
