from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from tools.firmware_matrix import (
    MatrixError,
    PROFILE_BUILDS,
    build_plan,
    build_spdx,
    sha256_file,
    validate_profile,
    verify_manifest,
    write_build_manifest,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SHA = "a" * 40


class FirmwareMatrixTests(unittest.TestCase):
    def test_profile_build_matrix_is_deterministic(self):
        first = build_plan(ROOT, SOURCE_SHA)
        second = build_plan(ROOT, SOURCE_SHA)
        self.assertEqual(first, second)
        self.assertEqual(
            [item["profile_id"] for item in first["profiles"]],
            ["nrf52840-dongle-compile-only", "renode-nrf52840-dk-simulator", "stm32u585ci-compile-only"],
        )
        for profile in first["profiles"]:
            self.assertEqual(profile["physical_status"], "UNVERIFIED")
            self.assertEqual(profile["installed_devices"], [])
            self.assertEqual(profile["driver_ids"], [])
            self.assertEqual(len(profile["profile_sha256"]), 64)
            self.assertEqual(len(profile["config_sha256"]), 64)
            self.assertEqual(len(profile["cargo_lock_sha256"]), 64)

    def test_firmware_artifacts_bind_profile_and_provenance(self):
        profile = build_plan(ROOT, SOURCE_SHA)["profiles"][0]
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            artifact = output / "no_sensor"
            artifact.write_bytes(b"synthetic-test-artifact")
            sbom = output / "sbom.spdx.json"
            sbom.write_text('{"spdxVersion":"SPDX-2.3"}\n', encoding="utf-8")
            manifest_path = write_build_manifest(
                output,
                profile,
                SOURCE_SHA,
                ["cargo", "+1.88.0", "build", "--locked"],
                [artifact],
                sbom,
                {"repository": "example/helmet", "run_id": "123"},
            )
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["source"]["commit_sha"], SOURCE_SHA)
            self.assertEqual(manifest["profile"]["profile_id"], profile["profile_id"])
            self.assertEqual(
                manifest["profile"]["configuration_sha256"], profile["config_sha256"]
            )
            self.assertEqual(manifest["profile"]["physical_status"], "UNVERIFIED")
            self.assertEqual(manifest["profile"]["installed_devices"], [])
            self.assertEqual(manifest["build"]["cargo_lock_sha256"], profile["cargo_lock_sha256"])
            self.assertEqual(manifest["artifacts"][0]["sha256"], sha256_file(artifact))
            self.assertEqual(manifest["sbom"]["sha256"], sha256_file(sbom))
            self.assertEqual(verify_manifest(manifest_path), [])

    def test_spdx_sbom_is_deterministic_and_preserves_dependency_edges(self):
        metadata = {
            "packages": [
                {"id": "root 0.1.0", "name": "root", "version": "0.1.0", "source": None, "license": "MPL-2.0"},
                {"id": "dep 1.2.3", "name": "dep", "version": "1.2.3", "source": "registry+https://example.invalid", "license": None},
            ],
            "resolve": {
                "root": "root 0.1.0",
                "nodes": [
                    {"id": "root 0.1.0", "deps": [{"pkg": "dep 1.2.3"}]},
                    {"id": "dep 1.2.3", "deps": []},
                ],
            },
        }
        first = build_spdx(metadata, "2026-12-01T00:00:00Z")
        second = build_spdx(metadata, "2026-12-01T00:00:00Z")
        self.assertEqual(first, second)
        self.assertEqual(first["spdxVersion"], "SPDX-2.3")
        self.assertEqual(len(first["packages"]), 2)
        self.assertTrue(any(item["relationshipType"] == "DEPENDS_ON" for item in first["relationships"]))
        self.assertEqual(
            next(item for item in first["packages"] if item["name"] == "dep")["licenseDeclared"],
            "NOASSERTION",
        )

    def test_manifest_verification_rejects_artifact_tampering(self):
        profile = build_plan(ROOT, SOURCE_SHA)["profiles"][0]
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            artifact = output / "firmware.bin"
            artifact.write_bytes(b"original")
            sbom = output / "sbom.spdx.json"
            sbom.write_text('{"spdxVersion":"SPDX-2.3"}\n', encoding="utf-8")
            manifest = write_build_manifest(
                output, profile, SOURCE_SHA, ["cargo", "build"], [artifact], sbom, {}
            )
            artifact.write_bytes(b"tampered")
            self.assertTrue(
                any("SHA-256 does not match" in item for item in verify_manifest(manifest))
            )

    def test_firmware_matrix_registers_nrf52840_dongle_compile_only_profile(self):
        profile = next(
            item for item in build_plan(ROOT, SOURCE_SHA)["profiles"]
            if item["profile_id"] == "nrf52840-dongle-compile-only"
        )
        self.assertEqual(profile["manifest_path"], "crates/helmet-bsp-nrf52840-dongle/Cargo.toml")
        self.assertEqual(profile["target_triple"], "thumbv7em-none-eabihf")
        self.assertEqual(profile["toolchain"], "1.88.0")
        self.assertEqual(profile["features"], ["nrf52840-dongle"])
        self.assertEqual(profile["artifact_glob"], "target/thumbv7em-none-eabihf/release/no_sensor")
        self.assertEqual(profile["build_kind"], "bsp-example-binary")
        self.assertEqual(profile["physical_status"], "UNVERIFIED")
        self.assertEqual(profile["installed_devices"], [])
        self.assertEqual(profile["driver_ids"], [])

    def test_firmware_matrix_build_command_targets_no_sensor_example(self):
        profile = next(
            item for item in build_plan(ROOT, SOURCE_SHA)["profiles"]
            if item["profile_id"] == "nrf52840-dongle-compile-only"
        )
        self.assertEqual(profile["manifest_path"], "crates/helmet-bsp-nrf52840-dongle/Cargo.toml")
        self.assertEqual(profile["target_triple"], "thumbv7em-none-eabihf")
        self.assertEqual(profile["features"], ["nrf52840-dongle"])
        self.assertEqual(profile["artifact_glob"], "target/thumbv7em-none-eabihf/release/no_sensor")
        self.assertEqual(profile["build_kind"], "bsp-example-binary")

    def test_matrix_rejects_non_verified_or_physical_profiles(self):
        self.assertRaises(MatrixError, build_plan, ROOT, "not-a-commit-sha")
        invalid = copy.deepcopy(PROFILE_BUILDS[0])
        invalid["physical_status"] = "VERIFIED"
        with self.assertRaisesRegex(MatrixError, "physically UNVERIFIED"):
            validate_profile(ROOT, invalid)


if __name__ == "__main__":
    unittest.main()
