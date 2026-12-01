from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "helmet-edge-systems-research" / "SKILL.md"


class HelmetEdgeResearchSkillTests(unittest.TestCase):
    def test_helmet_edge_research_skill_has_required_sections(self) -> None:
        content = SKILL.read_text(encoding="utf-8")
        headings = {
            line[3:].strip()
            for line in content.splitlines()
            if line.startswith("## ")
        }
        required = {
            "Purpose",
            "Mandatory reading",
            "Research workflow",
            "High-value edge-case catalogue",
            "Required research output",
            "Evidence and safety rules",
            "Worked repository example",
            "Completion checklist",
        }
        self.assertTrue(required.issubset(headings), f"missing sections: {sorted(required - headings)}")

    def test_helmet_edge_research_skill_links_resolve(self) -> None:
        content = SKILL.read_text(encoding="utf-8")
        targets = re.findall(r"\[[^\]]+\]\(([^)]+)\)", content)
        local_targets = [
            target.split("#", 1)[0]
            for target in targets
            if target and not target.startswith(("#", "https://", "http://", "mailto:"))
        ]
        self.assertGreaterEqual(len(local_targets), 8, "mandatory reading must use navigable repository links")
        missing = [
            target
            for target in local_targets
            if not (SKILL.parent / target).resolve().is_file()
        ]
        self.assertEqual(missing, [], f"broken local skill links: {missing}")


if __name__ == "__main__":
    unittest.main()
