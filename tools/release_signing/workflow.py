from __future__ import annotations

import argparse
import json
import os
import re
import sys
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
        else:
            if not reason:
                raise ValueError(f"profile {profile} disposition {status} requires a reason")
            if matching:
                raise ValueError(f"profile {profile} is marked {status} but has firmware artifacts")
        normalized.append({"profile": profile, "status": status, **({"reason": reason} if reason else {})})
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
    else:
        raise SigningPolicyError("RELEASE_SIGNING_MODE must be keyless or test")

    initial_records = _artifact_records(
        root, items, mode=mode, client=client, config=config
    )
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
    manifest = _read_json(manifest_path)
    signature = _read_json(signature_path)
    if manifest.get("source_sha") != expected_source_sha:
        raise ValueError("release-signing inventory source SHA does not match the expected source")
    if expected_repository and manifest.get("repository") != expected_repository:
        raise ValueError("release-signing inventory repository does not match the expected repository")
    validate_release_manifest(
        manifest, manifest_root=root, allow_test_only=False, policy=policy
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
    _validate_profile_dispositions(
        manifest.get("profile_dispositions", []), manifest["artifacts"], test_mode=False
    )
    return {
        "status": "verified",
        "repository": manifest["repository"],
        "source_sha": manifest["source_sha"],
        "artifact_count": len(manifest["artifacts"]),
        "inventory_digest": inventory_digest,
    }


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create and verify release-signing inventories.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    create_parser = subparsers.add_parser("create")
    create_parser.add_argument("--input", type=Path, required=True)
    create_parser.add_argument("--output-dir", type=Path, required=True)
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
