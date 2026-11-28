from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADR = ROOT / "docs" / "adr" / "0012-alert-thresholds-proposal.md"


class AlertThresholdProposalTests(unittest.TestCase):
    def test_alert_threshold_sources_and_rationale(self):
        text = ADR.read_text(encoding="utf-8")
        for source in (
            "https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics",
            "https://www.heart.org/en/healthy-living/fitness/fitness-basics/target-heart-rates",
            "https://webstore.iec.ch/en/publication/67388",
            "https://www.mdpi.com/1424-8220/17/1/198",
            "https://www.mdpi.com/1424-8220/19/9/1988",
            "https://www.mdpi.com/1424-8220/24/19/6432",
            "https://committee.iso.org/standard/84595.html",
            "https://www.fda.gov/regulatory-information/search-fda-guidance-documents/pulse-oximeters-medical-purposes-non-clinical-and-clinical-performance-testing-labeling-and",
        ):
            self.assertIn(source, text)
        self.assertIn("normal range is not automatically an alert threshold", text.lower())
        self.assertIn("keep all numeric hr, spo2, and fall thresholds disabled and unset", text.lower())
        self.assertIn("only one older participant performed", text)

    def test_numeric_thresholds_remain_disabled_until_validation_evidence_exists(self):
        text = ADR.read_text(encoding="utf-8")
        self.assertIn("PROPOSED — EVIDENCE-GOVERNED NON-NUMERIC SEMANTICS", text)
        self.assertIn("numeric thresholds remain unset until validated evidence exists", text.lower())
        self.assertNotIn("AWAITING HUMAN APPROVAL", text)
        self.assertNotIn("owner approval", text.lower())

    def test_proposal_marks_numeric_thresholds_unset_and_disabled(self):
        text = ADR.read_text(encoding="utf-8")
        self.assertIn("Status: PROPOSED — EVIDENCE-GOVERNED NON-NUMERIC SEMANTICS", text)
        self.assertIn("numeric thresholds remain unset until validated evidence exists", text.lower())
        for label in ("High/low heart rate", "Low SpO2", "Fall-event confidence", "Sensor stale/disconnect"):
            self.assertIn(label, text)
        self.assertGreaterEqual(text.count("UNSET"), 12)
        self.assertIn("DANGER remains latched", text)
        self.assertIn("Helmet-mounted IMU limitation", text)
        self.assertIn("must not emit a confirmed fall classification", text)
        self.assertIn("An active DANGER is never overwritten or cleared by a later FAULT", text)


if __name__ == "__main__":
    unittest.main()
