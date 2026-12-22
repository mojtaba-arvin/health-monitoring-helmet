from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATEWAY_REF = "3a4c433942f0f35d253efb3114a7ec351d3f075b"
PREVIOUS_GATEWAY_REF = "e9920a81af2ca57e0843c494c9241bceb9ee852c"
CHILD_READONLY_QUALIFICATION_SHA256 = "de42eda46d2ed89b2b6ee68fdf2e41fe6ed60f535401ab9b8e0ba9a5cefee45e"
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
        self.assertEqual(gateway["skill_version"], "0.2.0")
        self.assertEqual(child["status"], "INSTALLED_QUALIFIED")
        self.assertEqual(child["source_commit"], GATEWAY_REF)
        self.assertEqual(child["skill_version"], "0.2.0")
        self.assertEqual(child["qualification_attestation_sha256"], CHILD_READONLY_QUALIFICATION_SHA256)

        self.assertEqual(instance["status"], "GATEWAY_INSTANCE_QUALIFIED")
        self.assertEqual(instance["gateway_ref"], GATEWAY_REF)
        self.assertEqual(instance["gateway_skill_version"], "0.2.0")
        self.assertEqual(instance["previous_gateway_ref"], PREVIOUS_GATEWAY_REF)
        self.assertEqual(instance["previous_gateway_skill_version"], "0.1.0-dev.14")
        self.assertEqual(instance["target_repository_id"], 1468247139)
        self.assertEqual(instance["attestation_sha256"], CHILD_READONLY_QUALIFICATION_SHA256)
        self.assertEqual(instance["permissions"], {"contents": "read", "metadata": "read"})
        self.assertEqual(instance["qualification_issue_number"], 11666)
        self.assertEqual(
            instance["qualification_request_id"],
            "gh022-bootstrap-v027-healthmonitoringhelmet-child-readonly-20261221-01",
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
        base_source_path = ROOT / capabilities["reconciliation"]["base_source_path"]
        actual_base_sha256 = hashlib.sha256(base_source_path.read_bytes()).hexdigest()
        self.assertEqual(
            actual_base_sha256,
            capabilities["reconciliation"]["base_sha256"],
        )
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
