#!/usr/bin/env python3
"""Validate a sanitized, content-addressed CI/evaluation evidence manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath

SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
FORBIDDEN_SUFFIXES = {".csv", ".tsv", ".parquet", ".npz", ".npy", ".log", ".pcap", ".pcapng", ".wav", ".mp3", ".flac"}
ALLOWED_ARTIFACT_PREFIXES = ("evidence/runs/", "docs/results/")
FORBIDDEN_WORDS = {"health-data", "human-data", "raw-recording", "raw-dataset", "patient", "subject-id"}
CONCLUSIONS = {"success", "failure", "cancelled", "skipped", "incomplete"}


class ManifestError(ValueError):
    """Raised when evidence metadata is incomplete or unsafe."""


def validate_manifest(data: object, root: Path | None = None) -> None:
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data.get("schema_version") != 1:
        raise ManifestError("schema_version must be 1")
    if set(data) != {"schema_version", "run", "artifacts"}:
        raise ManifestError("manifest contains unknown or missing top-level fields")
    run = data.get("run")
    if not isinstance(run, dict):
        raise ManifestError("run must be an object")
    allowed_run_fields = {"repository", "workflow", "run_id", "commit_sha", "started_at", "completed_at", "conclusion"}
    if set(run) - allowed_run_fields:
        raise ManifestError("run contains unknown fields")
    for key in ("repository", "workflow", "started_at", "conclusion"):
        if not isinstance(run.get(key), str) or not run[key].strip():
            raise ManifestError(f"run.{key} must be a non-empty string")
    if type(run["run_id"]) is not int or run["run_id"] < 1:
        raise ManifestError("run.run_id must be a positive integer")
    if not isinstance(run.get("commit_sha"), str) or not COMMIT.fullmatch(run["commit_sha"]):
        raise ManifestError("run.commit_sha must be a full 40-character SHA")
    if not isinstance(run["conclusion"], str) or run["conclusion"] not in CONCLUSIONS:
        raise ManifestError("run.conclusion is not recognized")
    artifacts = data.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise ManifestError("artifacts must contain at least one hashed output")
    seen: set[str] = set()
    for index, artifact in enumerate(artifacts):
        prefix = f"artifacts[{index}]"
        if not isinstance(artifact, dict):
            raise ManifestError(f"{prefix} must be an object")
        if set(artifact) != {"path", "classification", "sha256", "bytes"}:
            raise ManifestError(f"{prefix} contains unknown or missing fields")
        path = artifact.get("path")
        if not isinstance(path, str) or not path:
            raise ManifestError(f"{prefix}.path is required")
        candidate = PurePosixPath(path)
        lowered = path.lower()
        if ("\\" in path or candidate.is_absolute() or candidate.as_posix() != path
                or any(part in {"", ".", ".."} for part in candidate.parts)):
            raise ManifestError(f"{prefix}.path must be canonical and repository-relative")
        if not any(path.startswith(allowed) for allowed in ALLOWED_ARTIFACT_PREFIXES):
            raise ManifestError(f"{prefix}.path is outside the allowed evidence output paths")
        if any(suffix.lower() in FORBIDDEN_SUFFIXES for suffix in candidate.suffixes) or any(word in lowered for word in FORBIDDEN_WORDS):
            raise ManifestError(f"{prefix}.path appears to contain prohibited raw or human data")
        if path in seen:
            raise ManifestError(f"duplicate artifact path: {path}")
        seen.add(path)
        if not isinstance(artifact.get("classification"), str) or artifact["classification"] not in {"sanitized-metadata", "derived-summary", "test-report"}:
            raise ManifestError(f"{prefix}.classification must be an approved sanitized class")
        if not isinstance(artifact.get("sha256"), str) or not SHA256.fullmatch(artifact["sha256"]):
            raise ManifestError(f"{prefix}.sha256 must be a lowercase SHA-256")
        if type(artifact.get("bytes")) is not int or artifact["bytes"] < 0:
            raise ManifestError(f"{prefix}.bytes must be a non-negative integer")
        if root is not None:
            root_path = root.resolve()
            output_path = (root_path / Path(*candidate.parts)).resolve()
            if root_path not in output_path.parents or not output_path.is_file():
                raise ManifestError(f"{prefix}.path does not resolve to an allowed repository file")
            payload = output_path.read_bytes()
            if len(payload) != artifact["bytes"]:
                raise ManifestError(f"{prefix}.bytes does not match the output file")
            if hashlib.sha256(payload).hexdigest() != artifact["sha256"]:
                raise ManifestError(f"{prefix}.sha256 does not match the output file")
    # A failed run is valid evidence. Never filter it out or rewrite it as success.


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="UTF-8 JSON manifest")
    args = parser.parse_args()
    try:
        data = json.loads(args.manifest.read_text(encoding="utf-8"))
        validate_manifest(data, root=Path.cwd())
    except (OSError, UnicodeError, json.JSONDecodeError, ManifestError) as exc:
        print(f"evidence-manifest: {exc}", file=sys.stderr)
        return 1
    print(f"evidence-manifest: valid (run {data['run']['run_id']}, {len(data['artifacts'])} artifacts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
