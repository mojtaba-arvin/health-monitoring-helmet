from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .cosign import CosignClient, CosignCommandError, TestOnlySigner
from .manifest import (
    ARTIFACT_KINDS,
    ReleaseManifestError,
    build_release_manifest,
    digest_file,
    sha256_file,
    validate_release_manifest,
    verify_manifest_signatures,
)
from .policy import (
    SigningMode,
    SigningPolicyError,
    load_policy,
    resolve_signing_config,
    validate_signing_identity,
)
from .provenance import ProvenanceError, create_provenance, verify_provenance


_SOURCE_SHA = re.compile(r"^[0-9a-f]{40}$")
_IMAGE_DIGEST = re.compile(r"@sha256:([0-9a-f]{64})$")
_ARTIFACT_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")
_ALLOWED_DISPOSITIONS = {"signed", "test-only", "unsigned", "unsupported", "not-built"}


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def _confined_file(root: Path, relative: str) -> tuple[Path, str]:
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts or not relative:
        raise ValueError(f"artifact path must be a non-empty relative path: {relative!r}")
    resolved_root = root.resolve()
    resolved = (resolved_root / candidate).resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(f"artifact path escapes signing root: {relative!r}") from exc
    if not resolved.is_file():
        raise ValueError(f"artifact file does not exist: {relative}")
    return resolved, candidate.as_posix()


def _validate_profile_dispositions(
    dispositions: list[Mapping[str, Any]], records: list[Mapping[str, Any]], *, test_mode: bool
) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in dispositions:
        profile = str(item.get("profile", "")).strip()
        status = str(item.get("status", "")).strip()
        reason = str(item.get("reason", "")).strip()
        physical_status = str(item.get("physical_status", "UNVERIFIED")).strip()
        if physical_status != "UNVERIFIED":
            raise ValueError(f"profile {profile} cannot claim physical acceptance in a CI signing inventory")
        if not profile or profile in seen:
            raise ValueError("profile dispositions require unique non-empty profile identifiers")
        if status not in _ALLOWED_DISPOSITIONS:
            raise ValueError(f"unsupported profile disposition {status!r} for {profile}")
        seen.add(profile)
        matching = [record for record in records if record.get("profile") == profile and record["kind"] == "firmware"]
        if status in {"signed", "test-only"}:
            if not matching:
                raise ValueError(f"profile {profile} is marked {status} but has no firmware artifact")
            expected = "test-only" if test_mode else "signed"
            if status != expected:
                raise ValueError(f"profile {profile} disposition {status} does not match signing mode {expected}")
            if any(record.get("signature", {}).get("status") != expected for record in matching):
                raise ValueError(f"profile {profile} disposition does not match its artifact signature states")
        else:
            if not reason:
                raise ValueError(f"profile {profile} disposition {status} requires a reason")
            if matching:
                raise ValueError(f"profile {profile} is marked {status} but has firmware artifacts")
        normalized.append({
            "profile": profile,
            "status": status,
            "physical_status": physical_status,
            **({"reason": reason} if reason else {}),
        })
    return normalized


def _production_signer(env: Mapping[str, str], policy: Any) -> tuple[CosignClient, Any]:
    config = resolve_signing_config(env, policy)
    if config.mode is not SigningMode.KEYLESS:
        raise SigningPolicyError("release workflows support GitHub OIDC keyless signing only")
    if env.get("GITHUB_ACTIONS") != "true" or env.get("GITHUB_REF") != policy.mainline_ref:
        raise SigningPolicyError("production signing is restricted to the protected main ref in GitHub Actions")
    return CosignClient(policy, env=env), config


def _signed_blob_record(
    artifact: Path,
    *,
    name: str,
    digest: str,
    root: Path,
    client: CosignClient,
    config: Any,
) -> dict[str, Any]:
    bundle_rel = f"bundles/{name}.sigstore.json"
    bundle, _ = _confined_output(root, bundle_rel)
    client.sign_blob(artifact, bundle_path=bundle, config=config)
    return {
        "status": "signed",
        "method": "cosign-keyless",
        "subject_digest": digest,
        "bundle": bundle_rel,
        "bundle_sha256": sha256_file(bundle),
        "identity": config.identity,
        "oidc_issuer": config.issuer,
    }


