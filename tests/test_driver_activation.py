from __future__ import annotations

import hashlib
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


def fixture(artifact: bytes):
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
        "known_limitations": ["Test fixture only."],
    }
    artifacts = {"firmware.bin": artifact}
    return manifest, artifacts


class DriverActivationAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.openssl = shutil.which("openssl")
        if cls.openssl is None:
            raise unittest.SkipTest("OpenSSL is required for Ed25519 acceptance tests")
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

    def sign(self, manifest):
        _, canonical = canonical_manifest(manifest)
        with tempfile.TemporaryDirectory(prefix="helmet-driver-acceptance-") as directory:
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

    def policy(self, manifest, artifacts, *, trust_roots=None, package_hash=None):
        pin = DriverPackagePin(
            driver_id=manifest["driver_id"],
            version=manifest["version"],
            source_revision=manifest["source"]["revision"],
            package_sha256=package_hash or package_digest(artifacts),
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
        return DriverTrustPolicy(
            trust_roots={root.key_id: root} if trust_roots is None else trust_roots,
            package_pins={(pin.driver_id, pin.version): pin},
            minimum_versions={pin.driver_id: pin.version},
        )

    def test_untrusted_driver_fails_closed(self):
        manifest, artifacts = fixture(b"trusted package")
        policy = self.policy(manifest, artifacts, trust_roots={})
        with self.assertRaisesRegex(DriverPolicyError, "unknown or revoked"):
            verify_driver_package(
                manifest, b"", "release-root", artifacts, policy,
                profile_schema_version=1, firmware_version="1.3.0",
                toolchain_version="1.88.0", openssl_binary=self.openssl,
            )

    def test_driver_artifact_hash_and_policy_are_enforced(self):
        artifact = b"trusted package"
        manifest, artifacts = fixture(artifact)
        policy = self.policy(manifest, artifacts)
        signature = self.sign(manifest)
        verified = verify_driver_package(
            manifest, signature, "release-root", artifacts, policy,
            profile_schema_version=1, firmware_version="1.3.0",
            toolchain_version="1.88.0", openssl_binary=self.openssl,
        )
        self.assertEqual(verified.package_sha256, package_digest(artifacts))

        altered = {"firmware.bin": b"modified package"}
        with self.assertRaisesRegex(DriverPolicyError, "blob hash mismatch"):
            verify_driver_package(
                manifest, signature, "release-root", altered, policy,
                profile_schema_version=1, firmware_version="1.3.0",
                toolchain_version="1.88.0", openssl_binary=self.openssl,
            )

        wrong_pin = self.policy(manifest, artifacts, package_hash="f" * 64)
        with self.assertRaisesRegex(DriverPolicyError, "package digest differs"):
            verify_driver_package(
                manifest, signature, "release-root", artifacts, wrong_pin,
                profile_schema_version=1, firmware_version="1.3.0",
                toolchain_version="1.88.0", openssl_binary=self.openssl,
            )


if __name__ == "__main__":
    unittest.main()
