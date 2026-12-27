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


def _validate_unsupported_disposition(
    profile: str,
    status: str,
    reason: str,
    matching: list[Mapping[str, Any]],
) -> None:
    if not reason:
        raise ValueError(f"profile {profile} disposition {status} requires a reason")
    if matching:
        raise ValueError(f"profile {profile} is marked {status} but has firmware artifacts")


def _validate_disposition_artifacts(
    profile: str,
    status: str,
    reason: str,
    records: list[Mapping[str, Any]],
    test_mode: bool,
) -> None:
    matching = [
        record for record in records
        if record.get("profile") == profile and record["kind"] == "firmware"
    ]
    if status not in {"signed", "test-only"}:
        _validate_unsupported_disposition(profile, status, reason, matching)
        return
    if not matching:
        raise ValueError(f"profile {profile} is marked {status} but has no firmware artifact")
    expected = "test-only" if test_mode else "signed"
    if status != expected:
        raise ValueError(f"profile {profile} disposition {status} does not match signing mode {expected}")
    if any(record.get("signature", {}).get("status") != expected for record in matching):
        raise ValueError(f"profile {profile} disposition does not match its artifact signature states")


def _validate_profile_dispositions(
    dispositions: list[Mapping[str, Any]], records: list[Mapping[str, Any]], *, test_mode: bool
) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in dispositions:
        if not isinstance(item, Mapping):
            raise ValueError("profile disposition entries must be objects")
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
        _validate_disposition_artifacts(profile, status, reason, records, test_mode)
        normalized.append({
            "profile": profile,
            "status": status,
            "physical_status": physical_status,
            **({"reason": reason} if reason else {}),
        })
    return normalized


def _production_signer(env: Mapping[str, str], policy: Any) -> tuple[CosignClient, Any]:
# `policy` is keyword-only; keep the production signer bound to the reviewed policy.
    config = resolve_signing_config(env, policy=policy)
    if config.mode is not SigningMode.KEYLESS:
        raise SigningPolicyError("release workflows support GitHub OIDC keyless signing only")
    if env.get("GITHUB_ACTIONS") != "true" or env.get("GITHUB_REF") != policy.mainline_ref:
        raise SigningPolicyError("production signing is restricted to the protected main ref in GitHub Actions")
    return CosignClient(policy, env=env), config


def _cosign_signature_record(
    bundle_rel: str,
    digest: str,
    config: Any,
    root: Path,
) -> dict[str, Any]:
    bundle = root / bundle_rel
    return _cosign_signature_record(bundle_rel, digest, config, root)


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



def _validate_file_binding(
    root: Path,
    relative: Any,
    expected_sha: Any,
    label: str,
) -> None:
    relative_path = str(relative or "").strip()
    if not relative_path:
        raise ValueError(f"{label} has no relative file path")
    path, _ = _confined_file(root, relative_path)
    if sha256_file(path) != expected_sha:
        raise ValueError(f"{label} digest mismatch: {relative_path}")


def _validate_manifest_source(
    document: Mapping[str, Any],
    source_sha: str,
    record: Mapping[str, Any],
) -> None:
    source = document.get("source")
    if not isinstance(source, dict):
        raise ValueError(f"release/build manifest has no source object: {record['subject']}")
    manifest_source = str(
        source.get("commit") or source.get("commit_sha") or document.get("source_sha", "")
    )
    if manifest_source != source_sha:
        raise ValueError(f"release/build manifest source SHA mismatch: {record['subject']}")
    profile = document.get("profile", {})
    if record.get("profile") and (
        not isinstance(profile, dict) or profile.get("profile_id") != record["profile"]
    ):
        raise ValueError(f"firmware profile does not match manifest: {record['subject']}")


def _validate_manifest_oci(
    document: Mapping[str, Any],
    image_records: list[Mapping[str, Any]],
) -> None:
    oci = document.get("oci")
    if not isinstance(oci, dict):
        return
    if len(image_records) != 1:
        raise ValueError("release manifest OCI subject requires exactly one signed image artifact")
    if oci.get("digest") != image_records[0]["digest"]:
        raise ValueError("release manifest OCI digest does not match the signed image subject")


