from __future__ import annotations

import base64
import hashlib
import unittest

from gateway.firmware_artifacts import (
    FirmwareArtifactError,
    canonical_signed_payload,
    verify_firmware_artifact,
)


class FirmwareArtifactTests(unittest.TestCase):
    def setUp(self) -> None:
        self.artifact = b"firmware-image-v8"
        self.manifest = {
            "schema_version": 1,
            "board_id": "board-a",
            "profile_id": "profile-a",
            "mcu_id": "mcu-a",
            "bootloader_version": "1.2.0",
            "driver_set_sha256": "a" * 64,
            "firmware_version": 8,
            "artifact_sha256": hashlib.sha256(self.artifact).hexdigest(),
            "signature": base64.b64encode(b"signature").decode("ascii"),
        }
        self.target = {
            "board_id": "board-a",
            "profile_id": "profile-a",
            "mcu_id": "mcu-a",
            "bootloader_version": "1.2.0",
            "driver_set_sha256": "a" * 64,
        }

    def test_valid_manifest_requires_injected_signature_verifier(self) -> None:
        signed_payloads: list[bytes] = []

        def verifier(payload: bytes, signature: bytes) -> bool:
            signed_payloads.append(payload)
            return signature == b"signature"

        result = verify_firmware_artifact(
            self.manifest, self.artifact, self.target, 7, verifier
        )
        self.assertEqual(result.artifact_sha256, self.manifest["artifact_sha256"])
        self.assertEqual(signed_payloads, [canonical_signed_payload(self.manifest)])

    def test_missing_signature_verifier_fails_closed(self) -> None:
        with self.assertRaisesRegex(FirmwareArtifactError, "no trusted"):
            verify_firmware_artifact(
                self.manifest, self.artifact, self.target, 7, None
            )

    def test_invalid_signature_fails_closed(self) -> None:
        with self.assertRaisesRegex(FirmwareArtifactError, "signature verification"):
            verify_firmware_artifact(
                self.manifest, self.artifact, self.target, 7,
                lambda _payload, _signature: False,
            )

    def test_artifact_tampering_is_rejected_before_signature_check(self) -> None:
        called = False

        def verifier(_payload: bytes, _signature: bytes) -> bool:
            nonlocal called
            called = True
            return True

        with self.assertRaisesRegex(FirmwareArtifactError, "digest mismatch"):
            verify_firmware_artifact(
                self.manifest, b"tampered", self.target, 7, verifier
            )
        self.assertFalse(called)

    def test_downgrade_and_replay_are_rejected(self) -> None:
        for current_version in (8, 9):
            with self.subTest(current_version=current_version):
                with self.assertRaisesRegex(FirmwareArtifactError, "downgrade"):
                    verify_firmware_artifact(
                        self.manifest, self.artifact, self.target,
                        current_version, lambda _payload, _signature: True,
                    )

    def test_wrong_board_profile_or_bootloader_is_rejected(self) -> None:
        for key, value in (
            ("board_id", "other-board"),
            ("profile_id", "other-profile"),
            ("bootloader_version", "9.9.9"),
            ("driver_set_sha256", "b" * 64),
        ):
            with self.subTest(key=key):
                target = dict(self.target)
                target[key] = value
                with self.assertRaisesRegex(FirmwareArtifactError, "target mismatch"):
                    verify_firmware_artifact(
                        self.manifest, self.artifact, target, 7,
                        lambda _payload, _signature: True,
                    )


if __name__ == "__main__":
    unittest.main()
