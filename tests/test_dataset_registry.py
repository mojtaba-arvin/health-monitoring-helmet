from __future__ import annotations

import re
import unittest
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / "evidence" / "datasets" / "registry.yaml"
EXPECTED_IDS = {"ppg-dalia", "wesad", "bidmc", "sisfall", "up-fall"}
SHA256 = re.compile(r"^[0-9a-f]{64}$")


class DatasetRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = yaml.safe_load(REGISTRY_PATH.read_text(encoding="utf-8"))
        cls.datasets = {item["id"]: item for item in cls.registry["datasets"]}

    def test_dataset_registry_schema(self):
        self.assertEqual(self.registry["schema_version"], 1)
        self.assertEqual(set(self.datasets), EXPECTED_IDS)
        self.assertEqual(self.registry["status"], "APPROVED — OWNER DECISION RECORDED")
        self.assertEqual(self.registry["approval"]["task_id"], "M1-DATASETS")
        self.assertEqual(self.registry["approval"]["issue"], 54)
        self.assertEqual(self.registry["approval"]["pr_number"], 104)
        self.assertEqual(self.registry["approval"]["proposal_head_sha"], "3b77929a97bf8796a49c9501d1a2814cdd03988a")
        self.assertEqual(self.registry["approval"]["merge_commit_sha"], "f4b3423a7c3695a846e1de65b175b0c0f91e8322")
        self.assertEqual(self.registry["approval"]["attestation_comment_id"], 7158004546)
        self.assertFalse(self.registry["repository_policy"]["raw_dataset_files_committed_to_git"])
        for item in self.datasets.values():
            self.assertTrue(item["title"])
            self.assertTrue(item["release"]["version"])
            self.assertTrue(item["release"]["source_url"].startswith("https://"))
            self.assertIn(item["license"]["status"], {
                "CONFLICTING_TERMS", "NONCOMMERCIAL_ONLY",
                "ODC_BY_1_0_WITH_MODIFIED_FILE_TERMS",
                "SUPPLEMENT_SCOPE_UNVERIFIED", "DATA_LICENSE_UNVERIFIED",
            })
            self.assertTrue(item["license"]["evidence_urls"])
            self.assertFalse(item["redistribution"]["repository_mirror"])
            self.assertTrue(item["redistribution"]["raw_dataset"])
            digest = item["integrity"]["sha256"]
            if digest is None:
                self.assertEqual(item["integrity"]["sha256_status"], "NOT_PUBLISHED_BY_SOURCE")
            else:
                self.assertRegex(digest, SHA256)
                self.assertEqual(item["integrity"]["sha256_status"], "SOURCE_PUBLISHED_NOT_RECOMPUTED")

    def test_dataset_sources_and_access_dates_reviewed(self):
        for item in self.datasets.values():
            accessed = date.fromisoformat(item["release"]["accessed_on"])
            self.assertLessEqual(accessed, date.today())
            self.assertTrue(item["release"]["version"].strip())
            self.assertTrue(item["release"]["source_url"].startswith("https://"))
            self.assertTrue(item["integrity"]["sha256_status"])
        bidmc = self.datasets["bidmc"]
        self.assertEqual(
            bidmc["integrity"]["sha256"],
            "91865c2fffff70868875545f897542003d376a53262c7c0ead5b6e9109e884db",
        )
        self.assertEqual(bidmc["integrity"]["hash_scope"], "bidmc_data.mat only; not the full dataset archive")
        self.assertEqual(self.datasets["ppg-dalia"]["license"]["status"], "CONFLICTING_TERMS")
        self.assertEqual(self.datasets["wesad"]["license"]["status"], "NONCOMMERCIAL_ONLY")
        self.assertEqual(self.datasets["sisfall"]["license"]["status"], "SUPPLEMENT_SCOPE_UNVERIFIED")
        self.assertEqual(self.datasets["up-fall"]["license"]["status"], "DATA_LICENSE_UNVERIFIED")


if __name__ == "__main__":
    unittest.main()