def _validate_manifest_sbom(
    document: Mapping[str, Any],
    sbom_records: list[Mapping[str, Any]],
    subject: str,
) -> None:
    sbom = document.get("sbom")
    if not isinstance(sbom, dict) or not sbom_records:
        return
    expected_sbom = sbom_records[0]["digest"].split(":", 1)[-1]
    if sbom.get("sha256") != expected_sbom:
        raise ValueError(f"SBOM digest does not match release/build manifest: {subject}")


def _validate_manifest_artifacts(
    root: Path,
    document: Mapping[str, Any],
    subject: str,
) -> None:
    artifacts = document.get("artifacts", [])
    if not isinstance(artifacts, list):
        raise ValueError(f"release/build manifest artifacts must be a list: {subject}")
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            raise ValueError(f"release/build manifest artifact entries must be objects: {subject}")
        _validate_file_binding(
            root,
            artifact.get("path"),
            artifact.get("sha256"),
            "release/build manifest artifact",
        )


def _validate_manifest_bindings(
    root: Path,
    source_sha: str,
    record: Mapping[str, Any],
    image_records: list[Mapping[str, Any]],
    sbom_records: list[Mapping[str, Any]],
) -> None:
    path, _ = _confined_file(root, str(record["subject"]))
    document = _read_json(path)
    _validate_manifest_source(document, source_sha, record)
    _validate_manifest_oci(document, image_records)
    _validate_manifest_sbom(document, sbom_records, str(record["subject"]))
    _validate_manifest_artifacts(root, document, str(record["subject"]))


def _validate_input_bindings(
    root: Path,
    source_sha: str,
    records: list[Mapping[str, Any]],
) -> None:
    image_records = [record for record in records if record["kind"] == "oci-image"]
    sbom_records = [record for record in records if record["kind"] == "sbom"]
    for record in records:
        if record["kind"] == "release-manifest":
            _validate_manifest_bindings(root, source_sha, record, image_records, sbom_records)


def _sign_oci_artifact(
    root: Path,
    name: str,
    subject: str,
    mode: str,
    client: CosignClient | None,
    config: Any,
) -> tuple[str, dict[str, Any]]:
    match = _IMAGE_DIGEST.search(subject)
    if not match:
        raise ValueError(f"OCI subject must be immutable and digest-pinned: {subject}")
    digest = f"sha256:{match.group(1)}"
    payload_rel = f"bundles/{name}.image-reference.txt"
    payload, _ = _confined_output(root, payload_rel)
    if mode == "test":
        signature = TestOnlySigner.sign_oci_image(
            subject, payload_path=payload
        )
    else:
        if client is None:
            raise ValueError("production OCI signing requires a Cosign client")
        bundle_rel = f"bundles/{name}.sigstore.json"
        bundle, _ = _confined_output(root, bundle_rel)
        client.sign_oci_image(subject, bundle_path=bundle, payload_path=payload, config=config)
        signature = _cosign_signature_record(bundle_rel, digest, config, root)
    signature["payload"] = payload_rel
    signature["payload_sha256"] = sha256_file(payload)
    return digest, signature


def _sign_file_artifact(
    root: Path,
    name: str,
    subject: str,
    mode: str,
    client: CosignClient | None,
    config: Any,
) -> tuple[str, dict[str, Any]]:
    artifact_path, _ = _confined_file(root, subject)
    digest = digest_file(artifact_path)
    if mode == "test":
        signature = TestOnlySigner.sign_blob(artifact_path)
    else:
        if client is None:
            raise ValueError("production file signing requires a Cosign client")
        signature = _signed_blob_record(
            artifact_path,
            name=name,
            digest=digest,
            root=root,
            client=client,
            config=config,
        )
    return digest, signature


def _build_artifact_record(
    root: Path,
    item: Mapping[str, Any],
    *,
    mode: str,
    client: CosignClient | None,
    config: Any,
    allow_provenance: bool,
) -> dict[str, Any]:
    if not isinstance(item, Mapping):
        raise ValueError("artifact entries must be objects")
    name = str(item.get("name", "")).strip()
    kind = str(item.get("kind", "")).strip()
    subject = str(item.get("subject", "")).strip()
    profile = str(item.get("profile", "")).strip()
    if not _ARTIFACT_NAME.fullmatch(name):
        raise ValueError(f"invalid artifact name: {name!r}")
    if kind not in ARTIFACT_KINDS or (kind == "provenance" and not allow_provenance):
        raise ValueError(f"unsupported input artifact kind: {kind!r}")
    if not subject:
        raise ValueError(f"artifact {name} has no subject")
    record: dict[str, Any] = {"name": name, "kind": kind, "subject": subject}
    if profile:
        record["profile"] = profile
    if kind == "oci-image":
        digest, signature = _sign_oci_artifact(root, name, subject, mode, client, config)
    else:
        digest, signature = _sign_file_artifact(root, name, subject, mode, client, config)
    record["digest"] = digest
    record["signature"] = signature
    return record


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
        record = _build_artifact_record(
            root,
            item,
            mode=mode,
            client=client,
            config=config,
            allow_provenance=allow_provenance,
        )
        name = record["name"]
        if name in names:
            raise ValueError(f"invalid or duplicate artifact name: {name!r}")
        names.add(name)
        records.append(record)
    return records


