from __future__ import annotations

import copy
import hashlib
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from gateway.driver_policy import (
    DriverAdminPrincipal,
    DriverPackagePin,
    DriverPolicyError,
    DriverTrustPolicy,
    DriverTrustRoot,
    authorize_trust_root_change,
    canonical_manifest,
    package_digest,
    verify_driver_package,
)


def make_manifest(artifact: bytes) -> dict:
    return {
        "schema_version": 1,
        "driver_id": "example.vendor.ppg",
        "version": "1.2.0",
        "vendor": "Example Vendor",
        "model": "Example PPG",
        "source": {
            "url": "https://example.invalid/driver",
            "revision": "0123456789abcdef0123456789abcdef01234567",
        },
        "device_roles": ["ppg"],
        "supported_interfaces": ["spi"],
        "required_capabilities": ["spi"],
        "minimum_bus_frequency_hz": 1_000_000,
        "profile_schema": {"minimum": 1, "maximum": 1},
        "firmware_compatibility": {"minimum": "1.0.0", "maximum": "1.5.0"},
        "toolchain_compatibility": {"minimum": "1.83.0", "maximum": "1.89.0"},
        "license": {"spdx_id": "Apache-2.0"},
        "firmware_blobs": [{
            "name": "firmware.bin",
            "sha256": hashlib.sha256(artifact).hexdigest(),
            "license_spdx": "Apache-2.0",
            "redistribution_allowed": True,
        }],
        "redistribution": {"source_allowed": True, "firmware_allowed": True},
        "dependencies": [],
        "conformance_level": "HOST_TESTED",
        "known_limitations": ["Fixture only; not a production driver."],
    }


class DriverPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.openssl = shutil.which("openssl")
        if cls.openssl is None:
            raise unittest.SkipTest("OpenSSL is required for Ed25519 signature tests")
        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        cls.private_key = root / "private.pem"
        cls.public_key = root / "public.pem"
        subprocess.run(
            [cls.openssl, "genpkey", "-algorithm", "ED25519", "-out", str(cls.private_key)],
            check=True, capture_output=True, timeout=5,
        )
        subprocess.run(
            [cls.openssl, "pkey", "-in", str(cls.private_key), "-pubout", "-out", str(cls.public_key)],
            check=True, capture_output=True, timeout=5,
        )
        cls.public_key_pem = cls.public_key.read_bytes()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "temporary"):
            cls.temporary.cleanup()

    def setUp(self):
        self.artifact = b"immutable test firmware bytes"
        self.artifacts = {"firmware.bin": self.artifact}
        self.manifest = make_manifest(self.artifact)
        self.pin = DriverPackagePin(
            driver_id="example.vendor.ppg",
            version="1.2.0",
            source_revision=self.manifest["source"]["revision"],
            package_sha256=package_digest(self.artifacts),
            trust_root_id="release-root-1",
            profile_schema_minimum=1,
            profile_schema_maximum=1,
            firmware_minimum="1.0.0",
            firmware_maximum="1.5.0",
            toolchain_minimum="1.83.0",
            toolchain_maximum="1.89.0",
        )
        self.root = DriverTrustRoot(
            key_id="release-root-1",
            public_key_pem=self.public_key_pem,
            authorized_driver_ids=frozenset({"example.vendor.ppg"}),
        )
        self.policy = DriverTrustPolicy(
            trust_roots={self.root.key_id: self.root},
            package_pins={(self.pin.driver_id, self.pin.version): self.pin},
            minimum_versions={"example.vendor.ppg": "1.2.0"},
        )

    def sign(self, manifest):
        _, canonical = canonical_manifest(manifest)
        with tempfile.TemporaryDirectory(prefix="helmet-driver-test-") as directory:
            root = Path(directory)
            message = root / "manifest.json"
            signature = root / "manifest.sig"
            message.write_bytes(canonical)
            subprocess.run(
                [
                    self.openssl, "pkeyutl", "-sign", "-inkey", str(self.private_key),
                    "-rawin", "-in", str(message), "-out", str(signature),
                ],
                check=True, capture_output=True, timeout=5,
            )
            return signature.read_bytes()

    def verify(self, manifest=None, artifacts=None, policy=None, signature=None, **kwargs):
        selected = self.manifest if manifest is None else manifest
        return verify_driver_package(
            selected,
            self.sign(selected) if signature is None else signature,
            "release-root-1",
            self.artifacts if artifacts is None else artifacts,
            self.policy if policy is None else policy,
            profile_schema_version=1,
            firmware_version="1.3.0",
            toolchain_version="1.88.0",
            openssl_binary=self.openssl,
            **kwargs,
        )

    def test_exact_signed_and_hashed_package_is_admitted(self):
        verified = self.verify()
        self.assertEqual(verified.driver_id, "example.vendor.ppg")
        self.assertEqual(verified.version, "1.2.0")
        self.assertEqual(verified.package_sha256, self.pin.package_sha256)
        self.assertEqual(verified.trust_root_id, "release-root-1")
        self.assertEqual(len(verified.manifest_sha256), 64)

    def test_manifest_tampering_invalidates_detached_signature(self):
        signature = self.sign(self.manifest)
        changed = copy.deepcopy(self.manifest)
        changed["known_limitations"] = ["tampered"]
        with self.assertRaisesRegex(DriverPolicyError, "signature is invalid"):
            self.verify(manifest=changed, signature=signature)

    def test_firmware_blob_hash_and_package_hash_are_both_enforced(self):
        altered = {"firmware.bin": b"altered firmware bytes"}
        with self.assertRaisesRegex(DriverPolicyError, "blob hash mismatch"):
            self.verify(artifacts=altered)

        other = {"firmware.bin": self.artifact, "unexpected.bin": b"extra"}
        with self.assertRaisesRegex(DriverPolicyError, "contents differ"):
            self.verify(artifacts=other)


    def test_pinned_package_digest_rejects_repacked_artifacts(self):
        changed_pin = DriverPackagePin(
            **{
                **self.pin.__dict__,
                "package_sha256": "b" * 64,
            }
        )
        policy = DriverTrustPolicy(
            trust_roots=self.policy.trust_roots,
            package_pins={(changed_pin.driver_id, changed_pin.version): changed_pin},
            minimum_versions=self.policy.minimum_versions,
        )
        with self.assertRaisesRegex(DriverPolicyError, "package digest differs"):
            self.verify(policy=policy)

    def test_unknown_revoked_and_unauthorized_roots_fail_closed(self):
        unknown = DriverTrustPolicy(
            trust_roots={}, package_pins=self.policy.package_pins,
            minimum_versions=self.policy.minimum_versions,
        )
        with self.assertRaisesRegex(DriverPolicyError, "unknown or revoked"):
            self.verify(policy=unknown)

        revoked_root = DriverTrustRoot(
            key_id=self.root.key_id,
            public_key_pem=self.root.public_key_pem,
            authorized_driver_ids=self.root.authorized_driver_ids,
            active=False,
        )
        revoked = DriverTrustPolicy(
            trust_roots={revoked_root.key_id: revoked_root},
            package_pins=self.policy.package_pins,
            minimum_versions=self.policy.minimum_versions,
        )
        with self.assertRaisesRegex(DriverPolicyError, "unknown or revoked"):
            self.verify(policy=revoked)

        unauthorized_root = DriverTrustRoot(
            key_id=self.root.key_id,
            public_key_pem=self.root.public_key_pem,
            authorized_driver_ids=frozenset({"example.vendor.imu"}),
        )
        unauthorized = DriverTrustPolicy(
            trust_roots={unauthorized_root.key_id: unauthorized_root},
            package_pins=self.policy.package_pins,
            minimum_versions=self.policy.minimum_versions,
        )
        with self.assertRaisesRegex(DriverPolicyError, "not authorized"):
            self.verify(policy=unauthorized)

    def test_exact_source_pin_schema_firmware_and_toolchain_are_enforced(self):
        changed = copy.deepcopy(self.manifest)
        changed["source"]["revision"] = "abcdef0123456789abcdef0123456789abcdef01"
        with self.assertRaisesRegex(DriverPolicyError, "source revision differs"):
            self.verify(manifest=changed)

        with self.assertRaisesRegex(DriverPolicyError, "profile schema is outside"):
            verify_driver_package(
                self.manifest, self.sign(self.manifest), "release-root-1", self.artifacts,
                self.policy, profile_schema_version=2, firmware_version="1.3.0",
                toolchain_version="1.88.0", openssl_binary=self.openssl,
            )
        with self.assertRaisesRegex(DriverPolicyError, "firmware version is outside"):
            verify_driver_package(
                self.manifest, self.sign(self.manifest), "release-root-1", self.artifacts,
                self.policy, profile_schema_version=1, firmware_version="2.0.0",
                toolchain_version="1.88.0", openssl_binary=self.openssl,
            )
        with self.assertRaisesRegex(DriverPolicyError, "toolchain version is outside"):
            verify_driver_package(
                self.manifest, self.sign(self.manifest), "release-root-1", self.artifacts,
                self.policy, profile_schema_version=1, firmware_version="1.3.0",
                toolchain_version="1.90.0", openssl_binary=self.openssl,
            )

    def test_unpinned_versions_and_downgrades_are_rejected(self):
        changed = copy.deepcopy(self.manifest)
        changed["version"] = "1.1.0"
        with self.assertRaisesRegex(DriverPolicyError, "not allowlisted"):
            self.verify(manifest=changed)

        with self.assertRaisesRegex(DriverPolicyError, "roll back"):
            self.verify(installed_versions={"example.vendor.ppg": "1.3.0"})

    def test_policy_minimum_version_floor_rejects_an_allowlisted_package_below_floor(self):
        changed = copy.deepcopy(self.manifest)
        changed["version"] = "1.1.0"
        older_pin = DriverPackagePin(**{**self.pin.__dict__, "version": "1.1.0"})
        package_pins = dict(self.policy.package_pins)
        package_pins[(older_pin.driver_id, older_pin.version)] = older_pin
        policy = DriverTrustPolicy(
            trust_roots=self.policy.trust_roots,
            package_pins=package_pins,
            minimum_versions=self.policy.minimum_versions,
        )
        with self.assertRaisesRegex(DriverPolicyError, "configured anti-rollback floor"):
            self.verify(manifest=changed, policy=policy)

    def test_dependency_versions_not_in_allowlist_are_rejected(self):
        changed = copy.deepcopy(self.manifest)
        changed["dependencies"] = [
            {"driver_id": "example.vendor.bus", "version": "1.0.0"}
        ]
        with self.assertRaisesRegex(DriverPolicyError, "dependency version is not allowlisted"):
            self.verify(manifest=changed)

    def test_dependency_versions_must_match_exact_allowlist(self):
        changed = copy.deepcopy(self.manifest)
        changed["dependencies"] = [{"driver_id": "example.vendor.bus", "version": "1.0.0"}]
        dependency_pin = DriverPackagePin(
            driver_id="example.vendor.bus", version="1.0.0",
            source_revision="abcdef0123456789", package_sha256="a" * 64,
            trust_root_id="release-root-1", profile_schema_minimum=1,
            profile_schema_maximum=1, firmware_minimum="1.0.0",
            firmware_maximum="1.5.0", toolchain_minimum="1.83.0",
            toolchain_maximum="1.89.0",
        )
        policy = DriverTrustPolicy(
            trust_roots=self.policy.trust_roots,
            package_pins={**self.policy.package_pins, ("example.vendor.bus", "1.0.0"): dependency_pin},
            minimum_versions=self.policy.minimum_versions,
        )
        with self.assertRaisesRegex(DriverPolicyError, "dependency set differs"):
            self.verify(manifest=changed, policy=policy)

    def test_missing_signature_verifier_fails_closed(self):
        with self.assertRaisesRegex(DriverPolicyError, "verification is unavailable"):
            verify_driver_package(
                self.manifest, self.sign(self.manifest), "release-root-1", self.artifacts,
                self.policy, profile_schema_version=1, firmware_version="1.3.0",
                toolchain_version="1.88.0", openssl_binary="missing-openssl-binary",
            )

    def test_trust_root_changes_require_explicit_admin_scope_and_audit(self):
        events = []
        original_revision = self.policy.revision
        original_roots = dict(self.policy.trust_roots)
        admin = DriverAdminPrincipal(
            actor_id="local-admin",
            role="admin",
            purposes=frozenset({"manage_driver_trust"}),
        )
        replacement = DriverTrustRoot(
            key_id="release-root-2",
            public_key_pem=self.public_key_pem,
            authorized_driver_ids=frozenset({"example.vendor.ppg"}),
        )
        updated = authorize_trust_root_change(
            self.policy, admin, replacement=replacement, expected_revision=1,
            approval_id="approval-2026-001", audit=events.append,
        )
        self.assertEqual(updated.revision, 2)
        self.assertIn("release-root-2", updated.trust_roots)
        self.assertEqual(events[0]["approval_id"], "approval-2026-001")
        self.assertEqual(events[0]["actor_id"], "local-admin")

        operator = DriverAdminPrincipal(
            actor_id="operator", role="operator",
            purposes=frozenset({"manage_driver_trust"}),
        )
        with self.assertRaisesRegex(DriverPolicyError, "require the admin"):
            authorize_trust_root_change(
                self.policy, operator, replacement=replacement, expected_revision=1,
                approval_id="approval-2", audit=events.append,
            )
        self.assertEqual(self.policy.revision, original_revision)
        self.assertEqual(dict(self.policy.trust_roots), original_roots)

    def test_trust_root_change_requires_approval_reference(self):
        admin = DriverAdminPrincipal(
            actor_id="local-admin", role="admin",
            purposes=frozenset({"manage_driver_trust"}),
        )
        replacement = DriverTrustRoot(
            key_id="release-root-2", public_key_pem=self.public_key_pem,
            authorized_driver_ids=frozenset({"example.vendor.ppg"}),
        )
        with self.assertRaisesRegex(DriverPolicyError, "explicit approval ID"):
            authorize_trust_root_change(
                self.policy, admin, replacement=replacement, expected_revision=1,
                approval_id="", audit=lambda _event: None,
            )
        self.assertEqual(self.policy.revision, 1)
        self.assertEqual(dict(self.policy.trust_roots), {"release-root-1": self.root})

    def test_trust_root_change_is_revision_guarded_and_audit_failure_aborts(self):
        original_revision = self.policy.revision
        original_roots = dict(self.policy.trust_roots)
        admin = DriverAdminPrincipal(
            actor_id="local-admin", role="admin",
            purposes=frozenset({"manage_driver_trust"}),
        )
        replacement = DriverTrustRoot(
            key_id="release-root-2", public_key_pem=self.public_key_pem,
            authorized_driver_ids=frozenset({"example.vendor.ppg"}),
        )
        with self.assertRaisesRegex(DriverPolicyError, "revision changed"):
            authorize_trust_root_change(
                self.policy, admin, replacement=replacement, expected_revision=2,
                approval_id="approval-3", audit=lambda _event: None,
            )
        self.assertEqual(self.policy.revision, original_revision)
        self.assertEqual(dict(self.policy.trust_roots), original_roots)

        def fail_audit(_event):
            raise OSError("audit unavailable")
        with self.assertRaisesRegex(OSError, "audit unavailable"):
            authorize_trust_root_change(
                self.policy, admin, replacement=replacement, expected_revision=1,
                approval_id="approval-4", audit=fail_audit,
            )
        self.assertEqual(self.policy.revision, original_revision)
        self.assertEqual(dict(self.policy.trust_roots), original_roots)


if __name__ == "__main__":
    unittest.main()
