from __future__ import annotations

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


class DatasetApprovalRecordTests(unittest.TestCase):
    def test_adr_records_exact_approved_proposal(self):
        adr = (ROOT / "docs" / "adr" / "0005-dataset-rights.md").read_text(encoding="utf-8")
        self.assertIn("- Status: APPROVED FOR THE STATED SCOPE", adr)
        self.assertIn("Issue #54; PR #104", adr)
        self.assertIn("3b77929a97bf8796a49c9501d1a2814cdd03988a", adr)
        self.assertIn("f4b3423a7c3695a846e1de65b175b0c0f91e8322", adr)
        self.assertIn("attestation comment #7158004546", adr)
        self.assertIn("do not create project-hosted raw-data mirrors", adr)

    def test_registry_keeps_rights_and_raw_data_guards(self):
        registry = yaml.safe_load((ROOT / "evidence" / "datasets" / "registry.yaml").read_text(encoding="utf-8"))
        self.assertFalse(registry["repository_policy"]["raw_dataset_files_committed_to_git"])
        self.assertFalse(registry["repository_policy"]["raw_dataset_mirrors_created_by_project"])
        self.assertTrue(registry["repository_policy"]["unknown_or_conflicting_rights_block_redistribution"])
        self.assertTrue(registry["repository_policy"]["commercial_use_requires_explicit_commercial_rights"])
        for dataset in registry["datasets"]:
            self.assertFalse(dataset["redistribution"]["repository_mirror"])
        self.assertEqual(registry["datasets"][0]["redistribution"]["raw_dataset"], "BLOCKED_PENDING_CLARIFICATION")

    def test_status_is_an_archive_and_durable_safety_decisions_live_in_adrs(self):
        status = (ROOT / "docs" / "STATUS.md").read_text(encoding="utf-8")
        self.assertIn("# Archived project-status snapshot", status)
        self.assertIn("**not** authoritative for current project state", status)
        self.assertIn("M1-DATASETS-APPROVED-AND-MERGED", status)
        self.assertNotIn("No sensor, algorithm, threshold, or dataset-rights decision is yet approved.", status)

        thresholds = (ROOT / "docs" / "adr" / "0017-evidence-based-agent-decisions.md").read_text(encoding="utf-8")
        self.assertIn("Numeric HR/SpO2/fall thresholds and operational alert activation remain disabled and UNSET", thresholds)


if __name__ == "__main__":
    unittest.main()