def _resolve_signing_client(
    mode: str,
    env: Mapping[str, str],
    policy: SigningPolicy,
    *,
    repository: str,
    source_sha: str,
    workflow: str,
    ref: str,
    invocation_id: str,
    builder_id: str,
    toolchain: Mapping[str, Any],
) -> tuple[Any, Any, bool]:
    if mode == "test":
        if env.get("RELEASE_SIGNING_TEST_MODE") != "1":
            raise SigningPolicyError("test signing requires RELEASE_SIGNING_TEST_MODE=1")
        return None, None, True
    if mode != "keyless":
        raise SigningPolicyError("RELEASE_SIGNING_MODE must be keyless or test")

    client, config = _production_signer(env, policy)
    server = str(env.get("GITHUB_SERVER_URL", "https://github.com")).rstrip("/")
    expected_invocation = f"{server}/{repository}/actions/runs/{env.get('GITHUB_RUN_ID', '')}"
    expected_workflow = f"{workflow}@{policy.mainline_ref}"
    if repository != env.get("GITHUB_REPOSITORY"):
        raise SigningPolicyError("release inventory repository does not match the GitHub workflow repository")
    if ref != env.get("GITHUB_REF") or not env.get("GITHUB_WORKFLOW_REF", "").endswith(expected_workflow):
        raise SigningPolicyError("release provenance workflow/ref does not match the protected signing workflow")
    if invocation_id != expected_invocation or builder_id != "https://github.com/actions/runner-images":
        raise SigningPolicyError("release provenance invocation or builder identity does not match this GitHub Actions run")
    if env.get("SOURCE_SHA") and source_sha != env.get("SOURCE_SHA"):
        raise SigningPolicyError("release inventory source SHA does not match SOURCE_SHA")
    if str(toolchain.get("cosign", "")) != policy.cosign_version:
        raise SigningPolicyError("release provenance Cosign version does not match the pinned policy")
    return client, config, False


def _create_provenance_record(
    root: Path,
    initial_records: list[dict[str, Any]],
    *,
    repository: str,
    source_sha: str,
    workflow: str,
    ref: str,
    invocation_id: str,
    builder_id: str,
    started_on: str,
    finished_on: str,
    toolchain: Mapping[str, Any],
    mode: str,
    client: Any,
    config: Any,
) -> tuple[dict[str, Any], dict[str, Any]]:
    sbom = next(record for record in initial_records if record["kind"] == "sbom")
    toolchain_values = {str(key): str(value) for key, value in toolchain.items()}
    statement = create_provenance(
        repository=repository,
        source_sha=source_sha,
        workflow=workflow,
        ref=ref,
        invocation_id=invocation_id,
        builder_id=builder_id,
        started_on=started_on,
        finished_on=finished_on,
        sbom_digest=sbom["digest"],
        artifacts=[{"name": item["name"], "digest": item["digest"]} for item in initial_records],
        toolchain=toolchain_values,
    )
    statement_path = root / "provenance.json"
    _write_json(statement_path, statement)
    item = {"name": "provenance", "kind": "provenance", "subject": "provenance.json"}
    record = _artifact_records(
        root,
        [item],
        mode=mode,
        client=client,
        config=config,
        allow_provenance=True,
    )[0]
    metadata = {
        "statement": "provenance.json",
        "digest": digest_file(statement_path),
        "toolchain": toolchain_values,
        "workflow": workflow,
        "ref": ref,
        "invocation_id": invocation_id,
        "builder_id": builder_id,
    }
    return metadata, record