def _confined_output(root: Path, relative: str) -> tuple[Path, str]:
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts or not relative:
        raise ValueError(f"output path must be a non-empty relative path: {relative!r}")
    resolved_root = root.resolve()
    resolved = (resolved_root / candidate).resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(f"output path escapes signing root: {relative!r}") from exc
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved, candidate.as_posix()



def _validate_input_bindings(
    root: Path,
    source_sha: str,
    records: list[Mapping[str, Any]],
) -> None:
    image_records = [record for record in records if record["kind"] == "oci-image"]
    sbom_records = [record for record in records if record["kind"] == "sbom"]
    for record in records:
        if record["kind"] != "release-manifest":
            continue
        path, _ = _confined_file(root, str(record["subject"]))
        document = _read_json(path)
        source = document.get("source", {})
        manifest_source = str(source.get("commit") or source.get("commit_sha") or document.get("source_sha", ""))
        if manifest_source != source_sha:
            raise ValueError(f"release/build manifest source SHA mismatch: {record['subject']}")
        profile = document.get("profile", {})
        if record.get("profile") and profile.get("profile_id") != record["profile"]:
            raise ValueError(f"firmware profile does not match manifest: {record['subject']}")
        if document.get("oci") and image_records:
            if document["oci"].get("digest") != image_records[0]["digest"]:
                raise ValueError("release manifest OCI digest does not match the signed image subject")
        sbom = document.get("sbom")
        if isinstance(sbom, dict) and sbom_records:
            if sbom.get("sha256") != sbom_records[0]["digest"].split(":", 1)[-1]:
                raise ValueError(f"SBOM digest does not match release/build manifest: {record['subject']}")
        for artifact in document.get("artifacts", []):
            relative = str(artifact.get("path", "")).strip()
            if not relative:
                raise ValueError(f"release/build manifest has an artifact without a path: {record['subject']}")
            artifact_path, _ = _confined_file(root, relative)
            if sha256_file(artifact_path) != artifact.get("sha256"):
                raise ValueError(f"release/build manifest artifact digest mismatch: {relative}")

