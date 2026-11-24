#!/usr/bin/env python3
"""Validate the append-only evidence index and claims registry."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any

from tools.evidence_manifest import ManifestError, validate_manifest

SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
STATUSES = {"success", "failure", "cancelled", "skipped", "incomplete"}
CLAIM_LABELS = {"implementation-verification", "physiological-validation"}


class ClaimsError(ValueError):
    """Raised when evidence index or claims metadata is invalid."""


def _safe_repo_file(root: Path, value: object, *, prefix: str) -> Path:
    if not isinstance(value, str) or not value or "\\" in value:
        raise ClaimsError("index manifest_path must be a canonical repository path")
    candidate = PurePosixPath(value)
    if candidate.is_absolute() or candidate.as_posix() != value or any(part in {"", ".", ".."} for part in candidate.parts):
        raise ClaimsError("index manifest_path must be canonical and repository-relative")
    if not value.startswith(prefix):
        raise ClaimsError("index manifest_path is outside the allowed evidence path")
    base = root.resolve()
    resolved = (base / Path(*candidate.parts)).resolve()
    if base not in resolved.parents or not resolved.is_file():
        raise ClaimsError("indexed manifest file is missing or escapes the repository")
    return resolved


def load_index(root: Path) -> dict[str, dict[str, Any]]:
    index_path = root / "evidence/index.jsonl"
    if not index_path.exists():
        return {}
    indexed: dict[str, dict[str, Any]] = {}
    for line_number, line in enumerate(index_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ClaimsError(f"index line {line_number} is invalid JSON") from exc
        required = {"manifest_sha256", "manifest_path", "code_sha", "status", "run_id"}
        if not isinstance(item, dict) or set(item) != required:
            raise ClaimsError(f"index line {line_number} has an invalid schema")
        manifest_hash = item["manifest_sha256"]
        if not isinstance(manifest_hash, str) or not SHA256.fullmatch(manifest_hash):
            raise ClaimsError(f"index line {line_number} has an invalid manifest hash")
        if manifest_hash in indexed:
            raise ClaimsError(f"duplicate manifest hash in index: {manifest_hash}")
        if not isinstance(item["code_sha"], str) or not COMMIT.fullmatch(item["code_sha"]):
            raise ClaimsError(f"index line {line_number} has an invalid code SHA")
        if not isinstance(item["status"], str) or item["status"] not in STATUSES:
            raise ClaimsError(f"index line {line_number} has an invalid status")
        if type(item["run_id"]) is not int or item["run_id"] < 1:
            raise ClaimsError(f"index line {line_number} has an invalid run ID")
        manifest_path = _safe_repo_file(root, item["manifest_path"], prefix="evidence/runs/")
        payload = manifest_path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != manifest_hash:
            raise ClaimsError(f"indexed manifest hash mismatch: {item['manifest_path']}")
        try:
            manifest = json.loads(payload)
            validate_manifest(manifest, root=root)
        except (json.JSONDecodeError, ManifestError) as exc:
            raise ClaimsError(f"indexed manifest is invalid: {item['manifest_path']}: {exc}") from exc
        run = manifest["run"]
        if run["commit_sha"] != item["code_sha"] or run["run_id"] != item["run_id"] or run["conclusion"] != item["status"]:
            raise ClaimsError(f"index metadata does not match manifest: {item['manifest_path']}")
        indexed[manifest_hash] = item
    return indexed


def commit_is_in_main(code_sha: str, root: Path) -> bool:
    for ref in ("origin/main", "main"):
        result = subprocess.run(
            ["git", "merge-base", "--is-ancestor", code_sha, ref],
            cwd=root, text=True, capture_output=True, check=False,
        )
        if result.returncode == 0:
            return True
    return False


def load_claims(root: Path) -> list[dict[str, Any]]:
    claims_path = root / "evidence/claims.yaml"
    if not claims_path.exists():
        return []
    try:
        data = json.loads(claims_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ClaimsError("claims.yaml must be valid JSON-compatible YAML") from exc
    if not isinstance(data, dict) or set(data) != {"schema_version", "claims"} or type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ClaimsError("claims.yaml must use schema_version 1 and a claims list")
    if not isinstance(data["claims"], list):
        raise ClaimsError("claims must be a list")
    return data["claims"]


def validate_claims(root: Path, *, verify_main_history: bool = True) -> tuple[int, int]:
    indexed = load_index(root)
    claims = load_claims(root)
    if claims and not indexed:
        raise ClaimsError("claims exist but evidence/index.jsonl has no indexed manifests")
    seen: set[str] = set()
    for index, claim in enumerate(claims):
        prefix = f"claims[{index}]"
        if not isinstance(claim, dict):
            raise ClaimsError(f"{prefix} must be an object")
        required = {"id", "statement", "manifest_sha256", "code_sha", "label", "evidence_level"}
        optional = {"human_approval_id", "ethics_approval_id", "reference_instrument"}
        if not required.issubset(claim) or set(claim) - required - optional:
            raise ClaimsError(f"{prefix} has an invalid schema")
        claim_id = claim["id"]
        if not isinstance(claim_id, str) or not claim_id.strip() or claim_id in seen:
            raise ClaimsError(f"{prefix}.id must be unique and non-empty")
        seen.add(claim_id)
        if not isinstance(claim["statement"], str) or not claim["statement"].strip():
            raise ClaimsError(f"{prefix}.statement must be non-empty")
        manifest_hash = claim["manifest_sha256"]
        if not isinstance(manifest_hash, str) or not SHA256.fullmatch(manifest_hash) or manifest_hash not in indexed:
            raise ClaimsError(f"{prefix} references a manifest hash absent from the index")
        record = indexed[manifest_hash]
        if record["status"] != "success":
            raise ClaimsError(f"{prefix} cannot claim from a non-successful run")
        if claim["code_sha"] != record["code_sha"]:
            raise ClaimsError(f"{prefix}.code_sha does not match the indexed manifest")
        manifest_path = _safe_repo_file(root, record["manifest_path"], prefix="evidence/runs/")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("schema_version") != 2:
            raise ClaimsError(f"{prefix} requires a schema_version 2 experiment manifest")
        experiment = manifest["experiment"]
        if claim["evidence_level"] != experiment["validation_level"]:
            raise ClaimsError(f"{prefix}.evidence_level does not match the manifest")
        if not isinstance(claim["label"], str) or claim["label"] not in CLAIM_LABELS:
            raise ClaimsError(f"{prefix}.label is not an approved result label")
        if not isinstance(claim["evidence_level"], str) or claim["evidence_level"] not in {"simulation", "implementation", "physiological"}:
            raise ClaimsError(f"{prefix}.evidence_level is not recognized")
        if claim["evidence_level"] == "simulation" and claim["label"] != "implementation-verification":
            raise ClaimsError("simulation evidence cannot be labelled physiological-validation")
        if claim["evidence_level"] == "physiological" and claim["label"] != "physiological-validation":
            raise ClaimsError("physiological evidence must use the physiological-validation label")
        if claim["label"] == "physiological-validation" and claim["evidence_level"] != "physiological":
            raise ClaimsError("physiological-validation requires physiological evidence")
        if claim["label"] == "physiological-validation":
            for field in ("human_approval_id", "ethics_approval_id", "reference_instrument"):
                if not isinstance(claim.get(field), str) or not claim[field].strip():
                    raise ClaimsError(f"{prefix}.{field} is required for physiological-validation")
                if claim[field] != experiment[field]:
                    raise ClaimsError(f"{prefix}.{field} does not match the approved manifest metadata")
        if verify_main_history and not commit_is_in_main(claim["code_sha"], root):
            raise ClaimsError(f"{prefix}.code_sha is not in main history")
    return len(indexed), len(claims)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--skip-main-history", action="store_true")
    args = parser.parse_args()
    try:
        indexed, claims = validate_claims(args.root, verify_main_history=not args.skip_main_history)
    except (OSError, UnicodeError, ClaimsError) as exc:
        print(f"evidence-claims: {exc}", file=sys.stderr)
        return 1
    print(f"evidence-claims: valid ({indexed} indexed manifests, {claims} claims)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
