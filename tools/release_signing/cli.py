"""Command-line entrypoint for release inventory, provenance, and Cosign operations."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from .cosign import CosignClient, CosignCommandError, TestOnlySigner
from .manifest import ReleaseManifestError, digest_file, sha256_file, validate_release_manifest
from .policy import SigningConfig, SigningMode, SigningPolicy, SigningPolicyError, load_policy, resolve_signing_config, verify_mainline_commit_record
from .provenance import ProvenanceError, create_provenance, verify_provenance


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read JSON input {path}") from exc


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _signing_environment(args: argparse.Namespace) -> dict[str, str]:
    environment = dict(os.environ)
    overrides = {
        "mode": "RELEASE_SIGNING_MODE",
        "key_ref": "COSIGN_KEY_REF",
        "identity": "COSIGN_CERTIFICATE_IDENTITY",
        "issuer": "COSIGN_CERTIFICATE_OIDC_ISSUER",
    }
    for argument, variable in overrides.items():
        value = getattr(args, argument, None)
        if value:
            environment[variable] = value
    if getattr(args, "mode", None) == SigningMode.TEST.value:
        environment["RELEASE_SIGNING_TEST_MODE"] = "1"
    return environment


def _record_output(args: argparse.Namespace, record: dict[str, Any]) -> None:
    if getattr(args, "record", None):
        _write_json(Path(args.record), record)
    print(json.dumps(record, sort_keys=True))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m tools.release_signing")
    commands = parser.add_subparsers(dest="command", required=True)

    mainline = commands.add_parser("verify-mainline", help="verify the exact GitHub-signed protected mainline commit")
    mainline.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    mainline.add_argument("--sha", default=os.environ.get("GITHUB_SHA", ""))
    mainline.add_argument("--ref", default=os.environ.get("GITHUB_REF", ""))
    mainline.add_argument("--record", help="use a saved GitHub commit API response instead of gh api")

    manifest = commands.add_parser("validate-manifest", help="validate release artifact completeness and digest binding")
    manifest.add_argument("--manifest", required=True)
    manifest.add_argument("--declared", help="JSON file containing the authoritative declared artifact-name list")

    provenance = commands.add_parser("create-provenance", help="create an in-toto SLSA v1 provenance statement")
    provenance.add_argument("--input", required=True, help="JSON object accepted by create_provenance")
    provenance.add_argument("--output", required=True)

    verify_prov = commands.add_parser("verify-provenance", help="verify source, toolchain, SBOM, and artifact bindings")
    verify_prov.add_argument("--statement", required=True)
    verify_prov.add_argument("--source-sha", required=True)
    verify_prov.add_argument("--sbom-digest", required=True)
    verify_prov.add_argument("--toolchain", help="JSON file containing the expected toolchain map")
    verify_prov.add_argument("--artifacts", help="JSON file containing the expected artifact subject list")

    sign_blob = commands.add_parser("sign-blob", help="sign a file artifact with keyless OIDC or a protected KMS key")
    sign_blob.add_argument("--artifact", required=True)
    sign_blob.add_argument("--bundle", required=True)
    _add_signing_options(sign_blob)

    sign_image = commands.add_parser("sign-image", help="sign an immutable OCI image digest")
    sign_image.add_argument("--image", required=True)
    sign_image.add_argument("--bundle", required=True)
    sign_image.add_argument("--payload", required=True, help="release payload file containing the exact image@sha256 reference")
    _add_signing_options(sign_image)

    verify_blob = commands.add_parser("verify-blob", help="verify a file signature offline")
    verify_blob.add_argument("--artifact", required=True)
    verify_blob.add_argument("--bundle", required=True)
    _add_verification_options(verify_blob)

    verify_image = commands.add_parser("verify-image", help="verify an immutable OCI image signature offline")
    verify_image.add_argument("--image", required=True)
    verify_image.add_argument("--bundle", required=True)
    verify_image.add_argument("--payload", required=True)
    _add_verification_options(verify_image)

    hash_file = commands.add_parser("hash-file", help="compute a SHA-256 artifact digest")
    hash_file.add_argument("--path", required=True)
    return parser


def _add_signing_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--mode", choices=[mode.value for mode in SigningMode])
    parser.add_argument("--key-ref")
    parser.add_argument("--identity")
    parser.add_argument("--issuer")
    parser.add_argument("--record")


def _add_verification_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--identity")
    parser.add_argument("--issuer")
    parser.add_argument("--public-key")


def _fetch_commit_record(args: argparse.Namespace) -> Any:
    if args.record:
        return _read_json(Path(args.record))
    result = subprocess.run(
        ["gh", "api", f"repos/{args.repo}/commits/{args.sha}"],
        check=False,
        capture_output=True,
        text=True,
        env=dict(os.environ),
    )
    if result.returncode != 0:
        raise SigningPolicyError("GitHub commit verification API lookup failed")
    return json.loads(result.stdout)


def _handle_mainline(args: argparse.Namespace, policy: SigningPolicy) -> int:
    if not args.repo or not args.sha or not args.ref:
        raise SigningPolicyError("repo, sha, and protected ref are required")
    result = verify_mainline_commit_record(
        _fetch_commit_record(args),
        expected_sha=args.sha,
        protected_ref=args.ref,
        policy=policy,
    )
    print(json.dumps(result, sort_keys=True))
    return 0


def _handle_manifest(args: argparse.Namespace, policy: SigningPolicy) -> int:
    path = Path(args.manifest).resolve()
    manifest = _read_json(path)
    declared = _read_json(Path(args.declared)) if args.declared else manifest.get("declared_artifacts", [])
    validate_release_manifest(
        manifest,
        declared,
        manifest_root=path.parent,
        allow_test_only=False,
        policy=policy,
    )
    print(json.dumps({"valid": True, "artifact_count": len(manifest["artifacts"])}))
    return 0


def _handle_create_provenance(args: argparse.Namespace, policy: SigningPolicy) -> int:
    value = create_provenance(**_read_json(Path(args.input)))
    output = Path(args.output)
    _write_json(output, value)
    print(json.dumps({"path": str(output), "digest": digest_file(output)}, sort_keys=True))
    return 0


def _handle_verify_provenance(args: argparse.Namespace, policy: SigningPolicy) -> int:
    verify_provenance(
        _read_json(Path(args.statement)),
        expected_source_sha=args.source_sha,
        expected_sbom_digest=args.sbom_digest,
        expected_toolchain=_read_json(Path(args.toolchain)) if args.toolchain else None,
        expected_artifacts=_read_json(Path(args.artifacts)) if args.artifacts else None,
    )
    print(json.dumps({"valid": True, "source_sha": args.source_sha}, sort_keys=True))
    return 0


def _signed_record(config: SigningConfig, bundle: Path, subject_digest: str) -> dict[str, Any]:
    record = {
        "status": "signed",
        "method": "cosign-keyless" if config.mode is SigningMode.KEYLESS else "cosign-kms",
        "subject_digest": subject_digest,
        "bundle": str(bundle),
        "bundle_sha256": sha256_file(bundle),
    }
    if config.mode is SigningMode.KEYLESS:
        record.update({"identity": config.identity, "oidc_issuer": config.issuer})
    else:
        record["key_ref"] = config.key_ref
    return record


def _handle_sign_blob(args: argparse.Namespace, policy: SigningPolicy, environment: dict[str, str], config: SigningConfig) -> int:
    artifact = Path(args.artifact)
    if config.mode is SigningMode.TEST:
        _record_output(args, TestOnlySigner.sign_blob(artifact))
        return 0
    bundle = CosignClient(policy, env=environment).sign_blob(artifact, bundle_path=Path(args.bundle), config=config)
    _record_output(args, _signed_record(config, bundle, digest_file(artifact)))
    return 0


def _handle_sign_image(args: argparse.Namespace, policy: SigningPolicy, environment: dict[str, str], config: SigningConfig) -> int:
    payload = Path(args.payload)
    if config.mode is SigningMode.TEST:
        record = TestOnlySigner.sign_oci_image(args.image, payload_path=payload)
        record["payload"] = args.payload
        _record_output(args, record)
        return 0
    bundle = CosignClient(policy, env=environment).sign_oci_image(
        args.image,
        payload_path=payload,
        bundle_path=Path(args.bundle),
        config=config,
    )
    digest = "sha256:" + args.image.rsplit("@sha256:", 1)[1]
    record = _signed_record(config, bundle, digest)
    record.update({"payload": args.payload, "payload_sha256": sha256_file(payload)})
    _record_output(args, record)
    return 0


def _handle_sign(args: argparse.Namespace, policy: SigningPolicy) -> int:
    environment = _signing_environment(args)
    config = resolve_signing_config(environment, policy=policy)
    if args.command == "sign-blob":
        return _handle_sign_blob(args, policy, environment, config)
    return _handle_sign_image(args, policy, environment, config)


def _require_keyless_identity(args: argparse.Namespace) -> tuple[str, str]:
    if not args.identity or not args.issuer:
        raise SigningPolicyError("keyless verification requires identity and issuer")
    return args.identity, args.issuer


def _handle_verify_blob(args: argparse.Namespace, client: CosignClient) -> None:
    artifact = Path(args.artifact)
    bundle = Path(args.bundle)
    if args.public_key:
        client.verify_blob_with_key(artifact, bundle_path=bundle, public_key_path=Path(args.public_key))
        return
    identity, issuer = _require_keyless_identity(args)
    client.verify_blob(artifact, bundle_path=bundle, identity=identity, issuer=issuer)


def _handle_verify_image(args: argparse.Namespace, client: CosignClient) -> None:
    payload = Path(args.payload)
    bundle = Path(args.bundle)
    if args.public_key:
        client.verify_oci_image_with_key(
            args.image,
            payload_path=payload,
            bundle_path=bundle,
            public_key_path=Path(args.public_key),
        )
        return
    identity, issuer = _require_keyless_identity(args)
    client.verify_oci_image(
        args.image,
        payload_path=payload,
        bundle_path=bundle,
        identity=identity,
        issuer=issuer,
    )


def _handle_verify(args: argparse.Namespace, policy: SigningPolicy) -> int:
    client = CosignClient(policy)
    if args.command == "verify-blob":
        _handle_verify_blob(args, client)
    else:
        _handle_verify_image(args, client)
    print(json.dumps({"verified": True}, sort_keys=True))
    return 0


def _handle_hash(args: argparse.Namespace, policy: SigningPolicy) -> int:
    print(digest_file(Path(args.path)))
    return 0


def _dispatch(args: argparse.Namespace, policy: SigningPolicy) -> int:
    handlers: dict[str, Callable[[argparse.Namespace, SigningPolicy], int]] = {
        "verify-mainline": _handle_mainline,
        "validate-manifest": _handle_manifest,
        "create-provenance": _handle_create_provenance,
        "verify-provenance": _handle_verify_provenance,
        "sign-blob": _handle_sign,
        "sign-image": _handle_sign,
        "verify-blob": _handle_verify,
        "verify-image": _handle_verify,
        "hash-file": _handle_hash,
    }
    return handlers[args.command](args, policy)


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        return _dispatch(args, load_policy())
    except (SigningPolicyError, CosignCommandError, ReleaseManifestError, ProvenanceError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"release-signing: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
