from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNBOOKS = {
    "mqtt-broker.md": "MQTT broker outage",
    "disk-saturation.md": "Disk saturation",
    "database-failure.md": "Database failure",
    "certificate-loss.md": "Certificate loss or revocation",
    "gateway-central-partition.md": "Gateway/Central network partition",
    "notification-failure.md": "Notification delivery failure",
}
REQUIRED_SECTIONS = ("Detection", "Triage", "Safe action", "Recovery", "Validation")


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


class RunbookCoverageTests(unittest.TestCase):
    def test_every_declared_failure_scenario_has_a_runbook(self) -> None:
        index = (ROOT / "docs/operations/runbooks/README.md").read_text(encoding="utf-8")
        for filename, title in RUNBOOKS.items():
            with self.subTest(scenario=title):
                path = ROOT / "docs/operations/runbooks" / filename
                self.assertTrue(path.is_file())
                self.assertIn(filename, index)
                self.assertTrue(path.read_text(encoding="utf-8").startswith(f"# {title}"))

    def test_runbooks_define_detection_triage_safe_action_recovery_and_validation(self) -> None:
        for filename in RUNBOOKS:
            content = (ROOT / "docs/operations/runbooks" / filename).read_text(encoding="utf-8")
            headings = {
                line.removeprefix("## ").strip()
                for line in content.splitlines()
                if line.startswith("## ")
            }
            with self.subTest(runbook=filename):
                for section in REQUIRED_SECTIONS:
                    self.assertIn(section, headings)
                self.assertIn("Scope", content) if filename == "mqtt-broker.md" else None

    def test_runbooks_never_claim_unavailable_external_support(self) -> None:
        forbidden = (
            "24/7 vendor support",
            "guaranteed vendor response",
            "guaranteed emergency dispatch",
            "provider is always available",
            "production mqtt broker is deployed",
        )
        for filename in RUNBOOKS:
            content = (
                ROOT / "docs/operations/runbooks" / filename
            ).read_text(encoding="utf-8").lower()
            with self.subTest(runbook=filename):
                for phrase in forbidden:
                    self.assertNotIn(phrase, content)
        mqtt = (
            ROOT / "docs/operations/runbooks/mqtt-broker.md"
        ).read_text(encoding="utf-8").lower()
        notifications = (
            ROOT / "docs/operations/runbooks/notification-failure.md"
        ).read_text(encoding="utf-8").lower()
        self.assertIn("current production compose topology has no mqtt broker", mqtt)
        self.assertIn("current deployment has no external notification provider", notifications)

    def test_postmortem_template_captures_timeline_impact_root_causes_and_actions(self) -> None:
        content = (ROOT / "docs/operations/postmortem-template.md").read_text(encoding="utf-8")
        headings = (
            "Incident summary",
            "Impact",
            "Timeline",
            "Root causes and contributing conditions",
            "Corrective actions",
        )
        for heading in headings:
            with self.subTest(heading=heading):
                self.assertIn(f"## {heading}", content)

    def test_runbook_links_resolve_and_reference_current_commands(self) -> None:
        for filename in ("README.md", *RUNBOOKS.keys()):
            source = ROOT / "docs/operations/runbooks" / filename
            content = source.read_text(encoding="utf-8")
            links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", content)
            for target in links:
                if target.startswith(("https://", "http://", "mailto:")):
                    continue
                path_text, _, anchor = target.partition("#")
                target_path = (source.parent / path_text).resolve()
                with self.subTest(source=filename, target=target):
                    inside_root = ROOT.resolve() == target_path or ROOT.resolve() in target_path.parents
                    self.assertTrue(inside_root)
                    self.assertTrue(target_path.is_file())
                    if anchor:
                        headings = {
                            _slug(line.lstrip("#").strip())
                            for line in target_path.read_text(encoding="utf-8").splitlines()
                            if line.startswith("#")
                        }
                        self.assertIn(anchor, headings)
        for filename in RUNBOOKS:
            content = (ROOT / "docs/operations/runbooks" / filename).read_text(encoding="utf-8")
            with self.subTest(runbook=filename):
                self.assertTrue("docker " in content or "python " in content or "curl " in content)


if __name__ == "__main__":
    unittest.main()
