from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FMEA_PATH = ROOT / "docs" / "safety" / "fmea" / "system-fmea.json"
SYSTEM_HAZARDS = ROOT / "docs" / "safety" / "hazards.yaml"
HARDWARE_HAZARDS = ROOT / "docs" / "safety" / "hardware-configuration-hazards.yaml"
CANONICAL_REQUIREMENTS = ROOT / "docs" / "requirements" / "requirements.yaml"
SUPPLEMENTARY_REQUIREMENTS = (
    ROOT / "docs" / "requirements" / "maintainer-supplied product proposal-requirements.yaml"
)


def _requirement_ids_from_system_hazards(text: str) -> set[str]:
    result: set[str] = set()
    for match in re.finditer(r"(?m)^    requirements: \[([^\]]+)\]", text):
        result.update(item.strip() for item in match.group(1).split(","))
    return result


class SystemFmeaCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fmea = json.loads(FMEA_PATH.read_text(encoding="utf-8"))
        cls.rows = cls.fmea["rows"]
        cls.system_hazard_text = SYSTEM_HAZARDS.read_text(encoding="utf-8")
        cls.hardware_hazard_text = HARDWARE_HAZARDS.read_text(encoding="utf-8")
        cls.canonical_requirement_text = CANONICAL_REQUIREMENTS.read_text(encoding="utf-8")
        cls.supplementary = json.loads(
            SUPPLEMENTARY_REQUIREMENTS.read_text(encoding="utf-8")
        )

    def test_each_critical_requirement_has_failure_mode_effect_and_detection(self) -> None:
        expected = _requirement_ids_from_system_hazards(self.system_hazard_text)
        covered = {
            requirement
            for row in self.rows
            for requirement in row["requirement_refs"]
        }
        self.assertTrue(expected)
        self.assertLessEqual(expected, covered)

        for row in self.rows:
            self.assertTrue(row["failure_mode"].strip(), row["hazard_id"])
            self.assertTrue(row["effect"].strip(), row["hazard_id"])
            self.assertTrue(row["detection"].strip(), row["hazard_id"])

    def test_fmea_rows_link_hazards_requirements_controls_and_existing_tests(self) -> None:
        system_ids = set(
            re.findall(r"(?m)^  - id: (HAZ-[0-9]+)$", self.system_hazard_text)
        )
        hardware_ids = set(
            re.findall(r"(?m)^  - id: (HAZ-HW-[0-9]+)$", self.hardware_hazard_text)
        )
        actual_ids = {row["hazard_id"] for row in self.rows}
        self.assertEqual(system_ids | hardware_ids, actual_ids)
        self.assertEqual(len(actual_ids), len(self.rows))

        canonical_ids = set(
            re.findall(r"(?m)^  - id: ([A-Z0-9-]+)$", self.canonical_requirement_text)
        )
        supplementary_ids = {
            item["id"]
            for item in (
                self.supplementary["requirements"] + self.supplementary["nfrs"]
            )
        }
        valid_requirement_ids = canonical_ids | supplementary_ids

        for row in self.rows:
            self.assertTrue(row["requirement_refs"], row["hazard_id"])
            self.assertTrue(set(row["requirement_refs"]) <= valid_requirement_ids)
            self.assertTrue(row["controls"], row["hazard_id"])
            self.assertTrue(row["verification_tests"], row["hazard_id"])
            for test_path in row["verification_tests"]:
                self.assertTrue((ROOT / test_path).is_file(), test_path)

    def test_risk_scales_remain_unset_without_approved_basis(self) -> None:
        policy = self.fmea["risk_rating_policy"]
        self.assertEqual("NOT_RATED", policy["status"])
        for dimension in ("severity", "occurrence", "detection"):
            self.assertEqual({"status": "UNSET", "value": None}, policy[dimension])

        for row in self.rows:
            rating = row["risk_rating"]
            self.assertEqual("NOT_RATED", rating["status"])
            for dimension in ("severity", "occurrence", "detection"):
                self.assertIsNone(rating[dimension])
            self.assertEqual("OPEN", row["acceptance"])

    def test_fmea_keeps_software_and_physical_evidence_boundaries_explicit(self) -> None:
        self.assertEqual("PRELIMINARY_SOFTWARE_FMEA", self.fmea["status"])
        self.assertIn("physical safety", self.fmea["safety_boundary"])
        self.assertIn("clinical validity", self.fmea["safety_boundary"])
        self.assertIn("not invented", self.fmea["risk_rating_policy"]["rationale"])
        self.assertIn("physical validation", self.fmea["rows"][2]["residual_risk"])


if __name__ == "__main__":
    unittest.main()