def _prepare_inventory_context(
    input_document: Mapping[str, Any],
    root: Path,
    env: Mapping[str, str],
    policy: SigningPolicy,
) -> dict[str, Any]:
    repository = str(input_document.get("repository", "")).strip()
    source_sha = str(input_document.get("source_sha", "")).strip()
    workflow = str(input_document.get("workflow", "")).strip()
    ref = str(input_document.get("ref", "")).strip()
    invocation_id = str(input_document.get("invocation_id", "")).strip()
    builder_id = str(input_document.get("builder_id", "")).strip()
    started_on = str(input_document.get("started_on", "")).strip()
    finished_on = str(input_document.get("finished_on", "")).strip()
    toolchain = input_document.get("toolchain")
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
    client, config, test_mode = _resolve_signing_client(
        mode,
        env,
        policy,
        repository=repository,
        source_sha=source_sha,
        workflow=workflow,
        ref=ref,
        invocation_id=invocation_id,
        builder_id=builder_id,
        toolchain=toolchain,
    )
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
    normalized = _validate_profile_dispositions(
        dispositions, initial_records, test_mode=test_mode
    )
    return {
        "repository": repository,
        "source_sha": source_sha,
        "workflow": workflow,
        "ref": ref,
        "invocation_id": invocation_id,
        "builder_id": builder_id,
        "started_on": started_on,
        "finished_on": finished_on,
        "toolchain": toolchain,
        "mode": mode,
        "client": client,
        "config": config,
        "test_mode": test_mode,
        "initial_records": initial_records,
        "sbom_digest": sboms[0]["digest"],
        "profile_dispositions": normalized,
    }


def _build_inventory_manifest(
    context: Mapping[str, Any],
    root: Path,
    policy: SigningPolicy,
) -> dict[str, Any]:
    provenance_metadata, provenance_record = _create_provenance_record(
        root,
        context["initial_records"],
        repository=context["repository"],
        source_sha=context["source_sha"],
        workflow=context["workflow"],
        ref=context["ref"],
        invocation_id=context["invocation_id"],
        builder_id=context["builder_id"],
        started_on=context["started_on"],
        finished_on=context["finished_on"],
        toolchain=context["toolchain"],
        mode=context["mode"],
        client=context["client"],
        config=context["config"],
    )
    records = context["initial_records"] + [provenance_record]
    manifest = build_release_manifest(
        repository=context["repository"],
        source_sha=context["source_sha"],
        declared_artifacts=[record["name"] for record in records],
        artifacts=records,
        provenance=provenance_metadata,
        policy=policy,
    )
    manifest["profile_dispositions"] = context["profile_dispositions"]
    return manifest


def _sign_inventory_manifest(
    manifest: Mapping[str, Any],
    root: Path,
    context: Mapping[str, Any],
    policy: SigningPolicy,
    env: Mapping[str, str],
) -> tuple[Path, Path]:
    manifest_path = root / "release-signing.json"
    _write_json(manifest_path, manifest)
    signature_path = root / "release-signing.json.signature.json"
    if context["test_mode"]:
        signature = TestOnlySigner.sign_blob(manifest_path)
    else:
        signature = _signed_blob_record(
            manifest_path,
            name="release-signing-inventory",
            digest=digest_file(manifest_path),
            root=root,
            client=context["client"],
            config=context["config"],
        )
    _write_json(signature_path, {"signature": signature})
    if not context["test_mode"]:
        client = context["client"]
        verify_manifest_signatures(manifest, manifest_root=root, policy=policy, cosign_client=client)
        client.verify_blob(
            artifact_path=manifest_path,
            bundle_path=root / signature["bundle"],
            identity=signature["identity"],
            issuer=signature["oidc_issuer"],
        )
        verify_signing_inventory(
            manifest_path,
            signature_path,
            expected_source_sha=context["source_sha"],
            expected_repository=context["repository"],
            policy=policy,
            cosign_client=client,
            env=env,
        )
    return manifest_path, signature_path


def _prepare_output_context(
    output_dir: Path,
    env: Mapping[str, str] | None,
    policy: Any | None,
) -> tuple[dict[str, str], Any, Path]:
    env_values = dict(os.environ if env is None else env)
    signing_policy = policy or load_policy()
    root = output_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    return env_values, signing_policy, root


