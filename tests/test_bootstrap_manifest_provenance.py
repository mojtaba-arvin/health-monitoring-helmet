from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATEWAY_REF = "3a4c433942f0f35d253efb3114a7ec351d3f075b"
QUALIFICATION_SHA256 = "fdab09df4ef4a93e2258876fe7ff3bce6d8e63c4e36f57cac358a070b5a0c0de"
QUALIFICATION_REQUEST_ID = "gh022-bootstrap-v027-healthmonitoringhelmet-20261221-01"


class BootstrapManifestProvenanceTests(unittest.TestCase):
    def test_gateway_child_bundle_is_qualified_and_matches_installed_files(self) -> None:
        manifest = json.loads((ROOT / "bootstrap-manifest.json").read_text(encoding="utf-8"))
        gateway = manifest["gateway"]
        child = gateway["child_bundle"]
        evidence = manifest["verification"]["evidence"]["gateway_template_update_qualification"]

        self.assertEqual(gateway["commit"], GATEWAY_REF)
        self.assertEqual(gateway["skill_version"], "0.2.0")
        self.assertEqual(child["status"], "INSTALLED_QUALIFIED")
        self.assertEqual(child["source_commit"], GATEWAY_REF)
        self.assertEqual(child["skill_version"], "0.2.0")
        self.assertEqual(child["qualification_attestation_sha256"], QUALIFICATION_SHA256)

        self.assertEqual(evidence["status"], "GATEWAY_INSTANCE_QUALIFIED")
        self.assertEqual(evidence["gateway_ref"], GATEWAY_REF)
        self.assertEqual(evidence["target_repository_id"], 1468247139)
        self.assertEqual(evidence["qualification_issue_number"], 11579)
        self.assertEqual(evidence["qualification_request_id"], QUALIFICATION_REQUEST_ID)
        self.assertEqual(evidence["attestation_sha256"], QUALIFICATION_SHA256)

        managed = manifest["desired_state"]["managed_paths"]
        capabilities = managed[".github/agent-capabilities.md"]
        self.assertEqual(capabilities["owner"], "externally-managed")
        self.assertEqual(capabilities["sha256"], child["files"][".github/agent-capabilities.md"])
        self.assertEqual(capabilities["reconciliation"]["migration_id"], "gateway-capabilities-v2")
        for path, expected_sha256 in child["files"].items():
            actual_sha256 = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
            self.assertEqual(actual_sha256, expected_sha256, path)


if __name__ == "__main__":
    unittest.main()