def _artifact_records(
    root: Path,
    items: list[Mapping[str, Any]],
    *,
    mode: str,
    client: CosignClient | None,
    config: Any,
    allow_provenance: bool = False,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    names: set[str] = set()
    for item in items:
        name = str(item.get("name", "")).strip()
        kind = str(item.get("kind", "")).strip()
        subject = str(item.get("subject", "")).strip()
        profile = str(item.get("profile", "")).strip()
        if not _ARTIFACT_NAME.fullmatch(name) or name in names:
            raise ValueError(f"invalid or duplicate artifact name: {name!r}")
        if kind not in ARTIFACT_KINDS or (kind == "provenance" and not allow_provenance):
            raise ValueError(f"unsupported input artifact kind: {kind!r}")
        if not subject:
            raise ValueError(f"artifact {name} has no subject")
        names.add(name)
        record: dict[str, Any] = {"name": name, "kind": kind, "subject": subject}
        if profile:
            record["profile"] = profile

        if kind == "oci-image":
            match = _IMAGE_DIGEST.search(subject)
            if not match:
                raise ValueError(f"OCI subject must be immutable and digest-pinned: {subject}")
            digest = f"sha256:{match.group(1)}"
            payload_rel = f"bundles/{name}.image-reference.txt"
            payload, _ = _confined_output(root, payload_rel)
            if mode == "test":
                signature = TestOnlySigner.sign_oci_image(
                    subject, payload_path=payload, reason="test-only workflow contract"
                )
            else:
                bundle_rel = f"bundles/{name}.sigstore.json"
                bundle, _ = _confined_output(root, bundle_rel)
                assert client is not None
                client.sign_oci_image(subject, bundle_path=bundle, payload_path=payload, config=config)
                signature = {
                    "status": "signed",
                    "method": "cosign-keyless",
                    "subject_digest": digest,
                    "bundle": bundle_rel,
                    "bundle_sha256": sha256_file(bundle),
                    "identity": config.identity,
                    "oidc_issuer": config.issuer,
                }
            signature["payload"] = payload_rel
            signature["payload_sha256"] = sha256_file(payload)
        else:
            artifact_path, _ = _confined_file(root, subject)
            digest = digest_file(artifact_path)
            if mode == "test":
                signature = TestOnlySigner.sign_blob(
                    artifact_path, reason="test-only workflow contract"
                )
            else:
                assert client is not None
                signature = _signed_blob_record(
                    artifact_path, name=name, digest=digest, root=root, client=client, config=config
                )
        record["digest"] = digest
        record["signature"] = signature
        records.append(record)
    return records


def create_signing_inventory(
    input_document: Mapping[str, Any],
    output_dir: Path,
    *,
    env: Mapping[str, str] | None = None,
    policy: Any | None = None,
) -> dict[str, Any]:
    env = dict(os.environ if env is None else env)
    policy = policy or load_policy()
    root = output_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)

    repository = str(input_document.get("repository", "")).strip()
    source_sha = str(input_document.get("source_sha", "")).strip()
    workflow = str(input_document.get("workflow", "")).strip()
    ref = str(input_document.get("ref", "")).strip()
    invocation_id = str(input_document.get("invocation_id", "")).strip()
    builder_id = str(input_document.get("builder_id", "")).strip()
    toolchain = input_document.get("toolchain")
    started_on = str(input_document.get("started_on", "")).strip()
    finished_on = str(input_document.get("finished_on", "")).strip()
    items = input_document.get("artifacts")
    if not repository or not _SOURCE_SHA.fullmatch(source_sha):
        raise ValueError("repository and a full 40-character source_sha are required")
    if not workflow or not ref or not invocation_id or not builder_id:
        raise ValueError("workflow, ref, invocation_id, and builder_id are required")
    if not isinstance(toolchain, dict) or not toolchain:
        raise ValueError("toolchain must be a non-empty object")
    if not isinstance(items, list) or not items:
        raise ValueError("at least one declared artifact is required")

    mode = str(env.get("RELEASE_SIGNING_MODE", "")).strip().lower()
    if mode == "test":
        if env.get("RELEASE_SIGNING_TEST_MODE") != "1":
            raise SigningPolicyError("test signing requires RELEASE_SIGNING_TEST_MODE=1")
        client, config = None, None
    elif mode == "keyless":
        client, config = _production_signer(env, policy)
        expected_invocation = (
            f"{str(env.get('GITHUB_SERVER_URL', 'https://github.com')).rstrip('/')}/"
            f"{repository}/actions/runs/{str(env.get('GITHUB_RUN_ID', '')).strip()}"
        )
        if repository != env.get("GITHUB_REPOSITORY"):
            raise SigningPolicyError("release inventory repository does not match the GitHub workflow repository")
        if ref != env.get("GITHUB_REF") or not env.get("GITHUB_WORKFLOW_REF", "").endswith(
            f"{workflow}@{policy.mainline_ref}"
        ):
            raise SigningPolicyError("release provenance workflow/ref does not match the protected signing workflow")
        if invocation_id != expected_invocation or builder_id != "https://github.com/actions/runner-images":
            raise SigningPolicyError("release provenance invocation or builder identity does not match this GitHub Actions run")
        if env.get("SOURCE_SHA") and source_sha != env.get("SOURCE_SHA"):
            raise SigningPolicyError("release inventory source SHA does not match SOURCE_SHA")
        if str(toolchain.get("cosign", "")) != policy.cosign_version:
            raise SigningPolicyError("release provenance Cosign version does not match the pinned policy")
    else:
        raise SigningPolicyError("RELEASE_SIGNING_MODE must be keyless or test")

    initial_records = _artifact_records(
        root, items, mode=mode, client=client, config=config
    )
    _validate_input_bindings(root, source_sha, initial_records)
    sboms = [record for record in initial_records if record["kind"] == "sbom"]
    if len(sboms) != 1:
        raise ValueError("exactly one SBOM artifact is required for provenance")
    dispositions = input_document.get("profile_dispositions", [])
    if not isinstance(dispositions, list):
        raise ValueError("profile_dispositions must be a list")
    normalized_dispositions = _validate_profile_dispositions(
        dispositions, initial_records, test_mode=(mode == "test")
    )

    provenance_path = root / "provenance.json"
    provenance_statement = create_provenance(
        repository=repository,
        source_sha=source_sha,
        workflow=workflow,
        ref=ref,
        invocation_id=invocation_id,
        builder_id=builder_id,
        toolchain={str(k): str(v) for k, v in toolchain.items()},
        started_on=started_on,
        finished_on=finished_on,
        sbom_digest=sboms[0]["digest"],
        artifacts=[{"name": record["name"], "digest": record["digest"]} for record in initial_records],
    )
    _write_json(provenance_path, provenance_statement)

    provenance_item = {"name": "provenance", "kind": "provenance", "subject": "provenance.json"}
    provenance_record = _artifact_records(
        root, [provenance_item], mode=mode, client=client, config=config, allow_provenance=True
    )[0]
    records = initial_records + [provenance_record]
    declared = [record["name"] for record in records]
    provenance_metadata = {
        "statement": "provenance.json",
        "digest": digest_file(provenance_path),
        "toolchain": {str(k): str(v) for k, v in toolchain.items()},
        "workflow": workflow,
        "ref": ref,
        "invocation_id": invocation_id,
        "builder_id": builder_id,
    }
    manifest = build_release_manifest(
        repository=repository,
        source_sha=source_sha,
        declared_artifacts=declared,
        artifacts=records,
        provenance=provenance_metadata,
        policy=policy,
    )
    manifest["profile_dispositions"] = normalized_dispositions
    manifest_path = root / "release-signing.json"
    _write_json(manifest_path, manifest)

    inventory_signature_path = root / "release-signing.json.signature.json"
    if mode == "test":
        inventory_signature = TestOnlySigner.sign_blob(
            manifest_path, reason="test-only workflow inventory"
        )
    else:
        assert client is not None
        inventory_signature = _signed_blob_record(
            manifest_path,
            name="release-signing-inventory",
            digest=digest_file(manifest_path),
            root=root,
            client=client,
            config=config,
        )
        verify_manifest_signatures(
            manifest,
            manifest_root=root,
            cosign_client=client,
            policy=policy,
            require_all_signed=True,
        )
        client.verify_blob(
            manifest_path,
            bundle_path=root / inventory_signature["bundle"],
            identity=config.identity,
            issuer=config.issuer,
        )
    _write_json(inventory_signature_path, inventory_signature)

    if mode == "keyless":
        verify_signing_inventory(
            manifest_path,
            inventory_signature_path,
            expected_source_sha=source_sha,
            expected_repository=repository,
            env=env,
            policy=policy,
            cosign_client=client,
        )
    return {
        "status": "test-only" if mode == "test" else "verified",
        "manifest": manifest_path.name,
        "inventory_signature": inventory_signature_path.name,
        "source_sha": source_sha,
        "artifact_count": len(records),
        "profile_dispositions": normalized_dispositions,
    }


