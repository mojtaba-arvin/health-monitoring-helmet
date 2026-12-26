"""Command-line entrypoint for release inventory, provenance, and Cosign operations."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from .cosign import CosignClient, CosignCommandError, TestOnlySigner
from .manifest import (
    ReleaseManifestError,
    digest_file,
    sha256_file,
    validate_release_manifest,
)
from .policy import (
    SigningMode,
    SigningPolicyError,
    load_policy,
    resolve_signing_config,
    verify_mainline_commit_record,
)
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
    if getattr(args, "mode", None):
        environment["RELEASE_SIGNING_MODE"] = args.mode
    if getattr(args, "mode", None) == SigningMode.TEST.value:
        environment["RELEASE_SIGNING_TEST_MODE"] = "1"
    if getattr(args, "key_ref", None):
        environment["COSIGN_KEY_REF"] = args.key_ref
    if getattr(args, "identity", None):
        environment["COSIGN_CERTIFICATE_IDENTITY"] = args.identity
    if getattr(args, "issuer", None):
        environment["COSIGN_CERTIFICATE_OIDC_ISSUER"] = args.issuer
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
    sign_blob.add_argument("--mode", choices=[m.value for m in SigningMode])
    sign_blob.add_argument("--key-ref")
    sign_blob.add_argument("--identity")
    sign_blob.add_argument("--issuer")
    sign_blob.add_argument("--record")

    sign_image = commands.add_parser("sign-image", help="sign an immutable OCI image digest")
    sign_image.add_argument("--image", required=True)
    sign_image.add_argument("--bundle", required=True)
    sign_image.add_argument("--payload", required=True, help="release payload file containing the exact image@sha256 reference")
    sign_image.add_argument("--mode", choices=[m.value for m in SigningMode])
    sign_image.add_argument("--key-ref")
    sign_image.add_argument("--identity")
    sign_image.add_argument("--issuer")
    sign_image.add_argument("--record")

    verify_blob = commands.add_parser("verify-blob", help="verify a file signature offline")
    verify_blob.add_argument("--artifact", required=True)
    verify_blob.add_argument("--bundle", required=True)
    verify_blob.add_argument("--identity")
    verify_blob.add_argument("--issuer")
    verify_blob.add_argument("--public-key")

    verify_image = commands.add_parser("verify-image", help="verify an immutable OCI image signature offline")
    verify_image.add_argument("--image", required=True)
    verify_image.add_argument("--bundle", required=True)
    verify_image.add_argument("--payload", required=True)
    verify_image.add_argument("--identity")
    verify_image.add_argument("--issuer")
    verify_image.add_argument("--public-key")

    hash_file = commands.add_parser("hash-file", help="compute a SHA-256 artifact digest")
    hash_file.add_argument("--path", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        policy = load_policy()
        if args.command == "verify-mainline":
            if not args.repo or not args.sha or not args.ref:
                raise SigningPolicyError("repo, sha, and protected ref are required")
            if args.record:
                record = _read_json(Path(args.record))
            else:
                result = subprocess.run(
                    ["gh", "api", f"repos/{args.repo}/commits/{args.sha}"],
                    check=False,
                    capture_output=True,
                    text=True,
                    env=dict(os.environ),
                )
                if result.returncode != 0:
                    raise SigningPolicyError("GitHub commit verification API lookup failed")
                record = json.loads(result.stdout)
            verified = verify_mainline_commit_record(
                record,
                expected_sha=args.sha,
                protected_ref=args.ref,
                policy=policy,
            )
            print(json.dumps(verified, sort_keys=True))
            return 0

        if args.command == "validate-manifest":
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

        if args.command == "create-provenance":
            value = create_provenance(**_read_json(Path(args.input)))
            output = Path(args.output)
            _write_json(output, value)
            print(json.dumps({"path": str(output), "digest": digest_file(output)}, sort_keys=True))
            return 0

        if args.command == "verify-provenance":
            statement = _read_json(Path(args.statement))
            toolchain = _read_json(Path(args.toolchain)) if args.toolchain else None
            artifacts = _read_json(Path(args.artifacts)) if args.artifacts else None
            verify_provenance(
                statement,
                expected_source_sha=args.source_sha,
                expected_sbom_digest=args.sbom_digest,
                expected_toolchain=toolchain,
                expected_artifacts=artifacts,
            )
            print(json.dumps({"valid": True, "source_sha": args.source_sha}, sort_keys=True))
            return 0

        if args.command in ("sign-blob", "sign-image"):
            environment = _signing_environment(args)
            config = resolve_signing_config(environment, policy=policy)
            if args.command == "sign-blob" and config.mode is SigningMode.TEST:
                record = TestOnlySigner.sign_blob(Path(args.artifact))
                _record_output(args, record)
                return 0
            if args.command == "sign-image" and config.mode is SigningMode.TEST:
                record = TestOnlySigner.sign_oci_image(args.image, payload_path=Path(args.payload))
                record["payload"] = args.payload
                _record_output(args, record)
                return 0
            client = CosignClient(policy, env=environment)
            if args.command == "sign-blob":
                bundle = client.sign_blob(Path(args.artifact), bundle_path=Path(args.bundle), config=config)
                subject_digest = digest_file(Path(args.artifact))
            else:
                bundle = client.sign_oci_image(
                    args.image,
                    payload_path=Path(args.payload),
                    bundle_path=Path(args.bundle),
                    config=config,
                )
                subject_digest = "sha256:" + args.image.rsplit("@sha256:", 1)[1]
            record = {
                "status": "signed",
                "method": "cosign-keyless" if config.mode is SigningMode.KEYLESS else "cosign-kms",
                "subject_digest": subject_digest,
                "bundle": str(bundle),
                "bundle_sha256": sha256_file(bundle),
            }
            if args.command == "sign-image":
                record["payload"] = args.payload
                record["payload_sha256"] = sha256_file(Path(args.payload))
            if config.mode is SigningMode.KEYLESS:
                record["identity"] = config.identity
                record["oidc_issuer"] = config.issuer
            else:
                record["key_ref"] = config.key_ref
            _record_output(args, record)
            return 0

        if args.command in ("verify-blob", "verify-image"):
            client = CosignClient(policy)
            if args.command == "verify-blob":
                if args.public_key:
                    client.verify_blob_with_key(
                        Path(args.artifact),
                        bundle_path=Path(args.bundle),
                        public_key_path=Path(args.public_key),
                    )
                else:
                    if not args.identity or not args.issuer:
                        raise SigningPolicyError("keyless verification requires identity and issuer")
                    client.verify_blob(
                        Path(args.artifact),
                        bundle_path=Path(args.bundle),
                        identity=args.identity,
                        issuer=args.issuer,
                    )
            else:
                if args.public_key:
                    client.verify_oci_image_with_key(
                        args.image,
                        payload_path=Path(args.payload),
                        bundle_path=Path(args.bundle),
                        public_key_path=Path(args.public_key),
                    )
                else:
                    if not args.identity or not args.issuer:
                        raise SigningPolicyError("keyless verification requires identity and issuer")
                    client.verify_oci_image(
                        args.image,
                        payload_path=Path(args.payload),
                        bundle_path=Path(args.bundle),
                        identity=args.identity,
                        issuer=args.issuer,
                    )
            print(json.dumps({"verified": True}, sort_keys=True))
            return 0

        if args.command == "hash-file":
            print(digest_file(Path(args.path)))
            return 0
        raise AssertionError("unhandled release-signing command")
    except (SigningPolicyError, CosignCommandError, ReleaseManifestError, ProvenanceError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"release-signing: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
