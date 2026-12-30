from __future__ import annotations

import copy
import json
import tempfile
import tomllib
import unittest
from pathlib import Path

from tools.firmware_matrix import (
    MatrixError,
    PROFILE_BUILDS,
    build_command,
    build_plan,
    build_spdx,
    sha256_file,
    toolchain_fingerprint,
    validate_profile,
    verify_manifest,
    write_build_manifest,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SHA = "a" * 40
EXPECTED_PROFILE_IDS = [
    "esp32s3-devkitc1-v1_1-n8r8-compile-only",
    "nrf52840-dongle-compile-only",
    "nucleo-h753zi-mb1364-compile-only",
    "renode-nrf52840-dk-simulator",
    "rp2040-pico-compile-only",
    "stm32u585ci-compile-only",
    "stm32wl55jc-compile-only",
]


class FirmwareMatrixTests(unittest.TestCase):
    def test_profile_build_matrix_is_deterministic(self):
        first = build_plan(ROOT, SOURCE_SHA)
        second = build_plan(ROOT, SOURCE_SHA)
        self.assertEqual(first, second)
        self.assertEqual([item["profile_id"] for item in first["profiles"]], EXPECTED_PROFILE_IDS)
        self.assertEqual(len(first["profiles"]), 7)
        for profile in first["profiles"]:
            self.assertEqual(profile["physical_status"], "UNVERIFIED")
            self.assertEqual(profile["installed_devices"], [])
            self.assertEqual(profile["driver_ids"], [])
            self.assertEqual(len(profile["profile_sha256"]), 64)
            self.assertEqual(len(profile["profile_source_blob_sha"]), 40)
            self.assertEqual(len(profile["config_sha256"]), 64)
            self.assertEqual(len(profile["cargo_lock_sha256"]), 64)

    def test_firmware_matrix_covers_every_supported_proposal_board(self):
        catalog = json.loads((ROOT / "docs/hardware/supported-matrix.yaml").read_text())
        config = json.loads((ROOT / "firmware/build-matrix.yaml").read_text())
        buildable = {item["build_profile_id"] for item in catalog["profiles"] if item.get("buildable")}
        configured = {item["profile_id"] for item in config["profiles"]}
        self.assertEqual(buildable, configured)
        coverage = json.loads((ROOT / config["source_proposal_coverage"]["map_path"]).read_text())
        section = next(item for item in coverage["delivery_stages"] if item["id"] == 4)
        self.assertIn(935, section["issues"])
        self.assertEqual(config["source_proposal_coverage"]["issue"], 935)
        task_plan = json.loads((ROOT / "docs/plan/tasks/m4-post-1090-firmware.json").read_text())
        task = next(item for item in task_plan["tasks"] if item["issue"] == 935)
        self.assertEqual(config["source_proposal_coverage"]["task_id"], task["id"])
        self.assertEqual(task["status"], "verified")
        self.assertEqual(task["completed_by_pr"], 1548)
        self.assertEqual(task["execution_readiness"], "COMPLETE")

    def test_matrix_pins_target_toolchain_and_feature_set(self):
        profiles = {item["profile_id"]: item for item in build_plan(ROOT, SOURCE_SHA)["profiles"]}
        esp = profiles["esp32s3-devkitc1-v1_1-n8r8-compile-only"]
        self.assertEqual(esp["toolchain"], "esp-1.100.0.0")
        self.assertEqual(esp["cargo_toolchain"], "esp")
        self.assertEqual(esp["toolchain_installer"], "espup")
        self.assertEqual(esp["toolchain_installer_version"], "0.19.0")
        self.assertEqual(esp["build_std_components"], ["core", "alloc"])
        self.assertEqual(esp["target_triple"], "xtensa-esp32s3-none-elf")
        self.assertEqual(esp["cargo_target_kind"], "example")
        self.assertEqual(esp["cargo_target_name"], "no_sensor")
        for profile_id, profile in profiles.items():
            if profile_id != "esp32s3-devkitc1-v1_1-n8r8-compile-only":
                self.assertEqual(profile["toolchain_kind"], "stable")
                self.assertEqual(profile["toolchain_version"], "1.88.0")
                self.assertEqual(profile["cargo_toolchain"], "1.88.0")
            self.assertTrue(profile["features"])
            self.assertTrue(profile["target_triple"])

    def test_cross_builds_are_deterministic_and_use_locked_dependencies(self):
        self.assertEqual(build_plan(ROOT, SOURCE_SHA), build_plan(ROOT, SOURCE_SHA))
        plan = build_plan(ROOT, SOURCE_SHA)
        for profile in plan["profiles"]:
            manifest = ROOT / profile["manifest_path"]
            lockfile = manifest.parent / "Cargo.lock"
            manifest_data = tomllib.loads(manifest.read_text())
            lock_data = tomllib.loads(lockfile.read_text())
            package_name = manifest_data["package"]["name"]
            self.assertIn(package_name, {item["name"] for item in lock_data.get("package", [])})
            command = build_command(ROOT, profile)
            self.assertIn("--locked", command)
            self.assertIn(profile["target_triple"], command)
            if profile["cargo_target_kind"] == "example":
                self.assertEqual(command[command.index("--example") + 1], "no_sensor")
            if profile["profile_id"] == "esp32s3-devkitc1-v1_1-n8r8-compile-only":
                self.assertIn("-Zbuild-std=core,alloc", command)
            if profile["profile_id"] == "rp2040-pico-compile-only":
                locked = tomllib.loads((manifest.parent / "Cargo.lock").read_text())
                fixed = next(item for item in locked["package"] if item["name"] == "fixed")
                self.assertEqual(fixed["version"], "1.30.0")

    def test_unsupported_runtime_emulator_is_reported_not_skipped_silently(self):
        profiles = build_plan(ROOT, SOURCE_SHA)["profiles"]
        for profile in profiles:
            self.assertIn(profile["emulator_status"], {"SUPPORTED", "UNSUPPORTED"})
            self.assertTrue(profile["emulator_reason"].strip())
        renode = next(p for p in profiles if p["profile_id"] == "renode-nrf52840-dk-simulator")
        self.assertEqual(renode["emulator_status"], "SUPPORTED")
        self.assertIn("does not execute", renode["emulator_reason"])
        for profile in profiles:
            if profile["emulator_status"] == "UNSUPPORTED":
                self.assertTrue(profile["emulator_reason"])

    def test_build_command_selects_each_explicit_cargo_target(self):
        profiles = {item["profile_id"]: item for item in build_plan(ROOT, SOURCE_SHA)["profiles"]}
        nrf = build_command(ROOT, profiles["nrf52840-dongle-compile-only"])
        rp = build_command(ROOT, profiles["rp2040-pico-compile-only"])
        wl = build_command(ROOT, profiles["stm32wl55jc-compile-only"])
        self.assertEqual(nrf[nrf.index("--bin") + 1], "no_sensor")
        self.assertEqual(rp[rp.index("--example") + 1], "no_sensor")
        self.assertIn("--lib", wl)

    def test_ci_artifacts_record_source_profile_and_toolchain_sha(self):
        profile = build_plan(ROOT, SOURCE_SHA)["profiles"][0]
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            artifact = output / "firmware.bin"
            artifact.write_bytes(b"synthetic-test-artifact")
            sbom = output / "sbom.spdx.json"
            sbom.write_text('{"spdxVersion":"SPDX-2.3"}\n', encoding="utf-8")
            report = "rustc 1.88.0 (test build)\ncommit-hash: 0123456789abcdef"
            fingerprint = toolchain_fingerprint(profile, report)
            manifest_path = write_build_manifest(
                output, profile, SOURCE_SHA, build_command(ROOT, profile),
                [artifact], sbom, {"repository": "example/helmet", "run_id": "123"},
                toolchain_report=report, toolchain_sha256=fingerprint,
            )
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["source"]["commit_sha"], SOURCE_SHA)
            self.assertEqual(manifest["profile"]["profile_id"], profile["profile_id"])
            self.assertEqual(manifest["profile"]["profile_source_blob_sha"], profile["profile_source_blob_sha"])
            self.assertEqual(manifest["profile"]["emulator"]["status"], profile["emulator_status"])
            self.assertEqual(manifest["build"]["toolchain_sha256"], fingerprint)
            self.assertEqual(manifest["build"]["rustc_report"], report)
            self.assertEqual(manifest["build"]["cargo_lock_sha256"], profile["cargo_lock_sha256"])
            self.assertEqual(manifest["artifacts"][0]["sha256"], sha256_file(artifact))
            self.assertEqual(manifest["sbom"]["sha256"], sha256_file(sbom))
            self.assertEqual(verify_manifest(manifest_path), [])

    def test_manifest_verification_rejects_artifact_tampering(self):
        profile = build_plan(ROOT, SOURCE_SHA)["profiles"][0]
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            artifact = output / "firmware.bin"
            artifact.write_bytes(b"original")
            sbom = output / "sbom.spdx.json"
            sbom.write_text('{"spdxVersion":"SPDX-2.3"}\n', encoding="utf-8")
            report = "rustc test report"
            manifest = write_build_manifest(
                output, profile, SOURCE_SHA, build_command(ROOT, profile),
                [artifact], sbom, {},
                toolchain_report=report,
                toolchain_sha256=toolchain_fingerprint(profile, report),
            )
            artifact.write_bytes(b"tampered")
            self.assertTrue(any("artifact SHA-256 does not match" in item for item in verify_manifest(manifest)))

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
        self.assertEqual(next(item for item in first["packages"] if item["name"] == "dep")["licenseDeclared"], "NOASSERTION")

    def test_nrf52840_profile_remains_compile_only(self):
        profile = next(p for p in build_plan(ROOT, SOURCE_SHA)["profiles"] if p["profile_id"] == "nrf52840-dongle-compile-only")
        self.assertEqual(profile["manifest_path"], "crates/helmet-bsp-nrf52840-dongle/Cargo.toml")
        self.assertEqual(profile["target_triple"], "thumbv7em-none-eabihf")
        self.assertEqual(profile["features"], ["nrf52840-dongle"])
        self.assertEqual(profile["cargo_target_kind"], "bin")
        self.assertEqual(profile["cargo_target_name"], "no_sensor")
        self.assertEqual(profile["physical_status"], "UNVERIFIED")
        self.assertEqual(profile["installed_devices"], [])
        self.assertEqual(profile["driver_ids"], [])

    def test_espup_receives_read_only_github_token_for_release_queries(self):
        workflow = (ROOT / ".github/workflows/firmware-matrix.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("permissions:\n  contents: read", workflow)
        start = workflow.index("name: Install pinned Espressif toolchain and target")
        end = workflow.find("\n      - name:", start)
        step = workflow[start:end if end >= 0 else None]
        self.assertIn("GITHUB_TOKEN: ${{ github.token }}", step)

    def test_firmware_matrix_signing_verification_runs_for_each_release_profile(self):
        workflow = (ROOT / ".github/workflows/firmware-matrix.yml").read_text(encoding="utf-8")
        sign = workflow[workflow.index("  sign:"):]
        self.assertIn("needs: [plan, build]", sign)
        self.assertIn("if: github.event_name != 'pull_request' && github.ref == 'refs/heads/main'", sign)
        self.assertIn("fromJSON(needs.plan.outputs.matrix)", sign)
        self.assertIn("Download unsigned build evidence", sign)
        self.assertIn("Read back uploaded signed profile bundle", sign)

    def test_matrix_rejects_non_verified_or_physical_profiles(self):
        self.assertRaises(MatrixError, build_plan, ROOT, "not-a-commit-sha")
        invalid = copy.deepcopy(PROFILE_BUILDS[0])
        invalid["physical_status"] = "VERIFIED"
        with self.assertRaisesRegex(MatrixError, "physically UNVERIFIED"):
            validate_profile(ROOT, invalid)


if __name__ == "__main__":
    unittest.main()
