"""Regression tests for the evidence-gated secure-boot policy contract."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INVENTORY_PATH = ROOT / "firmware" / "boot" / "board-capabilities.json"
SCHEMA_PATH = ROOT / "schemas" / "secure-boot-policy.schema.json"
POLICY_PATH = ROOT / "firmware" / "boot" / "mod.rs"
DOC_PATH = ROOT / "docs" / "security" / "secure-boot-policy.md"
WORKFLOW_PATH = ROOT / ".github" / "workflows" / "firmware-matrix.yml"
EXPECTED_WORKFLOW = (
    "https://github.com/mojtaba-arvin/health-monitoring-helmet/"
    ".github/workflows/firmware-matrix.yml@refs/heads/main"
)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class SecureBootPolicyTests(unittest.TestCase):
    def test_each_board_profile_declares_secure_boot_capability_and_evidence_level(self):
        inventory = read_json(INVENTORY_PATH)
        boards = inventory["boards"]
        self.assertEqual(inventory["schema_version"], 1)
        self.assertEqual(len(boards), 6)
        self.assertEqual(
            {board["profile_id"] for board in boards},
            {
                "esp32s3-devkitc1-v1_1-n8r8-compile-only",
                "nrf52840-dongle-compile-only",
                "rp2040-pico-compile-only",
                "stm32u585ci-compile-only",
                "nucleo-h753zi-mb1364-compile-only",
                "stm32wl55jc-compile-only",
            },
        )
        for board in boards:
            capability = board["secure_boot"]
            self.assertIn(capability["status"], {"SUPPORTED", "UNSUPPORTED", "UNVERIFIED"})
            self.assertIn(
                capability["evidence_level"],
                {"NONE", "HOST_POLICY", "TARGET_RUNTIME", "PHYSICAL_HIL"},
            )
            self.assertEqual(
                set(capability),
                {
                    "status",
                    "evidence_level",
                    "bootloader",
                    "trust_anchor_ref",
                    "rollback_protection",
                },
            )
            if capability["status"] != "SUPPORTED":
                self.assertIsNone(capability["trust_anchor_ref"])
                self.assertFalse(capability["rollback_protection"])
        self.assertEqual(
            {board["board_id"]: board["secure_boot"]["status"] for board in boards}[
                "rp2040-pico"
            ],
            "UNSUPPORTED",
        )
        for profile_path in (
            ROOT / "firmware" / "platforms" / "nrf52840_dongle" / "profile.json",
            ROOT / "firmware" / "platforms" / "second_vendor" / "profile.json",
        ):
            profile = read_json(profile_path)
            inventory_entry = next(
                board for board in boards if board["profile_id"] == profile["profile_id"]
            )
            self.assertEqual(profile["secure_boot"], inventory_entry["secure_boot"])

    def test_supported_boot_chain_rejects_unsigned_tampered_wrong_target_and_downgrade_images(self):
        policy = POLICY_PATH.read_text(encoding="utf-8")
        for marker in (
            "SignatureRejected",
            "ArtifactDigestMismatch",
            "WrongTarget",
            "RollbackRejected",
            "verify_artifact_digest",
            "verify_manifest_signature",
        ):
            self.assertIn(marker, policy)
        self.assertIn(
            "unsigned_tampered_wrong_target_and_downgrade_images_are_rejected", policy
        )

    def test_boot_failure_enters_documented_recovery_or_safe_state(self):
        policy = POLICY_PATH.read_text(encoding="utf-8")
        documentation = DOC_PATH.read_text(encoding="utf-8")
        self.assertIn("RecoveryRequired", policy)
        self.assertIn("BootDecision::RecoveryRequired", policy)
        self.assertIn("never falls back to executing an unverified image", documentation)

    def test_secure_boot_policy_uses_external_trust_anchor_references_not_repository_secrets(self):
        schema = read_json(SCHEMA_PATH)
        trust_anchor = schema["$defs"]["policy"]["properties"]["trust_anchor_ref"]
        self.assertIn("pkcs11:", trust_anchor["pattern"])
        self.assertIn("hsm://", trust_anchor["pattern"])
        self.assertIn("kms://", trust_anchor["pattern"])
        self.assertIn("secure-element://", trust_anchor["pattern"])
        pattern = trust_anchor["pattern"]
        for invalid in ("pkcs11:", "hsm://", "kms://", "secure-element://", "pkcs11:   "):
            self.assertIsNone(re.fullmatch(pattern, invalid), invalid)
        for valid in (
            "pkcs11:token=helmet;object=boot-root",
            "hsm://tenant/boot-root",
            "kms://project/boot-root",
            "secure-element://slot/boot-root",
        ):
            self.assertIsNotNone(re.fullmatch(pattern, valid), valid)
        serialized = json.dumps(schema).lower()
        self.assertNotIn('"private_key"', serialized)
        self.assertNotIn('"secret"', serialized)
        policy = POLICY_PATH.read_text(encoding="utf-8")
        self.assertIn("repo://secrets/private-key", policy)
        self.assertIn("is_external_trust_anchor", policy)

    def test_unsupported_or_unverified_targets_never_report_secure_boot_enabled(self):
        inventory = read_json(INVENTORY_PATH)
        self.assertTrue(
            all(
                board["secure_boot"]["status"] != "SUPPORTED"
                for board in inventory["boards"]
            )
        )
        contract = (
            ROOT / "crates" / "helmet-bsp-contract" / "src" / "lib.rs"
        ).read_text(encoding="utf-8")
        self.assertIn("SecureBootDescriptor::unverified", contract)
        self.assertIn("SecureBootDescriptor::unsupported", contract)
        self.assertIn("pub fn is_enabled", contract)
        self.assertIn("SecureBootStatus::Supported => self.is_enabled()", contract)

    def test_secure_boot_and_ota_signature_policies_are_consistent(self):
        policy = POLICY_PATH.read_text(encoding="utf-8")
        release_docs = (ROOT / "docs" / "security" / "release-signing.md").read_text(
            encoding="utf-8"
        )
        self.assertIn('FIRMWARE_SIGNATURE_ALGORITHM: &str = "Ed25519"', policy)
        self.assertIn("Ed25519", release_docs)
        self.assertIn("FirmwareUpdateManifest", policy)

    def test_host_or_emulator_results_do_not_upgrade_physical_root_of_trust_evidence(self):
        schema = read_json(SCHEMA_PATH)
        capability = schema["$defs"]["secureBootDescriptor"]
        self.assertEqual(
            capability["properties"]["evidence_level"]["enum"],
            ["NONE", "HOST_POLICY", "TARGET_RUNTIME", "PHYSICAL_HIL"],
        )
        contract = (
            ROOT / "crates" / "helmet-bsp-contract" / "src" / "lib.rs"
        ).read_text(encoding="utf-8")
        self.assertIn("HostPolicy", contract)
        self.assertIn("TargetRuntime", contract)
        documentation = DOC_PATH.read_text(encoding="utf-8")
        self.assertIn("Host tests and Renode/emulator tests prove deterministic software-policy behavior only", documentation)

    def test_secure_boot_consumes_only_artifacts_verified_by_protected_release_workflows(self):
        schema = read_json(SCHEMA_PATH)
        self.assertEqual(
            schema["$defs"]["policy"]["properties"]["release_workflow_ref"]["const"],
            EXPECTED_WORKFLOW,
        )
        workflow = WORKFLOW_PATH.read_text(encoding="utf-8")
        self.assertIn("sign:", workflow)
        self.assertIn("github.ref == 'refs/heads/main'", workflow)
        policy = POLICY_PATH.read_text(encoding="utf-8")
        self.assertIn("verify_release_provenance", policy)
        self.assertIn("ReleaseWorkflowMismatch", policy)
        self.assertIn("UntrustedRelease", policy)

    def test_every_bsp_crate_publishes_a_secure_boot_declaration(self):
        crates = (
            "helmet-bsp-esp32s3",
            "helmet-bsp-nrf52840-dongle",
            "helmet-bsp-rp2040-pico",
            "helmet-bsp-second-vendor",
            "helmet-bsp-stm32h753zi",
            "helmet-bsp-stm32wl55jc",
        )
        for crate in crates:
            source = (
                ROOT / "crates" / crate / "src" / "lib.rs"
            ).read_text(encoding="utf-8")
            self.assertIn("pub const SECURE_BOOT: SecureBootDescriptor", source, crate)


if __name__ == "__main__":
    unittest.main()