def create_signing_inventory(
    input_document: Mapping[str, Any],
    output_dir: Path,
    *,
    env: Mapping[str, str] | None = None,
    policy: Any | None = None,
) -> dict[str, Any]:
    env, policy, root = _prepare_output_context(output_dir, env, policy)
    context = _prepare_inventory_context(input_document, root, env, policy)
    manifest = _build_inventory_manifest(context, root, policy)
    manifest_path, signature_path = _sign_inventory_manifest(
        manifest, root, context, policy, env
    )
    return {
        "status": "test-only" if context["test_mode"] else "verified",
        "manifest": str(manifest_path),
        "signature": str(signature_path),
        "artifact_count": len(manifest["artifacts"]),
    }


def _load_inventory(
    manifest_path: Path,
    signature_path: Path,
    *,
    expected_source_sha: str | None,
    expected_repository: str | None,
    policy: SigningPolicy,
) -> tuple[Path, dict[str, Any], dict[str, Any], str, str]:
    manifest_path = manifest_path.resolve()
    root = manifest_path.parent
    manifest = _read_json(manifest_path)
    validate_release_manifest(
        manifest,
        manifest.get("declared_artifacts", []),
        manifest_root=root,
        allow_test_only=False,
        policy=policy,
    )
    if expected_source_sha and manifest.get("source_sha") != expected_source_sha:
        raise ValueError("release-signing inventory source SHA mismatch")
    if expected_repository and manifest.get("repository") != expected_repository:
        raise ValueError("release-signing inventory repository mismatch")
    signature_path = signature_path.resolve()
    try:
        signature_path.relative_to(root)
    except ValueError as exc:
        raise ValueError("inventory signature sidecar escapes the signing root") from exc
    sidecar = _read_json(signature_path)
    signature = sidecar.get("signature")
    if not isinstance(signature, dict):
        raise ValueError("inventory signature sidecar is missing its signature record")
    if signature.get("subject_digest") != digest_file(manifest_path):
        raise ValueError("inventory signature sidecar does not bind the manifest digest")
    if signature.get("status") != "signed" or signature.get("method") != "cosign-keyless":
        raise ValueError("inventory signature is not a production Cosign signature")
    identity = str(signature.get("identity", ""))
    issuer = str(signature.get("oidc_issuer", ""))
    validate_signing_identity(policy, identity, issuer)
    return root, manifest, signature, identity, issuer


def _validate_inventory_identity(
    manifest: Mapping[str, Any],
    identity: str,
    issuer: str,
    policy: SigningPolicy,
) -> dict[str, Any]:
    prefix = f"https://github.com/{manifest['repository']}/"
    if not identity.startswith(prefix):
        raise ValueError("inventory signature identity is not bound to the manifest repository")
    workflow_identity = identity[len(prefix):]
    workflow, separator, ref = workflow_identity.partition("@")
    if not separator:
        raise ValueError("inventory signature identity does not contain a workflow ref")
    for artifact in manifest["artifacts"]:
        signature = artifact["signature"]
        if signature.get("identity") != identity or signature.get("oidc_issuer") != issuer:
            raise ValueError("artifact signatures do not share the inventory workflow identity and issuer")
    provenance = manifest.get("provenance")
    if not isinstance(provenance, dict):
        raise ValueError("release-signing inventory is missing provenance metadata")
    if provenance.get("workflow") != workflow or provenance.get("ref") != ref:
        raise ValueError("provenance workflow/ref does not match the signing certificate identity")
    invocation = str(provenance.get("invocation_id", ""))
    invocation_prefix = f"https://github.com/{manifest['repository']}/actions/runs/"
    if not invocation.startswith(invocation_prefix) or not invocation[len(invocation_prefix):].isdigit():
        raise ValueError("provenance invocation ID is not a run URL for the declared repository")
    if provenance.get("builder_id") != "https://github.com/actions/runner-images":
        raise ValueError("provenance builder identity does not match the hosted GitHub Actions runner")
    toolchain = provenance.get("toolchain")
    if not isinstance(toolchain, dict) or toolchain.get("cosign") != policy.cosign_version:
        raise ValueError("provenance Cosign version does not match the pinned signing policy")
    return provenance