def verify_signing_inventory(
    manifest_path: Path,
    signature_path: Path,
    *,
    expected_source_sha: str,
    expected_repository: str | None = None,
    env: Mapping[str, str] | None = None,
    policy: Any | None = None,
    cosign_client: CosignClient | None = None,
) -> dict[str, Any]:
    env = dict(os.environ if env is None else env)
    policy = policy or load_policy()
    root = manifest_path.resolve().parent
    resolved_signature = signature_path.resolve()
    try:
        resolved_signature.relative_to(root)
    except ValueError as exc:
        raise ValueError("inventory signature sidecar must remain inside the signing root") from exc
    manifest = _read_json(manifest_path)
    signature = _read_json(resolved_signature)
    if manifest.get("source_sha") != expected_source_sha:
        raise ValueError("release-signing inventory source SHA does not match the expected source")
    if expected_repository and manifest.get("repository") != expected_repository:
        raise ValueError("release-signing inventory repository does not match the expected repository")
    validate_release_manifest(
        manifest,
        manifest.get("declared_artifacts", []),
        manifest_root=root,
        allow_test_only=False,
        policy=policy,
    )

    if signature.get("status") != "signed" or signature.get("method") != "cosign-keyless":
        raise ValueError("release-signing inventory itself is not protected by a production keyless signature")
    inventory_digest = digest_file(manifest_path)
    if signature.get("subject_digest") != inventory_digest:
        raise ValueError("release-signing inventory signature subject digest mismatch")
    bundle_path, _ = _confined_file(root, str(signature.get("bundle", "")))
    if signature.get("bundle_sha256") != sha256_file(bundle_path):
        raise ValueError("release-signing inventory signature bundle digest mismatch")
    identity = str(signature.get("identity", ""))
    issuer = str(signature.get("oidc_issuer", ""))
    validate_signing_identity(policy, identity, issuer)
    identity_prefix = f"https://github.com/{manifest['repository']}/"
    if not identity.startswith(identity_prefix):
        raise ValueError("inventory signature identity is not bound to the manifest repository")
    workflow_identity = identity[len(identity_prefix):]
    identity_workflow, separator, identity_ref = workflow_identity.partition("@")
    if not separator:
        raise ValueError("inventory signature identity does not contain a workflow ref")
    for artifact in manifest["artifacts"]:
        artifact_signature = artifact["signature"]
        if artifact_signature.get("identity") != identity or artifact_signature.get("oidc_issuer") != issuer:
            raise ValueError("artifact signatures do not share the inventory's exact workflow identity and issuer")

    client = cosign_client or CosignClient(policy, env=env)
    client.verify_blob(
        manifest_path,
        bundle_path=bundle_path,
        identity=identity,
        issuer=issuer,
    )
    verify_manifest_signatures(
        manifest,
        manifest_root=root,
        cosign_client=client,
        policy=policy,
        require_all_signed=True,
    )

    provenance_meta = manifest.get("provenance")
    if not isinstance(provenance_meta, dict):
        raise ValueError("release-signing inventory is missing provenance metadata")
    if provenance_meta.get("workflow") != identity_workflow or provenance_meta.get("ref") != identity_ref:
        raise ValueError("provenance workflow/ref does not match the signing certificate identity")
    expected_invocation_prefix = f"https://github.com/{manifest['repository']}/actions/runs/"
    invocation_id = str(provenance_meta.get("invocation_id", ""))
    if not invocation_id.startswith(expected_invocation_prefix) or not invocation_id[len(expected_invocation_prefix):].isdigit():
        raise ValueError("provenance invocation ID is not a run URL for the declared repository")
    if provenance_meta.get("builder_id") != "https://github.com/actions/runner-images":
        raise ValueError("provenance builder identity does not match the hosted GitHub Actions runner")
    if provenance_meta.get("toolchain", {}).get("cosign") != policy.cosign_version:
        raise ValueError("provenance Cosign version does not match the pinned signing policy")
    statement_path, _ = _confined_file(root, str(provenance_meta.get("statement", "")))
    if digest_file(statement_path) != provenance_meta.get("digest"):
        raise ValueError("provenance statement digest does not match the inventory")
    sboms = [item for item in manifest["artifacts"] if item["kind"] == "sbom"]
    if len(sboms) != 1:
        raise ValueError("release-signing inventory must declare exactly one SBOM")
    expected_artifacts = [
        {"name": item["name"], "digest": item["digest"]}
        for item in manifest["artifacts"]
        if item["kind"] != "provenance"
    ]
    verify_provenance(
        _read_json(statement_path),
        expected_source_sha=expected_source_sha,
        expected_sbom_digest=sboms[0]["digest"],
        expected_toolchain=provenance_meta.get("toolchain"),
        expected_artifacts=expected_artifacts,
    )
    dispositions = manifest.get("profile_dispositions", [])
    if not isinstance(dispositions, list):
        raise ValueError("release-signing profile_dispositions must be a list")
    _validate_profile_dispositions(
        dispositions, manifest["artifacts"], test_mode=False
    )
    return {
        "status": "verified",
        "repository": manifest["repository"],
        "source_sha": manifest["source_sha"],
        "artifact_count": len(manifest["artifacts"]),
        "inventory_digest": inventory_digest,
    }



