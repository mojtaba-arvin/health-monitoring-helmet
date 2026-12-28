from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.resolve_main_guard_range import resolve_main_guard_range

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "main_guard.py"


class MainGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir()
        self.bin_dir = Path(self.temp.name) / "bin"
        self.bin_dir.mkdir()
        self.gh = self.bin_dir / "gh"
        self.gh.write_text(
            "#!/usr/bin/env python3\n"
            "import os\n"
            "print(os.environ.get('GH_FIXTURE', '[]'))\n",
            encoding="utf-8",
        )
        self.gh.chmod(0o755)
        subprocess.run(["git", "init", "--quiet", "-b", "main", str(self.root)], check=True)
        self.git("config", "user.name", "Main Guard Test")
        self.git("config", "user.email", "main-guard@example.invalid")
        (self.root / "base.txt").write_text("base\n", encoding="utf-8")
        self.git("add", "base.txt")
        self.git("commit", "--quiet", "-m", "chore(test): baseline")
        self.before = self.git("rev-parse", "HEAD")
        (self.root / "change.txt").write_text("change\n", encoding="utf-8")
        self.git("add", "change.txt")
        self.git("commit", "--quiet", "-m", "docs(guard): exercise the main guard")
        self.after = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/main", self.after)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(self.root), *args],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def resolve_range(
        self,
        *,
        head_sha: str,
        associated_prs: list[dict[str, object]] | None = None,
    ) -> dict[str, str]:
        return resolve_main_guard_range(
            self.root,
            head_sha=head_sha,
            associated_prs=associated_prs or [],
        )

    def test_resolves_pre_merge_workflow_run_head_from_current_main(self) -> None:
        result = self.resolve_range(head_sha=self.before)
        self.assertEqual(result["before_sha"], self.before)
        self.assertEqual(result["after_sha"], self.after)
        self.assertEqual(result["pr_number"], "")

    def test_resolves_post_merge_workflow_run_head_from_exact_merge_commit(self) -> None:
        prs = [{
            "number": 42,
            "merge_commit_sha": self.after,
            "merged_at": "2026-12-17T00:00:00Z",
            "base": {"ref": "main"},
        }]
        result = self.resolve_range(head_sha=self.after, associated_prs=prs)
        self.assertEqual(result["before_sha"], self.before)
        self.assertEqual(result["after_sha"], self.after)
        self.assertEqual(result["pr_number"], "42")

    def test_successful_noop_run_reaudits_current_merge_commit_from_first_parent(self) -> None:
        prs = self.valid_pr()
        first = self.resolve_range(head_sha=self.after, associated_prs=prs)
        second = self.resolve_range(head_sha=self.after, associated_prs=prs)
        for result in (first, second):
            self.assertEqual(result["before_sha"], self.before)
            self.assertEqual(result["after_sha"], self.after)
            self.assertEqual(result["pr_number"], "42")

    def test_merge_event_audits_every_commit_through_current_main(self) -> None:
        (self.root / "later.txt").write_text("later\n", encoding="utf-8")
        self.git("add", "later.txt")
        self.git("commit", "--quiet", "-m", "chore(test): later main commit")
        later = self.git("rev-parse", "HEAD")
        self.git("update-ref", "refs/remotes/origin/main", later)
        result = self.resolve_range(head_sha=self.after, associated_prs=self.valid_pr())
        self.assertEqual(result["before_sha"], self.before)
        self.assertEqual(result["after_sha"], later)
        self.assertEqual(result["pr_number"], "42")

    def valid_pr(self) -> list[dict[str, object]]:
        return [{
            "number": 42,
            "title": "docs(guard): exercise the main guard",
            "body": "Related to Issue #4.",
            "base": {"ref": "main"},
            "merge_commit_sha": self.after,
            "merged_at": "2026-11-23T00:00:00Z",
        }]

    def run_guard(self, fixture: list[dict[str, object]], **overrides: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.update({
            "PATH": f"{self.bin_dir}{os.pathsep}{env.get('PATH', '')}",
            "GH_FIXTURE": json.dumps(fixture),
            "BEFORE_SHA": self.before,
            "AFTER_SHA": self.after,
            "EVENT_CREATED": "false",
            "GITHUB_REPOSITORY": "owner/repo",
            "MAIN_GUARD_ROOT": str(self.root),
        })
        env.update(overrides)
        return subprocess.run(
            [sys.executable, str(SCRIPT)],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )

    def test_accepts_linear_commit_linked_to_merged_pr_and_issue(self) -> None:
        result = self.run_guard(self.valid_pr())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("verified 1 linear Conventional Commit", result.stdout)

    def test_accepts_fully_qualified_github_issue_reference(self) -> None:
        pr = self.valid_pr()
        pr[0]["body"] = "Fixes mojtaba-arvin/health-monitoring-helmet#520"
        result = self.run_guard(pr)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("verified 1 linear Conventional Commit", result.stdout)

    def test_rejects_unassociated_direct_push(self) -> None:
        result = self.run_guard([])
        self.assertEqual(result.returncode, 1)
        self.assertIn("no merged pull request", result.stderr)

    def test_rejects_associated_pr_without_issue_reference(self) -> None:
        pr = self.valid_pr()
        pr[0]["body"] = "Documentation-only change."
        result = self.run_guard(pr)
        self.assertEqual(result.returncode, 1)
        self.assertIn("has no Issue reference", result.stderr)

    def test_accepts_dependabot_dependency_pr_without_issue_reference(self) -> None:
        pr = self.valid_pr()
        pr[0]["body"] = "Bump a pinned dependency."
        pr[0]["user"] = {"login": "dependabot[bot]"}
        pr[0]["labels"] = [{"name": "dependencies"}]
        result = self.run_guard(pr)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("validated Dependabot dependency updates", result.stdout)

    def test_rejects_dependabot_pr_without_dependencies_label(self) -> None:
        pr = self.valid_pr()
        pr[0]["body"] = "Bump a pinned dependency."
        pr[0]["user"] = {"login": "dependabot[bot]"}
        pr[0]["labels"] = [{"name": "github_actions"}]
        result = self.run_guard(pr)
        self.assertEqual(result.returncode, 1)
        self.assertIn("has no Issue reference", result.stderr)

    def test_rejects_non_dependabot_author_even_with_dependencies_label(self) -> None:
        pr = self.valid_pr()
        pr[0]["body"] = "Bump a pinned dependency."
        pr[0]["user"] = {"login": "ordinary-contributor"}
        pr[0]["labels"] = [{"name": "dependencies"}]
        result = self.run_guard(pr)
        self.assertEqual(result.returncode, 1)
        self.assertIn("has no Issue reference", result.stderr)

    def test_accepts_github_appended_pull_request_number_suffix(self) -> None:
        """GitHub may append the PR number to a valid squash-merge title."""
        self.git("commit", "--allow-empty", "--quiet", "-m", "ci(guard): validate merge title (#223)")
        self.after = self.git("rev-parse", "HEAD")
        result = self.run_guard(self.valid_pr())
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_accepts_quality_commit_subject_from_merged_pr_1344(self) -> None:
        self.git(
            "commit", "--allow-empty", "--quiet", "-m",
            "quality(maintainability): add local maintainability quality gate (#1344)",
        )
        self.after = self.git("rev-parse", "HEAD")
        pr = self.valid_pr()
        pr[0]["title"] = "quality(maintainability): add local maintainability quality gate"
        result = self.run_guard(pr)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_accepts_audit_commit_type(self) -> None:
        self.git("commit", "--allow-empty", "--quiet", "-m", "audit(guard): validate canonical commit type")
        self.after = self.git("rev-parse", "HEAD")
        pr = self.valid_pr()
        pr[0]["title"] = "audit(guard): validate canonical commit type"
        result = self.run_guard(pr)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_accepts_style_commit_type(self) -> None:
        self.git("commit", "--allow-empty", "--quiet", "-m", "style(guard): validate canonical commit type")
        self.after = self.git("rev-parse", "HEAD")
        pr = self.valid_pr()
        pr[0]["title"] = "style(guard): validate canonical commit type"
        result = self.run_guard(pr)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_undocumented_security_type(self) -> None:
        self.git("commit", "--allow-empty", "--quiet", "-m", "security(container): remediate runtime image")
        self.after = self.git("rev-parse", "HEAD")
        result = self.run_guard(self.valid_pr())
        self.assertEqual(result.returncode, 1)
        self.assertIn("non-conventional commit subject", result.stderr)

    def test_rejects_undocumented_revert_type(self) -> None:
        self.git("commit", "--allow-empty", "--quiet", "-m", "revert(guard): restore previous validation")
        self.after = self.git("rev-parse", "HEAD")
        result = self.run_guard(self.valid_pr())
        self.assertEqual(result.returncode, 1)
        self.assertIn("non-conventional commit subject", result.stderr)

    def test_rejects_scope_less_conventional_commit_subject(self) -> None:
        self.git("commit", "--allow-empty", "--quiet", "-m", "ci: repair main guard policy")
        self.after = self.git("rev-parse", "HEAD")
        result = self.run_guard(self.valid_pr())
        self.assertEqual(result.returncode, 1)
        self.assertIn("non-conventional commit subject", result.stderr)

    def test_rejects_non_conventional_commit_subject(self) -> None:
        self.git("commit", "--allow-empty", "--quiet", "-m", "Update things")
        self.after = self.git("rev-parse", "HEAD")
        result = self.run_guard(self.valid_pr())
        self.assertEqual(result.returncode, 1)
        self.assertIn("non-conventional commit subject", result.stderr)

    def test_rejects_non_linear_merge_commit(self) -> None:
        self.git("checkout", "-b", "side")
        (self.root / "side.txt").write_text("side\n", encoding="utf-8")
        self.git("add", "side.txt")
        self.git("commit", "--quiet", "-m", "chore(test): side branch")
        self.git("checkout", "main")
        (self.root / "main.txt").write_text("main\n", encoding="utf-8")
        self.git("add", "main.txt")
        self.git("commit", "--quiet", "-m", "chore(test): main branch")
        self.git("merge", "--no-ff", "side", "--quiet", "-m", "Merge side")
        self.after = self.git("rev-parse", "HEAD")
        result = self.run_guard(self.valid_pr())
        self.assertEqual(result.returncode, 1)
        self.assertIn("expected one parent", result.stderr)

    def test_rejects_rewritten_history(self) -> None:
        unrelated = Path(self.temp.name) / "unrelated"
        subprocess.run(["git", "init", "--quiet", "-b", "main", str(unrelated)], check=True)
        (unrelated / "first.txt").write_text("unrelated\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(unrelated), "add", "."], check=True)
        subprocess.run(
            ["git", "-C", str(unrelated), "-c", "user.name=Test", "-c",
             "user.email=test@example.invalid", "commit", "--quiet", "-m", "chore(test): unrelated"],
            check=True,
        )
        new_before = subprocess.run(
            ["git", "-C", str(unrelated), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        result = self.run_guard([], BEFORE_SHA=new_before)
        self.assertEqual(result.returncode, 1)
        self.assertIn("rewritten or force-pushed", result.stderr)


if __name__ == "__main__":
    unittest.main()
