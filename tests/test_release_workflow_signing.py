import json
import tempfile
import unittest
from pathlib import Path
import re

import yaml

from tools.release_signing.manifest import ReleaseManifestError, digest_file, sha256_file
from tools.release_signing.policy import SigningPolicyError, load_policy
from tools.release_signing.workflow import (
    create_firmware_signing_inventory,
    create_product_signing_inventory,
    create_signing_inventory,
    verify_signing_inventory,
)


REPOSITORY = "mojtaba-arvin/health-monitoring-helmet"
SOURCE_SHA = "a" * 40
IMAGE_DIGEST = "sha256:" + "b" * 64


def test_env(**overrides):
    env = {
        "RELEASE_SIGNING_MODE": "test",
        "RELEASE_SIGNING_TEST_MODE": "1",
        "GITHUB_REPOSITORY": REPOSITORY,
        "GITHUB_RUN_ID": "123456",
        "GITHUB_REF": "refs/heads/feature/test",
        "GITHUB_SERVER_URL": "https://github.com",
    }
    env.update(overrides)
    return env


def generic_input():
    return {
        "repository": REPOSITORY,
        "source_sha": SOURCE_SHA,
        "workflow": ".github/workflows/product-release.yml",
        "ref": "refs/heads/main",
        "invocation_id": f"https://github.com/{REPOSITORY}/actions/runs/123456",
        "builder_id": "https://github.com/actions/runner-images",
        "toolchain": {"cosign": "v3.1.7", "syft": "v1.58.0"},
        "started_on": "2026-12-26T12:00:00Z",
        "finished_on": "2026-12-26T12:00:01Z",
        "artifacts": [
            {
                "name": "container-image",
                "kind": "oci-image",
                "subject": f"ghcr.io/{REPOSITORY}@{IMAGE_DIGEST}",
            },
            {
                "name": "release-manifest",
                "kind": "release-manifest",
                "subject": "release-manifest.json",
            },
            {"name": "image-sbom", "kind": "sbom", "subject": "image.sbom.spdx.json"},
        ],
    }


class FakeCosignClient:
    def __init__(self):
        self.calls = []

    def verify_blob(self, artifact_path, *, bundle_path, identity, issuer):
        self.calls.append(("blob", Path(artifact_path), Path(bundle_path), identity, issuer))

    def verify_oci_image(self, image_ref, *, payload_path, bundle_path, identity, issuer):
        self.calls.append(("image", image_ref, Path(payload_path), Path(bundle_path), identity, issuer))


class ReleaseWorkflowSigningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.policy = load_policy()

    def tearDown(self):
        self.temp.cleanup()

    def _write_product_files(self, root):
        root.mkdir(parents=True, exist_ok=True)
        release_manifest = {
            "source": {
                "repository": f"https://github.com/{REPOSITORY}",
                "commit": SOURCE_SHA,
            },
            "oci": {
                "image": f"ghcr.io/{REPOSITORY}:1.2.3",
                "digest": IMAGE_DIGEST,
            },
        }
        (root / "release-manifest.json").write_text(
            json.dumps(release_manifest), encoding="utf-8"
        )
        (root / "image.sbom.spdx.json").write_text(
            json.dumps({"spdxVersion": "SPDX-2.3", "packages": []}),
            encoding="utf-8",
        )
        return root / "release-manifest.json", root / "image.sbom.spdx.json"

    def test_test_mode_creates_explicit_test_only_inventory(self):
        root = self.root / "generic"
        root.mkdir()
        (root / "release-manifest.json").write_text(
            json.dumps({
                "source": {"repository": f"https://github.com/{REPOSITORY}", "commit": SOURCE_SHA},
                "oci": {"image": f"ghcr.io/{REPOSITORY}:1.2.3", "digest": IMAGE_DIGEST},
            }),
            encoding="utf-8",
        )
        (root / "image.sbom.spdx.json").write_text('{"spdxVersion":"SPDX-2.3","packages":[]}', encoding="utf-8")

        result = create_signing_inventory(
            generic_input(), root, env=test_env(), policy=self.policy
        )

        manifest = json.loads((root / "release-signing.json").read_text(encoding="utf-8"))
        sidecar = json.loads((root / "release-signing.json.signature.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "test-only")
        self.assertEqual(manifest["source_sha"], SOURCE_SHA)
        self.assertEqual(len(manifest["artifacts"]), 4)
        self.assertTrue(all(item["signature"]["status"] == "test-only" for item in manifest["artifacts"]))
        self.assertEqual(sidecar["status"], "test-only")
        self.assertFalse((root / "bundles" / "container-image.sigstore.json").exists())

    def test_test_only_inventory_cannot_pass_production_verification(self):
        root = self.root / "test-only"
        root.mkdir()
        (root / "release-manifest.json").write_text(
            json.dumps({
                "source": {"repository": f"https://github.com/{REPOSITORY}", "commit": SOURCE_SHA},
                "oci": {"image": f"ghcr.io/{REPOSITORY}:1.2.3", "digest": IMAGE_DIGEST},
            }),
            encoding="utf-8",
        )
        (root / "image.sbom.spdx.json").write_text('{"spdxVersion":"SPDX-2.3","packages":[]}', encoding="utf-8")
        create_signing_inventory(generic_input(), root, env=test_env(), policy=self.policy)
        with self.assertRaises((ReleaseManifestError, ValueError)):
            verify_signing_inventory(
                root / "release-signing.json",
                root / "release-signing.json.signature.json",
                expected_source_sha=SOURCE_SHA,
                expected_repository=REPOSITORY,
                policy=self.policy,
                cosign_client=FakeCosignClient(),
            )

    def test_product_helper_binds_image_digest_and_source_sha(self):
        source = self.root / "product-input"
        release_manifest, sbom = self._write_product_files(source)
        output = self.root / "product-signed"
        image_ref = f"ghcr.io/{REPOSITORY}@{IMAGE_DIGEST}"
        result = create_product_signing_inventory(
            release_manifest, sbom, image_ref, output, env=test_env(), policy=self.policy
        )
        manifest = json.loads((output / "release-signing.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "test-only")
        self.assertEqual(manifest["source_sha"], SOURCE_SHA)
        self.assertEqual(
            next(item for item in manifest["artifacts"] if item["kind"] == "oci-image")["subject"],
            image_ref,
        )

    def test_product_helper_rejects_mismatched_image_digest(self):
        source = self.root / "product-mismatch"
        release_manifest, sbom = self._write_product_files(source)
        with self.assertRaises(ValueError):
            create_product_signing_inventory(
                release_manifest,
                sbom,
                f"ghcr.io/{REPOSITORY}@sha256:{'c' * 64}",
                self.root / "bad-product",
                env=test_env(),
                policy=self.policy,
            )

    def test_firmware_helper_binds_source_sbom_profile_and_physical_status(self):
        source = self.root / "firmware-input"
        (source / "artifacts").mkdir(parents=True)
        firmware = source / "artifacts" / "firmware.bin"
        firmware.write_bytes(b"firmware-image")
        sbom = source / "sbom.spdx.json"
        sbom.write_text('{"spdxVersion":"SPDX-2.3","packages":[]}', encoding="utf-8")
        build_manifest = {
            "schema_version": 1,
            "source": {"repository": REPOSITORY, "commit_sha": SOURCE_SHA},
            "profile": {
                "profile_id": "simulator-profile",
                "physical_status": "UNVERIFIED",
                "installed_devices": [],
                "driver_ids": [],
            },
            "build": {
                "locked": True,
                "result": "passed",
                "toolchain": "rustc 1.90.0",
                "target_triple": "x86_64-unknown-linux-gnu",
            },
            "verification": {"physical_acceptance": "not_claimed"},
            "sbom": {"path": "sbom.spdx.json", "sha256": sha256_file(sbom)},
            "artifacts": [{"path": "artifacts/firmware.bin", "sha256": sha256_file(firmware)}],
        }
        manifest_path = source / "build-manifest.json"
        manifest_path.write_text(json.dumps(build_manifest), encoding="utf-8")

        output = self.root / "firmware-signed"
        result = create_firmware_signing_inventory(
            manifest_path, output, env=test_env(), policy=self.policy
        )
        inventory = json.loads((output / "release-signing.json").read_text(encoding="utf-8"))
        disposition = inventory["profile_dispositions"][0]
        self.assertEqual(result["status"], "test-only")
        self.assertEqual(disposition["profile"], "simulator-profile")
        self.assertEqual(disposition["status"], "test-only")
        self.assertEqual(disposition["physical_status"], "UNVERIFIED")
        self.assertTrue((output / "artifacts" / "firmware.bin").is_file())

    def test_firmware_helper_rejects_physical_acceptance_claim(self):
        source = self.root / "firmware-invalid"
        (source / "artifacts").mkdir(parents=True)
        firmware = source / "artifacts" / "firmware.bin"
        firmware.write_bytes(b"firmware-image")
        sbom = source / "sbom.spdx.json"
        sbom.write_text('{"spdxVersion":"SPDX-2.3","packages":[]}', encoding="utf-8")
        build_manifest = {
            "source": {"repository": REPOSITORY, "commit_sha": SOURCE_SHA},
            "profile": {
                "profile_id": "simulator-profile",
                "physical_status": "ACCEPTED",
                "installed_devices": [],
                "driver_ids": [],
            },
            "build": {"locked": True, "result": "passed", "toolchain": "rustc", "target_triple": "x86_64"},
            "verification": {"physical_acceptance": "passed"},
            "sbom": {"path": "sbom.spdx.json", "sha256": sha256_file(sbom)},
            "artifacts": [{"path": "artifacts/firmware.bin", "sha256": sha256_file(firmware)}],
        }
        manifest_path = source / "build-manifest.json"
        manifest_path.write_text(json.dumps(build_manifest), encoding="utf-8")
        with self.assertRaises(ValueError):
            create_firmware_signing_inventory(
                manifest_path, self.root / "firmware-invalid-signed", env=test_env(), policy=self.policy
            )

    def test_production_verification_checks_inventory_artifacts_and_provenance(self):
        root = self.root / "production-shaped"
        root.mkdir()
        (root / "release-manifest.json").write_text(
            json.dumps({
                "source": {"repository": f"https://github.com/{REPOSITORY}", "commit": SOURCE_SHA},
                "oci": {"image": f"ghcr.io/{REPOSITORY}:1.2.3", "digest": IMAGE_DIGEST},
            }),
            encoding="utf-8",
        )
        (root / "image.sbom.spdx.json").write_text('{"spdxVersion":"SPDX-2.3","packages":[]}', encoding="utf-8")
        create_signing_inventory(generic_input(), root, env=test_env(), policy=self.policy)

        manifest_path = root / "release-signing.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        identity = next(value for value in self.policy.allowed_identities if ".github/workflows/product-release.yml@" in value)
        issuer = self.policy.oidc_issuer
        for record in manifest["artifacts"]:
            bundle_rel = f"bundles/{record['name']}.sigstore.json"
            bundle = root / bundle_rel
            bundle.parent.mkdir(parents=True, exist_ok=True)
            bundle.write_bytes(f"fake-bundle:{record['name']}".encode("utf-8"))
            signature = {
                "status": "signed",
                "method": "cosign-keyless",
                "subject_digest": record["digest"],
                "bundle": bundle_rel,
                "bundle_sha256": sha256_file(bundle),
                "identity": identity,
                "oidc_issuer": issuer,
            }
            if record["kind"] == "oci-image":
                signature["payload"] = record["signature"]["payload"]
                signature["payload_sha256"] = record["signature"]["payload_sha256"]
            record["signature"] = signature
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        inventory_bundle_rel = "bundles/release-signing-inventory.sigstore.json"
        inventory_bundle = root / inventory_bundle_rel
        inventory_bundle.parent.mkdir(parents=True, exist_ok=True)
        inventory_bundle.write_bytes(b"fake-inventory-bundle")
        inventory_signature = {
            "status": "signed",
            "method": "cosign-keyless",
            "subject_digest": digest_file(manifest_path),
            "bundle": inventory_bundle_rel,
            "bundle_sha256": sha256_file(inventory_bundle),
            "identity": identity,
            "oidc_issuer": issuer,
        }
        sidecar = root / "release-signing.json.signature.json"
        sidecar.write_text(json.dumps(inventory_signature), encoding="utf-8")

        fake = FakeCosignClient()
        result = verify_signing_inventory(
            manifest_path,
            sidecar,
            expected_source_sha=SOURCE_SHA,
            expected_repository=REPOSITORY,
            policy=self.policy,
            cosign_client=fake,
        )
        self.assertEqual(result["status"], "verified")
        self.assertEqual(len(fake.calls), 5)

    def test_test_mode_requires_explicit_opt_in(self):
        root = self.root / "no-test-opt-in"
        root.mkdir()
        (root / "release-manifest.json").write_text(
            json.dumps({
                "source": {"repository": f"https://github.com/{REPOSITORY}", "commit": SOURCE_SHA},
                "oci": {"image": f"ghcr.io/{REPOSITORY}:1.2.3", "digest": IMAGE_DIGEST},
            }),
            encoding="utf-8",
        )
        (root / "image.sbom.spdx.json").write_text('{"spdxVersion":"SPDX-2.3","packages":[]}', encoding="utf-8")
        with self.assertRaises(SigningPolicyError):
            create_signing_inventory(
                generic_input(),
                root,
                env=test_env(RELEASE_SIGNING_TEST_MODE="0"),
                policy=self.policy,
            )


    def test_product_release_workflow_signs_and_read_back_verifies_only_new_releases(self):
        root = Path(__file__).resolve().parents[1]
        workflow = yaml.safe_load((root / ".github" / "workflows" / "product-release.yml").read_text(encoding="utf-8"))
        job = workflow["jobs"]["release"]
        self.assertEqual(job["permissions"]["id-token"], "write")
        steps = job["steps"]
        uses = [step.get("uses", "") for step in steps]
        names = {step.get("name", ""): step for step in steps}
        self.assertTrue(any(value.startswith("sigstore/cosign-installer@") for value in uses))
        self.assertTrue(any(value.startswith("anchore/sbom-action@") for value in uses))
        self.assertIn("Verify protected mainline commit signature before new release signing", names)
        self.assertIn("Create and verify signed release inventory", names)
        self.assertIn("Verify existing release signing evidence or report legacy unsigned", names)
        self.assertIn("Legacy unsigned", names["Verify existing release signing evidence or report legacy unsigned"]["run"])
        self.assertIn("workflow verify", names["Publish GitHub Release and verify title/tag identity"]["run"])
        self.assertIn("release-signing-evidence.tar.gz", names["Publish GitHub Release and verify title/tag identity"]["run"])

    def test_firmware_pull_request_build_never_receives_oidc_or_attestation_permissions(self):
        root = Path(__file__).resolve().parents[1]
        workflow = yaml.safe_load((root / ".github" / "workflows" / "firmware-matrix.yml").read_text(encoding="utf-8"))
        build = workflow["jobs"]["build"]
        sign = workflow["jobs"]["sign"]
        self.assertNotIn("id-token", build["permissions"])
        self.assertNotIn("attestations", build["permissions"])
        self.assertEqual(sign["permissions"]["id-token"], "write")
        self.assertEqual(sign["permissions"]["attestations"], "write")
        self.assertIn("refs/heads/main", sign["if"])
        build_steps = build["steps"]
        sign_steps = sign["steps"]
        self.assertFalse(any("attest-build-provenance" in step.get("uses", "") for step in build_steps))
        self.assertTrue(any("attest-build-provenance" in step.get("uses", "") for step in sign_steps))
        self.assertTrue(any(step.get("name") == "Verify protected mainline commit signature" for step in sign_steps))
        readback = next(step for step in sign_steps if step.get("name") == "Verify read-back profile signatures and provenance")
        self.assertIn("workflow verify", readback["run"])
        build_upload = next(step for step in build_steps if "upload-artifact" in step.get("uses", ""))
        signed_upload = next(step for step in sign_steps if "upload-artifact" in step.get("uses", ""))
        self.assertIn("firmware-build-", build_upload["with"]["name"])
        self.assertIn("firmware-signed-", signed_upload["with"]["name"])

    def test_release_signing_actions_are_pinned_to_full_commit_shas(self):
        root = Path(__file__).resolve().parents[1]
        workflows = [
            yaml.safe_load((root / ".github" / "workflows" / name).read_text(encoding="utf-8"))
            for name in ("product-release.yml", "firmware-matrix.yml")
        ]
        for workflow in workflows:
            jobs = workflow["jobs"]
            for job in jobs.values():
                for step in job.get("steps", []):
                    uses = step.get("uses", "")
                    if uses.startswith(("sigstore/cosign-installer@", "actions/download-artifact@", "anchore/sbom-action@")):
                        self.assertRegex(uses, r"^[^@]+@[0-9a-f]{40}$")

    def test_firmware_signing_paths_trigger_the_matrix_workflow(self):
        root = Path(__file__).resolve().parents[1]
        workflow = yaml.safe_load((root / ".github" / "workflows" / "firmware-matrix.yml").read_text(encoding="utf-8"))
        triggers = workflow.get("on", workflow.get(True))
        pull_paths = triggers["pull_request"]["paths"]
        push_paths = triggers["push"]["paths"]
        for path in ("tools/release_signing/**", "docs/security/release-signing.md", "tests/test_release_workflow_signing.py"):
            self.assertIn(path, pull_paths)
            self.assertIn(path, push_paths)


    def test_unsupported_profile_requires_reason_and_is_never_marked_signed(self):
        root = self.root / "unsupported-profile"
        root.mkdir()
        (root / "release-manifest.json").write_text(
            json.dumps({
                "source": {"repository": f"https://github.com/{REPOSITORY}", "commit": SOURCE_SHA},
                "oci": {"image": f"ghcr.io/{REPOSITORY}:1.2.3", "digest": IMAGE_DIGEST},
            }),
            encoding="utf-8",
        )
        (root / "image.sbom.spdx.json").write_text('{"spdxVersion":"SPDX-2.3","packages":[]}', encoding="utf-8")
        document = generic_input()
        document["profile_dispositions"] = [
            {"profile": "unqualified-board", "status": "unsupported", "reason": "No qualified compile target or signed firmware artifact exists."}
        ]
        result = create_signing_inventory(document, root, env=test_env(), policy=self.policy)
        manifest = json.loads((root / "release-signing.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "test-only")
        self.assertEqual(manifest["profile_dispositions"][0]["status"], "unsupported")
        self.assertTrue(manifest["profile_dispositions"][0]["reason"])
        self.assertFalse(any(item.get("profile") == "unqualified-board" and item["kind"] == "firmware" for item in manifest["artifacts"]))

    def test_unsupported_profile_without_reason_is_rejected(self):
        root = self.root / "unsupported-profile-no-reason"
        root.mkdir()
        (root / "release-manifest.json").write_text(
            json.dumps({
                "source": {"repository": f"https://github.com/{REPOSITORY}", "commit": SOURCE_SHA},
                "oci": {"image": f"ghcr.io/{REPOSITORY}:1.2.3", "digest": IMAGE_DIGEST},
            }),
            encoding="utf-8",
        )
        (root / "image.sbom.spdx.json").write_text('{"spdxVersion":"SPDX-2.3","packages":[]}', encoding="utf-8")
        document = generic_input()
        document["profile_dispositions"] = [{"profile": "unqualified-board", "status": "unsupported"}]
        with self.assertRaises(ValueError):
            create_signing_inventory(document, root, env=test_env(), policy=self.policy)


if __name__ == "__main__":
    unittest.main()
