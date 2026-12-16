from __future__ import annotations

import copy
import hashlib
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from gateway.driver_policy import (
    DriverPackagePin,
    DriverPolicyError,
    DriverTrustPolicy,
    DriverTrustRoot,
    canonical_manifest,
    package_digest,
    verify_driver_package,
)
from gateway.profile_registry import ProfileRegistry, ProfileValidationError
from test_hardware_profile_schema import profile_fixture

ROOT = Path(__file__).resolve().parents[1]
THREAT_MODEL = ROOT / "docs" / "security" / "hardware-profile-threat-model.md"
HAZARDS = ROOT / "docs" / "safety" / "hardware-configuration-hazards.yaml"


class HardwareProfileSecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.openssl = shutil.which("openssl")
        if cls.openssl is None:
            raise unittest.SkipTest("OpenSSL is required for driver-signature verification")
        cls.temporary = tempfile.TemporaryDirectory(prefix="helmet-hardware-security-")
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

    def _driver_fixture(self):
        artifact = b"immutable test firmware bytes"
        artifacts = {"firmware.bin": artifact}
        manifest = {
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
            "minimum_bus_frequency_hz": 1000000,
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
            "known_limitations": ["Test fixture only; not a production driver."],
        }
        pin = DriverPackagePin(
            driver_id=manifest["driver_id"],
            version=manifest["version"],
            source_revision=manifest["source"]["revision"],
            package_sha256=package_digest(artifacts),
            trust_root_id="release-root",
            profile_schema_minimum=1,
            profile_schema_maximum=1,
            firmware_minimum="1.0.0",
            firmware_maximum="1.5.0",
            toolchain_minimum="1.83.0",
            toolchain_maximum="1.89.0",
        )
        root = DriverTrustRoot(
            key_id="release-root",
            public_key_pem=self.public_key_pem,
            authorized_driver_ids=frozenset({manifest["driver_id"]}),
        )
        policy = DriverTrustPolicy(
            trust_roots={root.key_id: root},
            package_pins={(pin.driver_id, pin.version): pin},
            minimum_versions={pin.driver_id: pin.version},
        )
        return manifest, artifacts, policy

    def _sign(self, manifest):
        _, canonical = canonical_manifest(manifest)
        with tempfile.TemporaryDirectory(prefix="helmet-driver-signature-") as directory:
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

    def _verify(self, manifest, signature, artifacts, policy):
        return verify_driver_package(
            manifest, signature, "release-root", artifacts, policy,
            profile_schema_version=1,
            firmware_version="1.3.0",
            toolchain_version="1.88.0",
            openssl_binary=self.openssl,
        )

    def test_hardware_profile_threats_have_mitigations(self):
        threat_model = THREAT_MODEL.read_text(encoding="utf-8")
        hazards = HAZARDS.read_text(encoding="utf-8")
        for threat in range(1, 11):
            self.assertRegex(threat_model, rf"(?m)^### T{threat} ")
        blocks = re.split(r"(?m)^  - id: ", hazards)[1:]
        self.assertEqual(len(blocks), 10)
        for block in blocks:
            for field in (
                "title:", "assets:", "causes:", "effects:", "prevention:",
                "detection:", "mitigation:", "verification:", "residual_risk:",
            ):
                self.assertIn(field, block)
        for term in (
            "physical HIL", "fail closed", "never imports or executes",
            "cross-device", "anti-downgrade", "synthetic/non-human",
        ):
            self.assertIn(term.lower(), threat_model.lower())

    def test_malicious_profiles_and_driver_tampering_fail_closed(self):
        with tempfile.TemporaryDirectory(prefix="helmet-profile-security-") as directory:
            registry = ProfileRegistry(Path(directory) / "profiles.sqlite3")
            profile = profile_fixture()
            profile["provenance"]["created_by"] = "security-test"
            profile["password"] = "must-never-be-stored"
            with self.assertRaises(ProfileValidationError):
                registry._prepare(profile)

            unknown_field = profile_fixture()
            unknown_field["provenance"]["created_by"] = "security-test"
            unknown_field["unreviewed_activation_command"] = "execute"
            with self.assertRaises(ProfileValidationError):
                registry._prepare(unknown_field)

        manifest, artifacts, policy = self._driver_fixture()
        signature = self._sign(manifest)
        verified = self._verify(manifest, signature, artifacts, policy)
        self.assertEqual(verified.package_sha256, package_digest(artifacts))

        tampered_manifest = copy.deepcopy(manifest)
        tampered_manifest["known_limitations"] = ["substituted after signing"]
        with self.assertRaisesRegex(DriverPolicyError, "signature is invalid"):
            self._verify(tampered_manifest, signature, artifacts, policy)

        tampered_artifacts = {"firmware.bin": b"modified firmware bytes"}
        with self.assertRaisesRegex(DriverPolicyError, "blob hash mismatch"):
            self._verify(manifest, signature, tampered_artifacts, policy)


if __name__ == "__main__":
    unittest.main()
