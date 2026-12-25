"""Regression tests for the repository commit-identity policy."""
import ast
import importlib.util
import io
import re
import urllib.error
from email.message import Message
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_commit_identity.py"
SPEC = importlib.util.spec_from_file_location("check_commit_identity", SCRIPT)
POLICY = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(POLICY)


def commit(name, email, login=None, account_type=None, message="chore: policy test"):
    return {
        "sha": "a" * 40,
        "commit": {"author": {"name": name, "email": email}, "message": message},
        "author": {"login": login, "type": account_type} if login else None,
    }


class CommitIdentityPolicyTests(unittest.TestCase):
    def test_gateway_static_automation_allowlist_matches_runtime(self):
        source = SCRIPT.read_text(encoding="utf-8")
        match = re.search(r"(?m)^AUTO_LOGINS\s*=\s*(\{[^\n]*\})\s*$", source)
        self.assertIsNotNone(match, "Gateway requires a literal single-line AUTO_LOGINS set")
        self.assertEqual(ast.literal_eval(match.group(1)), POLICY.AUTO_LOGINS)

    def test_validator_workflow_checks_out_current_base_branch(self):
        workflow = (ROOT / ".github" / "workflows" / "commit-identity.yml").read_text()
        self.assertIn("ref: ${{ github.event.pull_request.base.ref }}", workflow)
        self.assertNotIn("github.event.pull_request.base.sha", workflow)

    def test_exact_maintainer_identity_is_allowed(self):
        pr = {"body": POLICY.MAINTAINER_MARKER, "labels": []}
        item = commit(POLICY.EXPECTED_NAME, POLICY.EXPECTED_EMAIL, "mojtaba-arvin", "User")
        self.assertEqual(POLICY.validate_payload(pr, [item]), [])

    def test_external_human_contributor_identity_is_preserved(self):
        pr = {"body": "", "labels": []}
        item = commit("External Contributor", "dev@example.org", "contributor", "User")
        self.assertEqual(POLICY.validate_payload(pr, [item]), [])

    def test_known_bot_author_is_rejected_without_exception_label(self):
        pr = {"body": "", "labels": []}
        item = commit("github-actions[bot]", "bot@users.noreply.github.com", "github-actions[bot]", "Bot")
        self.assertTrue(any("bot author rejected" in error for error in POLICY.validate_payload(pr, [item])))

    def test_bot_coauthor_trailer_is_rejected(self):
        pr = {"body": "", "labels": []}
        item = commit("Human", "human@example.org", "human", "User",
                      "chore: policy test\n\nCo-authored-by: Copilot <copilot[bot]@users.noreply.github.com>")
        self.assertTrue(any("Co-authored-by trailer rejected" in error for error in POLICY.validate_payload(pr, [item])))

    def test_only_allowlisted_genuine_automation_can_use_exception_label(self):
        pr = {"body": "", "labels": [{"name": POLICY.AUTOMATION_LABEL}]}
        item = commit("github-actions[bot]", "bot@users.noreply.github.com", "github-actions[bot]", "Bot")
        self.assertEqual(POLICY.validate_payload(pr, [item]), [])

    def test_gateway_automation_requires_exception_label(self):
        pr = {"body": "", "labels": []}
        item = commit("mojtaba-repository-automation[bot]", "automation@users.noreply.github.com",
                      "mojtaba-repository-automation[bot]", "Bot")
        self.assertTrue(any("bot author rejected" in error for error in POLICY.validate_payload(pr, [item])))

    def test_gateway_automation_is_allowed_with_exception_label(self):
        pr = {"body": "", "labels": [{"name": POLICY.AUTOMATION_LABEL}]}
        item = commit("mojtaba-repository-automation[bot]", "automation@users.noreply.github.com",
                      "mojtaba-repository-automation[bot]", "Bot")
        self.assertEqual(POLICY.validate_payload(pr, [item]), [])

    def test_unlisted_bot_remains_rejected_even_with_exception_label(self):
        pr = {"body": "", "labels": [{"name": POLICY.AUTOMATION_LABEL}]}
        item = commit("other-service[bot]", "other@users.noreply.github.com", "other-service[bot]", "Bot")
        self.assertTrue(any("bot author rejected" in error for error in POLICY.validate_payload(pr, [item])))

    def test_gateway_login_without_bot_account_type_is_not_approved(self):
        pr = {"body": "", "labels": [{"name": POLICY.AUTOMATION_LABEL}]}
        item = commit("Gateway automation", "automation@example.org",
                      "mojtaba-repository-automation[bot]", "User")
        self.assertTrue(any("bot author rejected" in error for error in POLICY.validate_payload(pr, [item])))

    def test_maintainer_marker_requires_a_maintainer_commit(self):
        pr = {"body": POLICY.MAINTAINER_MARKER, "labels": []}
        item = commit("External Contributor", "dev@example.org", "contributor", "User")
        self.assertTrue(any("requires at least one commit" in error for error in POLICY.validate_payload(pr, [item])))

    def test_maintainer_login_must_use_exact_verified_email(self):
        pr = {"body": "", "labels": []}
        item = commit(POLICY.EXPECTED_NAME, "wrong@example.org", "mojtaba-arvin", "User")
        self.assertTrue(any("must use" in error for error in POLICY.validate_payload(pr, [item])))


    def test_request_json_retries_primary_rate_limit_then_succeeds(self):
        headers = Message()
        headers["Retry-After"] = "2"
        limited = urllib.error.HTTPError(
            "https://api.github.com/test", 403, "Forbidden", headers,
            io.BytesIO(b'{"message":"API rate limit exceeded for installation"}'),
        )

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return b'{"ok": true}'

        with patch("urllib.request.urlopen", side_effect=[limited, Response()]), \
             patch.object(POLICY.time, "sleep") as sleep:
            self.assertEqual(POLICY.request_json("https://api.github.com/test", "token"), {"ok": True})
        sleep.assert_called_once_with(2)

    def test_request_json_does_not_retry_non_rate_limit_403(self):
        headers = Message()
        forbidden = urllib.error.HTTPError(
            "https://api.github.com/test", 403, "Forbidden", headers,
            io.BytesIO(b'{"message":"Resource not accessible by integration"}'),
        )
        with patch("urllib.request.urlopen", side_effect=forbidden), \
             patch.object(POLICY.time, "sleep") as sleep:
            with self.assertRaises(urllib.error.HTTPError):
                POLICY.request_json("https://api.github.com/test", "token")
        sleep.assert_not_called()

    def test_commit_identity_workflow_allows_time_for_bounded_rate_limit_retry(self):
        workflow = (ROOT / ".github" / "workflows" / "commit-identity.yml").read_text()
        self.assertIn("timeout-minutes: 20", workflow)


if __name__ == "__main__":
    unittest.main()
