#!/usr/bin/env python3
"""Validate a sanitized, content-addressed CI/evaluation evidence manifest."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path, PurePosixPath

SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
FORBIDDEN_SUFFIXES = {".csv", ".parquet", ".pcap", ".pcapng", ".wav", ".mp3", ".flac"}
FORBIDDEN_WORDS = {"health-data", "human-data", "raw-recording", "raw-dataset", "patient", "subject-id"}
CONCLUSIONS = {"success", "failure", "cancelled", "skipped", "incomplete"}


class ManifestError(ValueError):
    """Raised when evidence metadata is incomplete or unsafe."""


def validate_manifest(data: object) -> None:
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ManifestError("schema_version must be 1")
    run = data.get("run")
    if not isinstance(run, dict):
        raise ManifestError("run must be an object")
    for key in ("repository", "workflow", "run_id", "started_at", "conclusion"):
        if key not in run or run[key] in ("", None):
            raise ManifestError(f"run.{key} is required")
    for key in ("repository", "workflow", "started_at"):
        if not isinstance(run[key], str) or not run[key].strip():
            raise ManifestError(f"run.{key} must be a non-empty string")
    if "completed_at" in run and not isinstance(run["completed_at"], str):
        raise ManifestError("run.completed_at must be a string")
    if isinstance(run["run_id"], bool) or not isinstance(run["run_id"], int) or run["run_id"] < 1:
        raise ManifestError("run.run_id must be a positive integer")
    if not isinstance(run.get("commit_sha"), str) or not COMMIT.fullmatch(run["commit_sha"]):
        raise ManifestError("run.commit_sha must be a full 40-character SHA")
    if not isinstance(run["conclusion"], str) or run["conclusion"] not in CONCLUSIONS:
        raise ManifestError("run.conclusion is not recognized")
    artifacts = data.get("artifacts")
    if not isinstance(artifacts, list):
        raise ManifestError("artifacts must be a list (empty is allowed)")
    seen: set[str] = set()
    for index, artifact in enumerate(artifacts):
        prefix = f"artifacts[{index}]"
        if not isinstance(artifact, dict):
            raise ManifestError(f"{prefix} must be an object")
        path = artifact.get("path")
        if not isinstance(path, str) or not path:
            raise ManifestError(f"{prefix}.path is required")
        candidate = PurePosixPath(path)
        lowered = path.lower()
        if ("\\" in path or candidate.is_absolute() or not candidate.parts
                or any(part in {".", ".."} for part in candidate.parts)
                or candidate.as_posix() != path):
            raise ManifestError(f"{prefix}.path must be canonical and repository-relative")
        if any(suffix.lower() in FORBIDDEN_SUFFIXES for suffix in candidate.suffixes) or any(word in lowered for word in FORBIDDEN_WORDS):
            raise ManifestError(f"{prefix}.path appears to contain prohibited raw or human data")
        if path in seen:
            raise ManifestError(f"duplicate artifact path: {path}")
        seen.add(path)
        classification = artifact.get("classification")\n        if not isinstance(classification, str) or classification not in {"sanitized-metadata", "derived-summary", "test-report"}:
            raise ManifestError(f"{prefix}.classification must be an approved sanitized class")
        if not isinstance(artifact.get("sha256"), str) or not SHA256.fullmatch(artifact["sha256"]):
            raise ManifestError(f"{prefix}.sha256 must be a lowercase SHA-256")
        if isinstance(artifact.get("bytes"), bool) or not isinstance(artifact.get("bytes"), int) or artifact["bytes"] < 0:
            raise ManifestError(f"{prefix}.bytes must be a non-negative integer")
    # A failed run is valid evidence. Never filter it out or rewrite it as success.


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="UTF-8 JSON manifest")
    args = parser.parse_args()
    try:
        data = json.loads(args.manifest.read_text(encoding="utf-8"))
        validate_manifest(data)
    except (OSError, UnicodeError, json.JSONDecodeError, ManifestError) as exc:
        print(f"evidence-manifest: {exc}", file=sys.stderr)
        return 1
    print(f"evidence-manifest: valid (run {data['run']['run_id']}, {len(data['artifacts'])} artifacts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
