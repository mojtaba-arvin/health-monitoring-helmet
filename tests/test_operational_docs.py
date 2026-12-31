from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from tools import release_notes


ROOT = Path(__file__).resolve().parents[1]
RUNBOOKS = {
    "mqtt-broker.md": "MQTT broker",
    "disk-saturation.md": "Disk saturation",
    "database-failure.md": "Database failure",
    "certificate-loss.md": "Certificate loss",
    "gateway-central-partition.md": "Gateway/Central partition",
    "notification-failure.md": "Notification failure",
}


class OperationalDocumentationTests(unittest.TestCase):
    def test_every_declared_incident_has_a_resolving_runbook_link(self) -> None:
        index = (ROOT / "docs/operations/runbooks/README.md").read_text(encoding="utf-8")
        for filename, label in RUNBOOKS.items():
            with self.subTest(runbook=filename):
                self.assertIn(f"[{label}]({filename})", index)
                target = ROOT / "docs/operations/runbooks" / filename
                self.assertTrue(target.is_file())
                self.assertTrue(target.read_text(encoding="utf-8").startswith("# "))

    def test_postmortem_template_has_impact_timeline_root_cause_and_follow_up(self) -> None:
        content = (ROOT / "docs/operations/postmortem-template.md").read_text(
            encoding="utf-8"
        )
        for heading in (
            "## Impact",
            "## Timeline",
            "## Root causes and contributing conditions",
            "## Follow-up and review",
        ):
            with self.subTest(heading=heading):
                self.assertIn(heading, content)

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Release Notes Test")
        self.git("config", "user.email", "release-notes@example.invalid")
        (self.root / "README.md").write_text("baseline\n", encoding="utf-8")
        self.git("add", "README.md")
        self.git("commit", "-m", "chore(test): create baseline")
        self.base = self.git("rev-parse", "HEAD").strip()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def git(self, *args: str) -> str:
        result = subprocess.run(
            ["git", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        return result.stdout

    def commit(self, path: str, subject: str, body: str = "") -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"{subject}\n", encoding="utf-8")
        self.git("add", "--all")
        command = ["commit", "-m", subject]
        if body:
            command.extend(("-m", body))
        self.git(*command)

    def test_release_notes_group_conventional_commits_by_component(self) -> None:
        self.commit("dashboard/index.html", "feat(ui): add worker status view")
        self.commit("gateway/retry.py", "fix(api): bound transient retry handling")
        notes = release_notes.generate_release_notes(
            self.root, "0.2.0", self.base
        )
        self.assertIn("## ui", notes)
        self.assertIn("## api", notes)
        self.assertIn("### Features", notes)
        self.assertIn("### Fixes", notes)
        self.assertIn("add worker status view", notes)
        self.assertIn("bound transient retry handling", notes)

    def test_release_notes_preserve_version_issue_and_pull_request_links(self) -> None:
        self.commit(
            "dashboard/index.html",
            "feat(ui): add worker status view (#42)",
            "Issue: #1001",
        )
        notes = release_notes.generate_release_notes(
            self.root, "0.2.0-rc.1", self.base
        )
        self.assertIn("# Release notes — 0.2.0-rc.1", notes)
        self.assertIn(
            "[PR #42](https://github.com/mojtaba-arvin/health-monitoring-helmet/pull/42)",
            notes,
        )
        self.assertIn(
            "[Issue #1001](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/1001)",
            notes,
        )

    def test_public_notes_exclude_private_paths_secrets_and_personal_data(self) -> None:
        self.commit("secrets/service-token.txt", "fix(auth): rotate leaked token")
        self.commit(
            "docs/support.md",
            "docs(support): publish contact alice@example.com",
        )
        token = "ghp_" + ("a" * 36)
        secret_value = "access" + "_token=" + token
        self.commit(
            "docs/config.md",
            "fix(config): replace exposed credential",
            secret_value,
        )
        self.commit("dashboard/index.html", "feat(ui): add safe status card")
        notes = release_notes.generate_release_notes(self.root, "0.2.0", self.base)
        self.assertIn("add safe status card", notes)
        self.assertNotIn("rotate leaked token", notes)
        self.assertNotIn("alice@example.com", notes)
        self.assertNotIn("exposed credential", notes)
        self.assertNotIn(token, notes)

    def test_invalid_version_is_rejected(self) -> None:
        with self.assertRaises(release_notes.ReleaseNotesError):
            release_notes.generate_release_notes(self.root, "../private", self.base)


if __name__ == "__main__":
    unittest.main()