def _runtime_fields(env: Mapping[str, str], workflow: str, toolchain: Mapping[str, str]) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    repository = str(env.get("GITHUB_REPOSITORY", "")).strip()
    run_id = str(env.get("GITHUB_RUN_ID", "")).strip()
    server = str(env.get("GITHUB_SERVER_URL", "https://github.com")).rstrip("/")
    if not repository or not run_id:
        raise ValueError("GITHUB_REPOSITORY and GITHUB_RUN_ID are required for release provenance")
    return {
        "repository": repository,
        "workflow": workflow,
        "ref": str(env.get("GITHUB_REF", "")).strip(),
        "invocation_id": f"{server}/{repository}/actions/runs/{run_id}",
        "builder_id": "https://github.com/actions/runner-images",
        "started_on": str(env.get("RELEASE_BUILD_STARTED_ON", now)).strip(),
        "finished_on": now,
        "toolchain": {str(key): str(value) for key, value in toolchain.items()},
    }


def create_product_signing_inventory(
    release_manifest_path: Path,
    sbom_path: Path,
    image_ref: str,
    output_dir: Path,
    *,
    env: Mapping[str, str] | None = None,
    policy: Any | None = None,
) -> dict[str, Any]:
    env = dict(os.environ if env is None else env)
    policy = policy or load_policy()
    root = output_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    release_target = root / "release-manifest.json"
    sbom_target = root / "image.sbom.spdx.json"
    if release_manifest_path.resolve() != release_target.resolve():
        shutil.copy2(release_manifest_path, release_target)
    if sbom_path.resolve() != sbom_target.resolve():
        shutil.copy2(sbom_path, sbom_target)
    release = _read_json(release_target)
    repository = str(env.get("GITHUB_REPOSITORY", "")).strip()
    source_sha = str(release.get("source", {}).get("commit", "")).strip()
    digest = str(release.get("oci", {}).get("digest", "")).strip()
    expected_image = f"ghcr.io/{repository}@{digest}"
    if not repository or release.get("source", {}).get("repository") != f"https://github.com/{repository}":
        raise ValueError("product release manifest repository does not match GITHUB_REPOSITORY")
    if not _SOURCE_SHA.fullmatch(source_sha):
        raise ValueError("product release manifest source commit is invalid")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or image_ref != expected_image:
        raise ValueError("product release OCI image reference does not match the manifest digest")
    if not str(release.get("oci", {}).get("image", "")).startswith(f"ghcr.io/{repository}:"):
        raise ValueError("product release manifest image repository is inconsistent")
    expected_source = str(env.get("SOURCE_SHA", source_sha)).strip()
    if expected_source != source_sha:
        raise ValueError("product release manifest source commit does not match SOURCE_SHA")
    runtime = _runtime_fields(
        env,
        ".github/workflows/product-release.yml",
        {
            "cosign": policy.cosign_version,
            "syft": str(env.get("SYFT_VERSION", "v1.58.0")),
            "buildx": str(env.get("BUILDX_VERSION", "recorded-by-build-metadata")),
        },
    )
    document = {
        "repository": repository,
        "source_sha": source_sha,
        **runtime,
        "artifacts": [
            {"name": "container-image", "kind": "oci-image", "subject": image_ref},
            {"name": "release-manifest", "kind": "release-manifest", "subject": "release-manifest.json"},
            {"name": "image-sbom", "kind": "sbom", "subject": "image.sbom.spdx.json"},
        ],
    }
    return create_signing_inventory(document, root, env=env, policy=policy)


