from __future__ import annotations

import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = ("tutorials", "how-to", "reference", "explanations")
MARKDOWN_LINK = re.compile(r"\]\(([^)]+)\)")
REQUIRED_FILES = (
    "docs/tutorials/README.md",
    "docs/tutorials/10-minute-simulated-helmet.md",
    "docs/how-to/README.md",
    "docs/how-to/create-hardware-profile.md",
    "docs/how-to/add-custom-simulator-scenario.md",
    "docs/reference/README.md",
    "docs/reference/api.md",
    "docs/reference/schemas.md",
    "docs/reference/hardware-profiles.md",
    "docs/reference/simulator-scenarios.md",
    "docs/explanations/README.md",
    "docs/explanations/system-architecture.md",
    "docs/explanations/domain-model.md",
    "docs/explanations/security-and-evidence.md",
)


class DiataxisDocumentationTests(unittest.TestCase):
    def test_each_diataxis_category_has_a_landing_page(self):
        for category in CATEGORIES:
            with self.subTest(category=category):
                self.assertTrue(
                    (ROOT / "docs" / category / "README.md").is_file()
                )

    def test_required_guides_exist(self):
        for relative in REQUIRED_FILES:
            with self.subTest(path=relative):
                self.assertTrue((ROOT / relative).is_file())

    def test_local_markdown_links_resolve(self):
        documents = []
        for category in CATEGORIES:
            documents.extend(
                sorted((ROOT / "docs" / category).rglob("*.md"))
            )
        self.assertTrue(documents)
        for document in documents:
            source = document.read_text(encoding="utf-8")
            for target in MARKDOWN_LINK.findall(source):
                parsed = urlsplit(target.strip())
                if parsed.scheme or parsed.netloc or not parsed.path:
                    continue
                relative_path = unquote(parsed.path)
                resolved = (document.parent / relative_path).resolve()
                try:
                    resolved.relative_to(ROOT)
                except ValueError:
                    self.fail(
                        f"{document.relative_to(ROOT)} links outside the repository: {target}"
                    )
                self.assertTrue(
                    resolved.exists(),
                    f"{document.relative_to(ROOT)} links to missing path {target}",
                )

    def test_tutorial_is_reproducible_and_software_only(self):
        tutorial = (
            ROOT / "docs/tutorials/10-minute-simulated-helmet.md"
        ).read_text(encoding="utf-8")
        for required in (
            "Start interactive demo",
            "--profile normal_shift --version 1 --seed 42",
            "600 seconds",
            "ground_truth",
            "SOFTWARE_SIMULATION_ONLY",
            "activation_allowed",
            "clinical_spo2_estimate",
            "physical HIL",
        ):
            with self.subTest(required=required):
                self.assertIn(required, tutorial)

    def test_hardware_profile_howto_preserves_draft_and_no_activation(self):
        guide = (
            ROOT / "docs/how-to/create-hardware-profile.md"
        ).read_text(encoding="utf-8")
        for required in (
            "/profile-builder",
            "DRAFT",
            "immutable revision",
            "UNVERIFIED",
            "/activate",
            "501 Not Implemented",
        ):
            with self.subTest(required=required):
                self.assertIn(required, guide)

    def test_custom_scenario_howto_preserves_versioned_catalog(self):
        guide = (
            ROOT / "docs/how-to/add-custom-simulator-scenario.md"
        ).read_text(encoding="utf-8")
        for required in (
            "Do not edit sim/scenarios/profiles/v1.json in place",
            "sim/scenarios/profile.schema.json",
            "sim/scenarios/catalog.py",
            "ground_truth",
            "SOFTWARE_SIMULATION_ONLY",
            "activation_allowed to false",
        ):
            with self.subTest(required=required):
                self.assertIn(required, guide)

    def test_api_reference_documents_version_and_authentication(self):
        guide = (ROOT / "docs/reference/api.md").read_text(encoding="utf-8")
        for required in (
            "api/contracts.py",
            "api/versioning.py",
            "/api/v1",
            "Deprecation",
            "Sunset",
            "bearer token",
            "127.0.0.1:8765",
            "127.0.0.1:9443",
        ):
            with self.subTest(required=required):
                self.assertIn(required, guide)

    def test_explanations_preserve_security_and_evidence_boundaries(self):
        guide = (
            ROOT / "docs/explanations/security-and-evidence.md"
        ).read_text(encoding="utf-8")
        for required in (
            "loopback",
            "bearer token",
            "physical HIL",
            "clinical",
            "SOFTWARE_SIMULATION_ONLY",
            "activation",
        ):
            with self.subTest(required=required):
                self.assertIn(required, guide)


if __name__ == "__main__":
    unittest.main()
