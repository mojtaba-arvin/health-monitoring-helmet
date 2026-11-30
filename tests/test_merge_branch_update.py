from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "tools" / "update_pr_branch_if_needed.sh"


class UpdatePullRequestBranchTests(unittest.TestCase):
    def run_helper(self, *, base_ahead: str, update_exit: str = "0") -> tuple[subprocess.CompletedProcess[str], str]:
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            fake_bin = temp_path / "bin"
            fake_bin.mkdir()
            calls = temp_path / "calls"
            gh = fake_bin / "gh"
            gh.write_text(
                "#!/usr/bin/env bash\n"
                "set -eu\n"
                'if [[ "$1" == "api" ]]; then printf "%s\\n" "$COMPARE_AHEAD"; exit 0; fi\n'
                'if [[ "$1" == "pr" && "$2" == "update-branch" ]]; then '
                'printf "update\\n" >> "$CALL_LOG"; exit "$UPDATE_EXIT"; fi\n'
                'echo "unexpected gh invocation" >&2; exit 90\n',
                encoding="utf-8",
            )
            gh.chmod(0o755)
            env = os.environ.copy()
            env.update(
                {
                    "PATH": str(fake_bin) + os.pathsep + env.get("PATH", ""),
                    "COMPARE_AHEAD": base_ahead,
                    "UPDATE_EXIT": update_exit,
                    "CALL_LOG": str(calls),
                }
            )
            result = subprocess.run(
                ["bash", str(HELPER), "177", "owner/repo", "a" * 40, "main"],
                text=True,
                capture_output=True,
                env=env,
                check=False,
            )
            return result, calls.read_text(encoding="utf-8") if calls.exists() else ""

    def test_up_to_date_branch_skips_update_api(self) -> None:
        result, calls = self.run_helper(base_ahead="0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, "")
        self.assertIn("already contains main", result.stdout)

    def test_behind_branch_requests_safe_update(self) -> None:
        result, calls = self.run_helper(base_ahead="3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, "update\n")

    def test_diverged_branch_requests_safe_update(self) -> None:
        # A non-zero base-ahead count also covers a branch with unique commits
        # on both sides: request GitHub's non-rewriting update operation.
        result, calls = self.run_helper(base_ahead="2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, "update\\n")
        self.assertIn("requested safe update", result.stdout)

    def test_invalid_compare_result_fails_closed(self) -> None:
        result, calls = self.run_helper(base_ahead="unknown")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, "")
        self.assertIn("invalid base-ahead count", result.stderr)

    def test_failed_safe_update_fails_closed(self) -> None:
        result, calls = self.run_helper(base_ahead="2", update_exit="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, "update\n")
        self.assertIn("no history was rewritten", result.stderr)


if __name__ == "__main__":
    unittest.main()
