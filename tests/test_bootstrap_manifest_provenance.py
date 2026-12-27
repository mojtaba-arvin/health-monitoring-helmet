from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATEWAY_REF = "1adf15e1a814099b07c9430b4a83ce0162de8e26"
PREVIOUS_GATEWAY_REF = "3a4c433942f0f35d253efb3114a7ec351d3f075b"
CHILD_QUALIFICATION_SHA256 = "5f1dcd6fdb872fb0354a200d72ffa7b2a1381db67556764c701661d023c23c43"
TEMPLATE_UPDATE_QUALIFICATION_SHA256 = "fdab09df4ef4a93e2258876fe7ff3bce6d8e63c4e36f57cac358a070b5a0c0de"


class BootstrapManifestProvenanceTests(unittest.TestCase):
    def test_gateway_child_bundle_records_immutable_base_and_current_files(self) -> None:
        manifest = json.loads((ROOT / "bootstrap-manifest.json").read_text(encoding="utf-8"))
        gateway = manifest["gateway"]
        child = gateway["child_bundle"]
        evidence = manifest["verification"]["evidence"]
        instance = evidence["gateway_instance_qualification"]
        template = evidence["gateway_template_update_qualification"]
        managed = manifest["desired_state"]["managed_paths"]

        self.assertEqual(gateway["commit"], GATEWAY_REF)
        self.assertEqual(gateway["skill_version"], "0.4.0")
        self.assertEqual(child["status"], "INSTALLED_QUALIFIED")
        self.assertEqual(child["source_commit"], GATEWAY_REF)
        self.assertEqual(child["skill_version"], "0.4.0")
        self.assertEqual(child["qualification_attestation_sha256"], CHILD_QUALIFICATION_SHA256)

        self.assertEqual(instance["status"], "GATEWAY_INSTANCE_QUALIFIED")
        self.assertEqual(instance["gateway_ref"], GATEWAY_REF)
        self.assertEqual(instance["gateway_skill_version"], "0.4.0")
        self.assertEqual(instance["previous_gateway_ref"], PREVIOUS_GATEWAY_REF)
        self.assertEqual(instance["previous_gateway_skill_version"], "0.2.0")
        self.assertEqual(instance["target_repository_id"], 1468247139)
        self.assertEqual(instance["attestation_sha256"], CHILD_QUALIFICATION_SHA256)
        self.assertEqual(instance["permissions"], {
            "administration": "read", "contents": "write", "issues": "read",
            "metadata": "read", "pull_requests": "read", "workflows": "write",
        })
        self.assertEqual(instance["qualification_issue_number"], 17779)
        self.assertEqual(
            instance["qualification_request_id"],
            "hmh-gh021-qualify-20261227-03",
        )
        self.assertEqual(template["attestation_sha256"], TEMPLATE_UPDATE_QUALIFICATION_SHA256)
        self.assertEqual(template["qualification_issue_number"], 11579)
        self.assertEqual(
            template["qualification_request_id"],
            "gh022-bootstrap-v027-healthmonitoringhelmet-20261221-01",
        )
        self.assertEqual(
            template["installation"]["permissions"],
            {
                "contents": "write",
                "issues": "write",
                "metadata": "read",
                "pull_requests": "write",
                "workflows": "write",
            },
        )

        capabilities = managed[".github/agent-capabilities.md"]
        self.assertEqual(capabilities["owner"], "externally-managed")
        reconciliation = capabilities["reconciliation"]
        self.assertTrue(reconciliation["base_source_path"])
        self.assertRegex(reconciliation["base_sha256"], r"^[0-9a-f]{64}$")
        self.assertNotEqual(reconciliation["base_sha256"], capabilities["sha256"])
        self.assertEqual(
            child["files"][".github/agent-capabilities.md"],
            capabilities["sha256"],
        )
        actual_capabilities_sha256 = hashlib.sha256(
            (ROOT / ".github/agent-capabilities.md").read_bytes()
        ).hexdigest()
        self.assertEqual(actual_capabilities_sha256, capabilities["sha256"])

        for path in (".github/agent-gateway-skill.json", ".github/agent-gateway.json"):
            actual_sha256 = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
            self.assertEqual(actual_sha256, child["files"][path], path)
            self.assertEqual(actual_sha256, managed[path]["sha256"], path)


if __name__ == "__main__":
    unittest.main()