def _verify_inventory_provenance(
    root: Path,
    manifest: Mapping[str, Any],
    provenance: Mapping[str, Any],
) -> None:
    statement_path, _ = _confined_file(root, str(provenance.get("statement", "")))
    if digest_file(statement_path) != provenance.get("digest"):
        raise ValueError("provenance statement digest mismatch")
    try:
        statement = json.loads(statement_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError("provenance statement is not valid JSON") from error
    sboms = [item for item in manifest["artifacts"] if item["kind"] == "sbom"]
    if len(sboms) != 1:
        raise ValueError("release-signing inventory must declare exactly one SBOM")
    expected_artifacts = [
        {"name": item["name"], "digest": item["digest"]}
        for item in manifest["artifacts"]
        if item["kind"] != "provenance"
    ]
    verify_provenance(
        statement,
        expected_source_sha=str(manifest["source_sha"]),
        expected_sbom_digest=sboms[0]["digest"],
        expected_toolchain=provenance["toolchain"],
        expected_artifacts=expected_artifacts,
    )


def verify_signing_inventory(
    manifest_path: Path,
    signature_path: Path,
    *,
    expected_source_sha: str | None = None,
    expected_repository: str | None = None,
    policy: Any | None = None,
    cosign_client: Any | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    manifest_path = manifest_path.resolve()
    policy = policy or load_policy()
    root, manifest, signature, identity, issuer = _load_inventory(
        manifest_path,
        signature_path,
        expected_source_sha=expected_source_sha,
        expected_repository=expected_repository,
        policy=policy,
    )
    client = cosign_client or CosignClient(policy, env=env)
    bundle_path, _ = _confined_file(root, str(signature.get("bundle", "")))
    if sha256_file(bundle_path) != signature.get("bundle_sha256"):
        raise ValueError("inventory signature bundle digest mismatch")
    client.verify_blob(
        artifact_path=manifest_path,
        bundle_path=bundle_path,
        identity=identity,
        issuer=issuer,
    )
    verify_manifest_signatures(manifest, manifest_root=root, policy=policy, cosign_client=client)
    provenance = _validate_inventory_identity(manifest, identity, issuer, policy)
    _verify_inventory_provenance(root, manifest, provenance)
    dispositions = manifest.get("profile_dispositions", [])
    if not isinstance(dispositions, list):
        raise ValueError("release-signing profile_dispositions must be a list")
    _validate_profile_dispositions(dispositions, manifest["artifacts"], test_mode=False)
    return {
        "status": "verified",
        "source_sha": manifest["source_sha"],
        "repository": manifest["repository"],
        "artifact_count": len(manifest["artifacts"]),
        "identity": identity,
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
    env, policy, root = _prepare_output_context(output_dir, env, policy)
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


def _copy_firmware_file(
    source_root: Path,
    output_root: Path,
    relative: str,
    expected_sha: Any,
    label: str,
) -> None:
    if not expected_sha:
        raise ValueError(f"{label} is missing its SHA-256 digest")
    source_file, _ = _confined_file(source_root, relative)
    target_file, _ = _confined_output(output_root, relative)
    if source_file != target_file:
        shutil.copy2(source_file, target_file)
    if sha256_file(target_file) != expected_sha:
        raise ValueError(f"{label} digest mismatch: {relative}")


def _copy_firmware_build_inputs(
    build_manifest_path: Path,
    output_dir: Path,
) -> tuple[Path, dict[str, Any]]:
    root = output_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    build_manifest_path = build_manifest_path.resolve()
    source_root = build_manifest_path.parent
    build_target, _ = _confined_output(root, "build-manifest.json")
    if build_manifest_path != build_target:
        shutil.copy2(build_manifest_path, build_target)
    build = _read_json(build_target)
    if not isinstance(build, dict):
        raise ValueError("firmware build manifest must be a JSON object")
    artifacts = build.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise ValueError("firmware build manifest must declare at least one artifact")
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            raise ValueError("firmware build artifact entries must be objects")
        _copy_firmware_file(
            source_root,
            root,
            str(artifact.get("path", "")).strip(),
            artifact.get("sha256"),
            "firmware artifact",
        )
    sbom = build.get("sbom")
    if not isinstance(sbom, dict):
        raise ValueError("firmware build manifest must declare an SBOM object")
    _copy_firmware_file(
        source_root, root, str(sbom.get("path", "")).strip(), sbom.get("sha256"), "firmware SBOM"
    )
    notices = build.get("notices")
    if isinstance(notices, dict):
        for path_key, digest_key in (
            ("manifest_path", "manifest_sha256"),
            ("markdown_path", "markdown_sha256"),
        ):
            relative = str(notices.get(path_key) or "").strip()
            if relative:
                _copy_firmware_file(
                    source_root, root, relative, notices.get(digest_key), "firmware license notice"
                )
    return root, build


def _validate_firmware_build(
    build: Mapping[str, Any],
    env: Mapping[str, str],
) -> tuple[str, str, str]:
    source = build.get("source")
    profile = build.get("profile")
    build_info = build.get("build")
    verification = build.get("verification")
    if not all(isinstance(item, dict) for item in (source, profile, build_info, verification)):
        raise ValueError("firmware build manifest is missing source, profile, build, or verification objects")
    repository = str(source.get("repository", "")).strip()
    source_sha = str(source.get("commit_sha", "")).strip()
    profile_id = str(profile.get("profile_id", "")).strip()
    if not repository or not _SOURCE_SHA.fullmatch(source_sha):
        raise ValueError("firmware build manifest repository and source commit are required")
    if env.get("GITHUB_REPOSITORY") and repository != env.get("GITHUB_REPOSITORY"):
        raise ValueError("firmware build manifest repository does not match the GitHub workflow repository")
    if env.get("SOURCE_SHA") and source_sha != env.get("SOURCE_SHA"):
        raise ValueError("firmware build manifest source SHA does not match SOURCE_SHA")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", profile_id):
        raise ValueError("firmware build manifest profile ID is invalid")
    if profile.get("physical_status") != "UNVERIFIED":
        raise ValueError("firmware signing cannot claim physical acceptance")
    if profile.get("installed_devices") not in ([], None) or profile.get("driver_ids") not in ([], None):
        raise ValueError("firmware build manifest cannot claim installed devices or accepted drivers")
    if build_info.get("locked") is not True or build_info.get("result") != "passed":
        raise ValueError("firmware signing requires a successful locked build")
    if verification.get("physical_acceptance") != "not_claimed":
        raise ValueError("firmware signing cannot claim physical acceptance")
    return repository, source_sha, profile_id


def _firmware_artifact_records(
    build: Mapping[str, Any],
    profile_id: str,
) -> list[dict[str, Any]]:
    sbom = build["sbom"]
    records = [
        {
            "name": "firmware-build-manifest",
            "kind": "release-manifest",
            "subject": "build-manifest.json",
            "profile": profile_id,
        },
        {
            "name": "firmware-sbom",
            "kind": "sbom",
            "subject": str(sbom["path"]),
            "profile": profile_id,
        },
    ]
    for index, artifact in enumerate(build["artifacts"]):
        records.append({
            "name": f"firmware-{profile_id}-{index:02d}",
            "kind": "firmware",
            "subject": str(artifact["path"]),
            "profile": profile_id,
        })
    notices = build.get("notices")
    if isinstance(notices, dict):
        for path_key, suffix in (
            ("manifest_path", "license-notices-manifest"),
            ("markdown_path", "license-notices-markdown"),
        ):
            relative = str(notices.get(path_key) or "").strip()
            if relative:
                records.append({
                    "name": f"firmware-{profile_id}-{suffix}",
                    "kind": "firmware",
                    "subject": relative,
                    "profile": profile_id,
                })
    return records


def create_firmware_signing_inventory(
    build_manifest_path: Path,
    output_dir: Path,
    *,
    env: Mapping[str, str] | None = None,
    policy: Any | None = None,
) -> dict[str, Any]:
    env, policy, output_root = _prepare_output_context(output_dir, env, policy)
    root, build = _copy_firmware_build_inputs(build_manifest_path, output_root)
    repository, source_sha, profile_id = _validate_firmware_build(build, env)
    runtime = _runtime_fields(
        env,
        ".github/workflows/firmware-matrix.yml",
        {
            "cosign": policy.cosign_version,
            "rust": build["build"]["toolchain"],
            "target_triple": build["build"]["target_triple"],
            "grype": env.get("GRYPE_VERSION", "v0.124.0"),
            "firmware_matrix_schema": str(build.get("schema_version", "")),
        },
    )
    status = "test-only" if str(env.get("RELEASE_SIGNING_MODE", "")).lower() == "test" else "signed"
    document = {
        **runtime,
        "source_sha": source_sha,
        "artifacts": _firmware_artifact_records(build, profile_id),
        "profile_dispositions": [{
            "profile": profile_id,
            "status": status,
            "physical_status": build["profile"]["physical_status"],
        }],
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