def create_firmware_signing_inventory(
    build_manifest_path: Path,
    output_dir: Path,
    *,
    env: Mapping[str, str] | None = None,
    policy: Any | None = None,
) -> dict[str, Any]:
    env = dict(os.environ if env is None else env)
    policy = policy or load_policy()
    root = output_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    source_root = build_manifest_path.resolve().parent
    build_target = root / "build-manifest.json"
    if build_manifest_path.resolve() != build_target.resolve():
        shutil.copy2(build_manifest_path, build_target)
    build = _read_json(build_target)
    for artifact in build.get("artifacts", []):
        relative = str(artifact.get("path", "")).strip()
        source_file, relative = _confined_file(source_root, relative)
        target_file, _ = _confined_output(root, relative)
        if source_file.resolve() != target_file.resolve():
            shutil.copy2(source_file, target_file)
    sbom_source, sbom_relative = _confined_file(source_root, str(build.get("sbom", {}).get("path", "")))
    sbom_copy, _ = _confined_output(root, sbom_relative)
    if sbom_source.resolve() != sbom_copy.resolve():
        shutil.copy2(sbom_source, sbom_copy)
    notices_source = build.get("notices")
    if isinstance(notices_source, dict):
        for path_key in ("manifest_path", "markdown_path"):
            relative = str(notices_source.get(path_key, "")).strip()
            if relative:
                source_file, relative = _confined_file(source_root, relative)
                target_file, _ = _confined_output(root, relative)
                if source_file.resolve() != target_file.resolve():
                    shutil.copy2(source_file, target_file)
    repository = str(build.get("source", {}).get("repository", "")).strip()
    source_sha = str(build.get("source", {}).get("commit_sha", "")).strip()
    profile_id = str(build.get("profile", {}).get("profile_id", "")).strip()
    if not _SOURCE_SHA.fullmatch(source_sha):
        raise ValueError("firmware build manifest source commit is invalid")
    if repository != env.get("GITHUB_REPOSITORY"):
        raise ValueError("firmware build manifest repository does not match GITHUB_REPOSITORY")
    expected_source = str(env.get("SOURCE_SHA", source_sha)).strip()
    if expected_source != source_sha:
        raise ValueError("firmware build manifest source commit does not match SOURCE_SHA")
    if not profile_id:
        raise ValueError("firmware build manifest has no profile identifier")
    if build.get("build", {}).get("locked") is not True or build.get("build", {}).get("result") != "passed":
        raise ValueError("firmware build manifest is not a successful locked build")
    if build.get("profile", {}).get("physical_status") != "UNVERIFIED":
        raise ValueError("firmware build manifest must preserve physical_status UNVERIFIED")
    if build.get("profile", {}).get("installed_devices") != [] or build.get("profile", {}).get("driver_ids") != []:
        raise ValueError("firmware build manifest cannot invent installed devices or driver selections")
    if build.get("verification", {}).get("physical_acceptance") != "not_claimed":
        raise ValueError("firmware build manifest must not claim physical acceptance")

    sbom = build.get("sbom", {})
    sbom_path, sbom_rel = _confined_file(root, str(sbom.get("path", "")))
    if sha256_file(sbom_path) != sbom.get("sha256"):
        raise ValueError("firmware SBOM digest does not match build manifest")

    artifacts: list[dict[str, str]] = [
        {"name": "firmware-build-manifest", "kind": "release-manifest", "subject": "build-manifest.json", "profile": profile_id},
        {"name": "firmware-sbom", "kind": "sbom", "subject": sbom_rel, "profile": profile_id},
    ]
    for index, artifact in enumerate(build.get("artifacts", [])):
        relative = str(artifact.get("path", "")).strip()
        artifact_path, relative = _confined_file(root, relative)
        if sha256_file(artifact_path) != artifact.get("sha256"):
            raise ValueError(f"firmware artifact digest does not match build manifest: {relative}")
        artifacts.append({
            "name": f"firmware-{profile_id}-{index:02d}",
            "kind": "firmware",
            "subject": relative,
            "profile": profile_id,
        })
    if not any(item["kind"] == "firmware" for item in artifacts):
        raise ValueError("firmware build manifest declares no firmware artifacts")

    notices = build.get("notices")
    if isinstance(notices, dict):
        for name, path_key, hash_key in (
            ("license-notices-manifest", "manifest_path", "manifest_sha256"),
            ("license-notices-markdown", "markdown_path", "markdown_sha256"),
        ):
            relative = str(notices.get(path_key, "")).strip()
            if relative:
                notice_path, relative = _confined_file(root, relative)
                if sha256_file(notice_path) != notices.get(hash_key):
                    raise ValueError(f"firmware license notice digest mismatch: {relative}")
                artifacts.append({"name": name, "kind": "firmware", "subject": relative, "profile": profile_id})

    runtime = _runtime_fields(
        env,
        ".github/workflows/firmware-matrix.yml",
        {
            "cosign": policy.cosign_version,
            "rust": str(build.get("build", {}).get("toolchain", "unknown")),
            "target_triple": str(build.get("build", {}).get("target_triple", "unknown")),
            "grype": str(env.get("GRYPE_VERSION", "v0.124.0")),
            "firmware_matrix_schema": str(build.get("schema_version", "unknown")),
        },
    )
    document = {
        "repository": repository,
        "source_sha": source_sha,
        **runtime,
        "artifacts": artifacts,
        "profile_dispositions": [
            {
                "profile": profile_id,
                "status": "test-only" if str(env.get("RELEASE_SIGNING_MODE", "")).lower() == "test" else "signed",
                "physical_status": "UNVERIFIED",
            }
        ],
    }
    return create_signing_inventory(document, root, env=env, policy=policy)


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create and verify release-signing inventories.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    create_parser = subparsers.add_parser("create")
    create_parser.add_argument("--input", type=Path, required=True)
    create_parser.add_argument("--output-dir", type=Path, required=True)
    product_parser = subparsers.add_parser("product")
    product_parser.add_argument("--release-manifest", type=Path, required=True)
    product_parser.add_argument("--sbom", type=Path, required=True)
    product_parser.add_argument("--image", required=True)
    product_parser.add_argument("--output-dir", type=Path, required=True)
    firmware_parser = subparsers.add_parser("firmware")
    firmware_parser.add_argument("--build-manifest", type=Path, required=True)
    firmware_parser.add_argument("--output-dir", type=Path, required=True)
    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("--manifest", type=Path, required=True)
    verify_parser.add_argument("--signature", type=Path, required=True)
    verify_parser.add_argument("--source-sha", required=True)
    verify_parser.add_argument("--repository")
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            result = create_signing_inventory(
                _read_json(args.input), args.output_dir
            )
        elif args.command == "product":
            result = create_product_signing_inventory(
                args.release_manifest, args.sbom, args.image, args.output_dir
            )
        elif args.command == "firmware":
            result = create_firmware_signing_inventory(
                args.build_manifest, args.output_dir
            )
        else:
            result = verify_signing_inventory(
                args.manifest,
                args.signature,
                expected_source_sha=args.source_sha,
                expected_repository=args.repository,
            )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        json.JSONDecodeError,
        SigningPolicyError,
        CosignCommandError,
        ReleaseManifestError,
        ProvenanceError,
    ) as exc:
        print(f"release signing workflow failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
