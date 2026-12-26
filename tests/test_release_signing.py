"""Release-signing policy, provenance, manifest, and offline verification contracts."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.release_signing import (
    CosignClient,
    CosignCommandError,
    ProvenanceError,
    ReleaseManifestError,
    SigningMode,
    SigningPolicyError,
    TestOnlySigner,
    build_release_manifest,
    create_provenance,
    digest_file,
    load_policy,
    resolve_signing_config,
    sha256_file,
    validate_release_manifest,
    verify_mainline_commit_record,
    verify_manifest_signatures,
    verify_provenance,
    verify_trusted_root,
)


ROOT = Path(__file__).resolve().parents[1]
POLICY = load_policy(repo_root=ROOT)
SOURCE_SHA = "a" * 40
SBOM_DIGEST = "sha256:" + "b" * 64
IMAGE_DIGEST = "sha256:" + "c" * 64
PRODUCT_RELEASE_IDENTITY = (
    "https://github.com/mojtaba-arvin/health-monitoring-helmet/"
    ".github/workflows/product-release.yml@refs/heads/main"
)
OIDC_ISSUER = "https://token.actions.githubusercontent.com"


class FakeCosignRunner:
    def __init__(self, *, fail_subcommand=None, version="GitVersion: v3.1.7"):
        self.commands = []
        self.fail_subcommand = fail_subcommand
        self.version = version

    def __call__(self, command, **kwargs):
        self.commands.append((list(command), kwargs))
        if command[1] == "version":
            return SimpleNamespace(returncode=0, stdout=self.version, stderr="")
        if command[1] in ("sign-blob", "sign") and "--bundle" in command:
            bundle = Path(command[command.index("--bundle") + 1])
            bundle.parent.mkdir(parents=True, exist_ok=True)
            bundle.write_text('{"mediaType":"application/vnd.dev.sigstore.bundle+json"}', encoding="utf-8")
        if command[1] == self.fail_subcommand:
            return SimpleNamespace(returncode=1, stdout="", stderr="PRIVATE_KEY=must-not-be-echoed")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


class FakeVerifier:
    def __init__(self):
        self.calls = []

    def verify_blob(self, artifact, **kwargs):
        self.calls.append(("blob", Path(artifact), kwargs))

    def verify_blob_with_key(self, artifact, **kwargs):
        self.calls.append(("blob-key", Path(artifact), kwargs))

    def verify_oci_image(self, image, **kwargs):
        self.calls.append(("image", image, kwargs))

    def verify_oci_image_with_key(self, image, **kwargs):
        self.calls.append(("image-key", image, kwargs))


class ReleaseSigningTests(unittest.TestCase):
    def make_mainline_record(self, sha=SOURCE_SHA, verified=True, reason="valid"):
        return {
            "sha": sha,
            "commit": {
                "verification": {
                    "verified": verified,
                    "reason": reason,
                    "signature": "-----BEGIN PGP SIGNATURE-----\nfixture",
                    "payload": "tree fixture\nparent fixture",
                    "verified_at": "2026-12-26T17:00:00Z",
                }
            },
        }

    def make_provenance(self):
        return create_provenance(
            repository="mojtaba-arvin/health-monitoring-helmet",
            source_sha=SOURCE_SHA,
            workflow=".github/workflows/product-release.yml",
            ref="refs/heads/main",
            invocation_id="run-12345/attempt-1",
            builder_id="https://github.com/actions/runner",
            toolchain={"cosign": "3.1.7", "buildx": "0.17.1", "python": "3.12.2"},
            sbom_digest=SBOM_DIGEST,
            artifacts=[{"name": "helmet-image", "digest": IMAGE_DIGEST}],
            started_on="2026-12-26T17:00:00Z",
            finished_on="2026-12-26T17:02:00Z",
        )

    def make_signed_file_manifest(self, root):
        artifact = root / "release-manifest.json"
        artifact.write_text('{"version":"1.2.3","source_sha":"' + SOURCE_SHA + '"}', encoding="utf-8")
        bundle = root / "bundles" / "release-manifest.sigstore.json"
        bundle.parent.mkdir(parents=True, exist_ok=True)
        bundle.write_text('{"bundle":"fixture"}', encoding="utf-8")
        firmware = root / "firmware-bundle.zip"
        firmware.write_bytes(b"synthetic firmware release bundle")
        image_ref = "ghcr.io/mojtaba-arvin/health-monitoring-helmet@" + IMAGE_DIGEST
        image_payload = root / "bundles" / "helmet-image.digest.txt"
        image_payload.write_text(image_ref + "\n", encoding="utf-8")
        image_bundle = root / "bundles" / "helmet-image.sigstore.json"
        image_bundle.write_text('{"bundle":"image-fixture"}', encoding="utf-8")
        records = [
            {
                "name": "release-manifest",
                "kind": "release-manifest",
                "subject": "release-manifest.json",
                "digest": digest_file(artifact),
                "signature": {
                    "status": "signed",
                    "method": "cosign-keyless",
                    "subject_digest": digest_file(artifact),
                    "bundle": "bundles/release-manifest.sigstore.json",
                    "bundle_sha256": sha256_file(bundle),
                    "identity": PRODUCT_RELEASE_IDENTITY,
                    "oidc_issuer": OIDC_ISSUER,
                },
            },
            {
                "name": "helmet-image",
                "kind": "oci-image",
                "subject": image_ref,
                "digest": IMAGE_DIGEST,
                "signature": {
                    "status": "signed",
                    "method": "cosign-keyless",
                    "subject_digest": IMAGE_DIGEST,
                    "payload": "bundles/helmet-image.digest.txt",
                    "payload_sha256": sha256_file(image_payload),
                    "bundle": "bundles/helmet-image.sigstore.json",
                    "bundle_sha256": sha256_file(image_bundle),
                    "identity": PRODUCT_RELEASE_IDENTITY,
                    "oidc_issuer": OIDC_ISSUER,
                },
            },
            {
                "name": "firmware-bundle",
                "kind": "firmware",
                "subject": "firmware-bundle.zip",
                "digest": digest_file(firmware),
                "signature": {
                    "status": "unsigned",
                    "reason": "No firmware bundle is published by the current product-release workflow.",
                },
            },
        ]
        return build_release_manifest(
            repository="mojtaba-arvin/health-monitoring-helmet",
            source_sha=SOURCE_SHA,
            declared_artifacts=["release-manifest", "helmet-image", "firmware-bundle"],
            artifacts=records,
            policy=POLICY,
        )

    def test_every_declared_release_artifact_has_digest_bound_signature_or_explicit_unsigned_state(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = self.make_signed_file_manifest(root)
            validate_release_manifest(
                manifest,
                manifest["declared_artifacts"],
                manifest_root=root,
                policy=POLICY,
            )

            verifier = FakeVerifier()
            verify_manifest_signatures(
                manifest,
                manifest_root=root,
                cosign_client=verifier,
                policy=POLICY,
                require_all_signed=False,
            )
            self.assertEqual(len(verifier.calls), 2)
            self.assertEqual(verifier.calls[0][0], "blob")
            self.assertEqual(verifier.calls[1][0], "image")

            missing = dict(manifest)
            missing["artifacts"] = manifest["artifacts"][:1]
            with self.assertRaises(ReleaseManifestError):
                validate_release_manifest(missing, manifest["declared_artifacts"], manifest_root=root, policy=POLICY)

            mismatched = json.loads(json.dumps(manifest))
            mismatched["artifacts"][0]["signature"]["subject_digest"] = IMAGE_DIGEST
            with self.assertRaises(ReleaseManifestError):
                validate_release_manifest(mismatched, mismatched["declared_artifacts"], manifest_root=root, policy=POLICY)

            ambiguous_unsigned = json.loads(json.dumps(manifest))
            ambiguous_unsigned["artifacts"][2]["signature"].pop("reason")
            with self.assertRaises(ReleaseManifestError):
                validate_release_manifest(ambiguous_unsigned, ambiguous_unsigned["declared_artifacts"], manifest_root=root, policy=POLICY)

            with self.assertRaises(ReleaseManifestError):
                verify_manifest_signatures(
                    manifest,
                    manifest_root=root,
                    cosign_client=FakeVerifier(),
                    policy=POLICY,
                    require_all_signed=True,
                )

    def test_signature_verification_fails_closed_on_tamper_and_wrong_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = self.make_signed_file_manifest(root)
            artifact = root / "release-manifest.json"
            bundle = root / "bundles" / "release-manifest.sigstore.json"

            tampered_runner = FakeCosignRunner(fail_subcommand="verify-blob")
            client = CosignClient(POLICY, runner=tampered_runner, env={})
            with self.assertRaises(CosignCommandError) as raised:
                client.verify_blob(
                    artifact,
                    bundle_path=bundle,
                    identity=PRODUCT_RELEASE_IDENTITY,
                    issuer=OIDC_ISSUER,
                )
            self.assertNotIn("PRIVATE_KEY", str(raised.exception))

            wrong_identity = json.loads(json.dumps(manifest))
            wrong_identity["artifacts"][0]["signature"]["identity"] = "https://attacker.invalid/workflow"
            with self.assertRaises(ReleaseManifestError):
                validate_release_manifest(
                    wrong_identity,
                    wrong_identity["declared_artifacts"],
                    manifest_root=root,
                    policy=POLICY,
                )

            image_payload = root / "bundles" / "helmet-image.digest.txt"
            image_payload.write_text("ghcr.io/attacker/image@sha256:" + "d" * 64 + "\n", encoding="utf-8")
            with self.assertRaises(ReleaseManifestError):
                validate_release_manifest(
                    manifest,
                    manifest["declared_artifacts"],
                    manifest_root=root,
                    policy=POLICY,
                )
            image_payload.write_text(manifest["artifacts"][1]["subject"] + "\n", encoding="utf-8")

            artifact.write_text("tampered after signing", encoding="utf-8")
            with self.assertRaises(ReleaseManifestError):
                validate_release_manifest(
                    manifest,
                    manifest["declared_artifacts"],
                    manifest_root=root,
                    policy=POLICY,
                )

    def test_build_provenance_binds_source_sha_toolchain_and_sbom(self):
        statement = self.make_provenance()
        verify_provenance(
            statement,
            expected_source_sha=SOURCE_SHA,
            expected_sbom_digest=SBOM_DIGEST,
            expected_toolchain={"cosign": "3.1.7", "buildx": "0.17.1", "python": "3.12.2"},
            expected_artifacts=[{"name": "helmet-image", "digest": IMAGE_DIGEST}],
        )

        changed_source = json.loads(json.dumps(statement))
        changed_source["predicate"]["buildDefinition"]["externalParameters"]["sourceSha"] = "d" * 40
        with self.assertRaises(ProvenanceError):
            verify_provenance(changed_source, expected_source_sha=SOURCE_SHA, expected_sbom_digest=SBOM_DIGEST)

        changed_toolchain = json.loads(json.dumps(statement))
        changed_toolchain["predicate"]["buildDefinition"]["internalParameters"]["toolchain"]["cosign"] = "0.0.0"
        with self.assertRaises(ProvenanceError):
            verify_provenance(
                changed_toolchain,
                expected_source_sha=SOURCE_SHA,
                expected_sbom_digest=SBOM_DIGEST,
                expected_toolchain={"cosign": "3.1.7", "buildx": "0.17.1", "python": "3.12.2"},
            )

        changed_sbom = json.loads(json.dumps(statement))
        changed_sbom["predicate"]["buildDefinition"]["resolvedDependencies"][1]["digest"]["sha256"] = "e" * 64
        with self.assertRaises(ProvenanceError):
            verify_provenance(changed_sbom, expected_source_sha=SOURCE_SHA, expected_sbom_digest=SBOM_DIGEST)

        changed_subject = json.loads(json.dumps(statement))
        changed_subject["subject"][0]["digest"]["sha256"] = "f" * 64
        with self.assertRaises(ProvenanceError):
            verify_provenance(
                changed_subject,
                expected_source_sha=SOURCE_SHA,
                expected_sbom_digest=SBOM_DIGEST,
                expected_artifacts=[{"name": "helmet-image", "digest": IMAGE_DIGEST}],
            )

        with self.assertRaises(ProvenanceError):
            create_provenance(
                repository="mojtaba-arvin/health-monitoring-helmet",
                source_sha=SOURCE_SHA,
                workflow=".github/workflows/product-release.yml",
                ref="refs/heads/main",
                invocation_id="run",
                builder_id="builder",
                toolchain={"cosign_private_key": "must-not-appear"},
                sbom_digest=SBOM_DIGEST,
                artifacts=[{"name": "image", "digest": IMAGE_DIGEST}],
                started_on="2026-12-26T17:00:00Z",
                finished_on="2026-12-26T17:02:00Z",
            )

    def test_ci_signing_uses_protected_identity_or_keyless_test_mode_without_plaintext_secret(self):
        keyless_env = {
            "GITHUB_ACTIONS": "true",
            "ACTIONS_ID_TOKEN_REQUEST_URL": "https://token.actions.githubusercontent.com/request",
            "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "short-lived-token-never-logged",
            "GITHUB_WORKFLOW_REF": "mojtaba-arvin/health-monitoring-helmet/.github/workflows/product-release.yml@refs/heads/main",
        }
        keyless = resolve_signing_config(keyless_env, policy=POLICY)
        self.assertEqual(keyless.mode, SigningMode.KEYLESS)
        self.assertEqual(keyless.identity, PRODUCT_RELEASE_IDENTITY)
        self.assertEqual(keyless.issuer, OIDC_ISSUER)
        self.assertNotIn("short-lived-token-never-logged", repr(keyless))

        kms_env = {
            "RELEASE_SIGNING_MODE": "protected-key",
            "COSIGN_KEY_REF": "awskms://arn:aws:kms:eu-central-1:123456789012:key/fixture",
        }
        kms = resolve_signing_config(kms_env, policy=POLICY)
        self.assertEqual(kms.mode, SigningMode.PROTECTED_KEY)
        self.assertEqual(kms.key_ref, kms_env["COSIGN_KEY_REF"])

        test_env = {"RELEASE_SIGNING_MODE": "test", "RELEASE_SIGNING_TEST_MODE": "1"}
        self.assertEqual(resolve_signing_config(test_env, policy=POLICY).mode, SigningMode.TEST)

        with self.assertRaises(SigningPolicyError) as raised:
            resolve_signing_config({"COSIGN_PRIVATE_KEY": "plain-text-secret"}, policy=POLICY)
        self.assertNotIn("plain-text-secret", str(raised.exception))

        for invalid in (
            "file:///tmp/private.key",
            "https://example.invalid/key",
            "awskms://user:password@kms/key",
            "pkcs11:token=release;pin-value=123456",
        ):
            with self.assertRaises(SigningPolicyError):
                resolve_signing_config(
                    {"RELEASE_SIGNING_MODE": "protected-key", "COSIGN_KEY_REF": invalid},
                    policy=POLICY,
                )

    def test_release_verification_instructions_work_offline_with_pinned_trust_roots(self):
        trusted_root = verify_trusted_root(POLICY)
        self.assertEqual(sha256_file(trusted_root), POLICY.trusted_root_sha256)
        self.assertEqual(POLICY.cosign_version, "3.1.7")
        self.assertEqual(POLICY.trusted_root_source_commit, "92988b212293232e4821a54d5dcf89029d80ad4b")

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            artifact = root / "artifact.bin"
            artifact.write_bytes(b"release artifact")
            bundle = root / "artifact.sigstore.json"
            bundle.write_text('{"bundle":"fixture"}', encoding="utf-8")
            runner = FakeCosignRunner()
            client = CosignClient(POLICY, runner=runner, env={})
            client.verify_blob(
                artifact,
                bundle_path=bundle,
                identity=PRODUCT_RELEASE_IDENTITY,
                issuer=OIDC_ISSUER,
            )
            command = runner.commands[-1][0]
            self.assertIn("--offline", command)
            self.assertIn("--new-bundle-format", command)
            self.assertIn("--trusted-root", command)
            self.assertIn(str(trusted_root), command)
            self.assertIn("--certificate-identity", command)
            self.assertIn("--certificate-oidc-issuer", command)

            image_ref = "ghcr.io/mojtaba-arvin/health-monitoring-helmet@" + IMAGE_DIGEST
            payload = root / "image-digest.txt"
            payload.write_text(image_ref + "\n", encoding="utf-8")
            image_bundle = root / "image.sigstore.json"
            image_bundle.write_text('{"bundle":"image-fixture"}', encoding="utf-8")
            client.verify_oci_image(
                image_ref,
                payload_path=payload,
                bundle_path=image_bundle,
                identity=PRODUCT_RELEASE_IDENTITY,
                issuer=OIDC_ISSUER,
            )
            image_command = runner.commands[-1][0]
            self.assertEqual(image_command[1], "verify-blob")
            self.assertIn("--offline", image_command)
            self.assertIn("--trusted-root", image_command)
            self.assertIn(str(payload), image_command)

            payload.write_text("another-image@sha256:" + "d" * 64 + "\n", encoding="utf-8")
            with self.assertRaises(CosignCommandError):
                client.verify_oci_image(
                    image_ref,
                    payload_path=payload,
                    bundle_path=image_bundle,
                    identity=PRODUCT_RELEASE_IDENTITY,
                    issuer=OIDC_ISSUER,
                )

    def test_protected_mainline_commits_follow_repository_signed_commit_verification_policy(self):
        verified = verify_mainline_commit_record(
            self.make_mainline_record(),
            expected_sha=SOURCE_SHA,
            protected_ref="refs/heads/main",
            policy=POLICY,
        )
        self.assertEqual(verified["verification"], "verified")

        with self.assertRaises(SigningPolicyError):
            verify_mainline_commit_record(
                self.make_mainline_record(verified=False),
                expected_sha=SOURCE_SHA,
                protected_ref="refs/heads/main",
                policy=POLICY,
            )
        with self.assertRaises(SigningPolicyError):
            verify_mainline_commit_record(
                self.make_mainline_record(),
                expected_sha=SOURCE_SHA,
                protected_ref="refs/heads/release",
                policy=POLICY,
            )
        with self.assertRaises(SigningPolicyError):
            verify_mainline_commit_record(
                self.make_mainline_record(sha="d" * 40),
                expected_sha=SOURCE_SHA,
                protected_ref="refs/heads/main",
                policy=POLICY,
            )

    def test_cosign_commands_pin_immutable_images_and_never_put_oidc_tokens_on_argv(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            artifact = root / "firmware.bin"
            artifact.write_bytes(b"firmware")
            bundle = root / "firmware.sigstore.json"
            env = {
                "GITHUB_ACTIONS": "true",
                "ACTIONS_ID_TOKEN_REQUEST_URL": "https://token.actions.githubusercontent.com/request",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "short-lived-token",
                "GITHUB_WORKFLOW_REF": "mojtaba-arvin/health-monitoring-helmet/.github/workflows/firmware-matrix.yml@refs/heads/main",
            }
            config = resolve_signing_config(env, policy=POLICY)
            runner = FakeCosignRunner()
            client = CosignClient(POLICY, runner=runner, env=env)
            client.sign_blob(artifact, bundle_path=bundle, config=config)
            command = runner.commands[-1][0]
            self.assertEqual(command[1], "sign-blob")
            self.assertIn("--new-bundle-format", command)
            self.assertIn("--bundle", command)
            self.assertNotIn("short-lived-token", " ".join(command))

            image = "ghcr.io/mojtaba-arvin/health-monitoring-helmet@sha256:" + "c" * 64
            image_bundle = root / "image.sigstore.json"
            image_payload = root / "image-digest.txt"
            client.sign_oci_image(image, payload_path=image_payload, bundle_path=image_bundle, config=config)
            image_command = runner.commands[-1][0]
            self.assertEqual(image_command[1], "sign-blob")
            self.assertIn("--new-bundle-format", image_command)
            self.assertEqual(image_payload.read_text(encoding="utf-8"), image + "\n")
            self.assertNotIn("--upload=true", image_command)

            with self.assertRaises(CosignCommandError):
                client.sign_oci_image(
                    "ghcr.io/mojtaba-arvin/health-monitoring-helmet:latest",
                    payload_path=root / "tag-digest.txt",
                    bundle_path=root / "tag.sigstore.json",
                    config=config,
                )

    def test_test_only_signer_is_explicitly_non_production(self):
        with tempfile.TemporaryDirectory() as temp:
            artifact = Path(temp) / "sample.bin"
            artifact.write_bytes(b"test artifact")
            record = TestOnlySigner.sign_blob(artifact)
            self.assertEqual(record["status"], "test-only")
            self.assertEqual(record["subject_digest"], digest_file(artifact))
            image = "ghcr.io/mojtaba-arvin/health-monitoring-helmet@sha256:" + "c" * 64
            payload = Path(temp) / "image-digest.txt"
            test_image = TestOnlySigner.sign_oci_image(image, payload_path=payload)
            self.assertEqual(test_image["status"], "test-only")
            self.assertEqual(payload.read_text(encoding="utf-8"), image + "\n")


if __name__ == "__main__":
    unittest.main()
