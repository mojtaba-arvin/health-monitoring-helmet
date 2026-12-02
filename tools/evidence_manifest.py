#!/usr/bin/env python3
"""Validate sanitized CI and scientific experiment evidence manifests."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import subprocess
from pathlib import Path, PurePosixPath
from typing import Any

SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
EXPERIMENT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
FORBIDDEN_SUFFIXES = {
    ".csv", ".tsv", ".parquet", ".npz", ".npy", ".log", ".pcap", ".pcapng",
    ".wav", ".mp3", ".flac",
}
ALLOWED_ARTIFACT_PREFIXES = ("evidence/runs/", "docs/results/")
FORBIDDEN_WORDS = {"health-data", "human-data", "raw-recording", "raw-dataset", "patient", "subject-id"}
CONCLUSIONS = {"success", "failure", "cancelled", "skipped", "incomplete"}
ARTIFACT_CLASSES = {"sanitized-metadata", "derived-summary", "test-report"}
VALIDATION_LEVELS = {"simulation", "implementation", "physiological"}


class ManifestError(ValueError):
    """Raised when evidence metadata is incomplete or unsafe."""


def _nonempty(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ManifestError(f"{field} must be a non-empty string")
    return value


def _sha(value: object, field: str) -> str:
    if not isinstance(value, str) or not SHA256.fullmatch(value):
        raise ManifestError(f"{field} must be a lowercase SHA-256")
    return value


def _finite_number(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ManifestError(f"{field} must be a finite number")
    return float(value)


def _canonical_relative_path(value: object, field: str) -> PurePosixPath:
    if not isinstance(value, str) or not value:
        raise ManifestError(f"{field} is required")
    candidate = PurePosixPath(value)
    if ("\\" in value or candidate.is_absolute() or candidate.as_posix() != value
            or any(part in {"", ".", ".."} for part in candidate.parts)):
        raise ManifestError(f"{field} must be canonical and repository-relative")
    return candidate


def _validate_run(run: object) -> dict[str, Any]:
    if not isinstance(run, dict):
        raise ManifestError("run must be an object")
    allowed = {"repository", "workflow", "run_id", "commit_sha", "started_at", "completed_at", "conclusion"}
    required = {"repository", "workflow", "run_id", "commit_sha", "started_at", "conclusion"}
    if not required.issubset(run) or set(run) - allowed:
        raise ManifestError("run has unknown or missing fields")
    for key in ("repository", "workflow", "started_at", "conclusion"):
        _nonempty(run.get(key), f"run.{key}")
    if type(run["run_id"]) is not int or run["run_id"] < 1:
        raise ManifestError("run.run_id must be a positive integer")
    if not isinstance(run["commit_sha"], str) or not COMMIT.fullmatch(run["commit_sha"]):
        raise ManifestError("run.commit_sha must be a full 40-character SHA")
    if run["conclusion"] not in CONCLUSIONS:
        raise ManifestError("run.conclusion is not recognized")
    if "completed_at" in run:
        _nonempty(run["completed_at"], "run.completed_at")
    return run


def _verified_file(
    root: Path | None,
    value: object,
    digest: object,
    field: str,
    *,
    prefix: str | None = None,
    source_commit_sha: str | None = None,
) -> None:
    candidate = _canonical_relative_path(value, f"{field}.path")
    relative = candidate.as_posix()
    if prefix and not relative.startswith(prefix):
        raise ManifestError(f"{field}.path must be under {prefix}")
    _sha(digest, f"{field}.sha256")
    if root is None:
        return

    root_path = root.resolve()
    if source_commit_sha is not None and (root_path / ".git").exists():
        result = subprocess.run(
            ["git", "show", f"{source_commit_sha}:{relative}"],
            cwd=root_path,
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            subprocess.run(
                ["git", "fetch", "--no-tags", "--depth=1", "origin", source_commit_sha],
                cwd=root_path,
                capture_output=True,
                check=False,
            )
            result = subprocess.run(
                ["git", "show", f"{source_commit_sha}:{relative}"],
                cwd=root_path,
                capture_output=True,
                check=False,
            )
        if result.returncode != 0:
            raise ManifestError(f"{field}.path is unavailable at run.commit_sha")
        payload = result.stdout
    else:
        file_path = (root_path / Path(*candidate.parts)).resolve()
        if root_path not in file_path.parents or not file_path.is_file():
            raise ManifestError(f"{field}.path does not resolve to a repository file")
        payload = file_path.read_bytes()

    if hashlib.sha256(payload).hexdigest() != digest:
        raise ManifestError(f"{field}.sha256 does not match the source file")


def _validate_experiment(
    experiment: object,
    root: Path | None = None,
    source_commit_sha: str | None = None,
) -> dict[str, Any]:
    if not isinstance(experiment, dict):
        raise ManifestError("experiment must be an object")
    required = {
        "id", "protocol_id", "protocol_path", "protocol_sha256", "config_path", "config_sha256",
        "lockfiles", "tools", "runner", "duration_seconds", "validation_level",
    }
    optional = {"seeds", "dataset", "metrics", "protocol_tag", "protocol_timestamp_path", "protocol_timestamp_sha256", "decision_adr", "ethics_approval_id", "reference_instrument"}
    if not required.issubset(experiment) or set(experiment) - required - optional:
        raise ManifestError("experiment has unknown or missing fields")
    for key in ("id", "protocol_id"):
        value = _nonempty(experiment.get(key), f"experiment.{key}")
        if not EXPERIMENT_ID.fullmatch(value):
            raise ManifestError(f"experiment.{key} is not a valid stable identifier")
    tag = experiment.get("protocol_tag")
    if tag is not None:
        tag = _nonempty(tag, "experiment.protocol_tag")
        if tag != f"protocol/{experiment['protocol_id']}-v1":
            raise ManifestError("experiment.protocol_tag does not match protocol_id")
    _verified_file(root, experiment.get("protocol_path"), experiment.get("protocol_sha256"),
                   "experiment.protocol", prefix="evidence/protocols/", source_commit_sha=source_commit_sha)
    timestamp_path = experiment.get("protocol_timestamp_path")
    timestamp_sha = experiment.get("protocol_timestamp_sha256")
    if (timestamp_path is None) != (timestamp_sha is None):
        raise ManifestError("protocol timestamp path and digest must be supplied together")
    if timestamp_path is not None:
        _verified_file(root, timestamp_path, timestamp_sha,
                       "experiment.protocol_timestamp", prefix="evidence/protocols/", source_commit_sha=source_commit_sha)
    _verified_file(root, experiment.get("config_path"), experiment.get("config_sha256"),
                   "experiment.config", source_commit_sha=source_commit_sha)

    level = experiment.get("validation_level")
    if not isinstance(level, str) or level not in VALIDATION_LEVELS:
        raise ManifestError("experiment.validation_level is not recognized")
    implementation_only = level == "implementation"

    seeds = experiment.get("seeds")
    if seeds is None and not implementation_only:
        raise ManifestError("experiment.seeds must be a non-empty list")
    if seeds is not None:
        if not isinstance(seeds, list) or (not seeds and not implementation_only):
            raise ManifestError("experiment.seeds must be a non-empty list")
        for seed in seeds:
            if isinstance(seed, bool) or not isinstance(seed, (int, str)) or (isinstance(seed, str) and not seed.strip()):
                raise ManifestError("experiment.seeds contains an invalid seed")

    lockfiles = experiment.get("lockfiles")
    if not isinstance(lockfiles, list) or not lockfiles:
        raise ManifestError("experiment.lockfiles must be a non-empty list")
    for index, item in enumerate(lockfiles):
        if not isinstance(item, dict) or set(item) != {"path", "sha256"}:
            raise ManifestError(f"experiment.lockfiles[{index}] has an invalid schema")
        path = _canonical_relative_path(item["path"], f"experiment.lockfiles[{index}].path")
        if any(part in {"evidence", "docs"} for part in path.parts[:1]):
            raise ManifestError("lockfile path must identify a source dependency lockfile")
        _verified_file(root, item["path"], item["sha256"], f"experiment.lockfiles[{index}]", source_commit_sha=source_commit_sha)

    tools = experiment.get("tools")
    if not isinstance(tools, list) or not tools:
        raise ManifestError("experiment.tools must be a non-empty list")
    for index, item in enumerate(tools):
        if not isinstance(item, dict) or set(item) != {"name", "version"}:
            raise ManifestError(f"experiment.tools[{index}] has an invalid schema")
        _nonempty(item["name"], f"experiment.tools[{index}].name")
        _nonempty(item["version"], f"experiment.tools[{index}].version")

    dataset = experiment.get("dataset")
    if dataset is None and not implementation_only:
        raise ManifestError("experiment.dataset is required for scientific/simulation evidence")
    if dataset is not None:
        dataset_fields = {"name", "version", "sha256", "license", "redistribution_allowed"}
        if not isinstance(dataset, dict) or set(dataset) != dataset_fields:
            raise ManifestError("experiment.dataset has an invalid schema")
        for key in ("name", "version", "license"):
            _nonempty(dataset[key], f"experiment.dataset.{key}")
        _sha(dataset["sha256"], "experiment.dataset.sha256")
        if dataset["redistribution_allowed"] is not None and type(dataset["redistribution_allowed"]) is not bool:
            raise ManifestError("experiment.dataset.redistribution_allowed must be boolean or null")

    runner = experiment.get("runner")
    runner_fields = {"image", "os", "architecture", "cpu", "memory_mb"}
    if not isinstance(runner, dict) or set(runner) != runner_fields:
        raise ManifestError("experiment.runner has an invalid schema")
    for key in ("image", "os", "architecture", "cpu"):
        _nonempty(runner[key], f"experiment.runner.{key}")
    if not implementation_only and not re.search(r"@sha256:[0-9a-f]{64}$", runner["image"]):
        raise ManifestError("scientific/simulation runner.image must be pinned by SHA-256 digest")
    memory_mb = runner["memory_mb"]
    if memory_mb is None and not implementation_only:
        raise ManifestError("scientific/simulation runner.memory_mb must be measured")
    if memory_mb is not None and (type(memory_mb) is not int or memory_mb < 1):
        raise ManifestError("experiment.runner.memory_mb must be a positive integer or null for implementation evidence")

    duration = _finite_number(experiment["duration_seconds"], "experiment.duration_seconds")
    if duration < 0:
        raise ManifestError("experiment.duration_seconds cannot be negative")

    metrics = experiment.get("metrics")
    if metrics is None and not implementation_only:
        raise ManifestError("experiment.metrics must be a non-empty list")
    if metrics is not None and (not isinstance(metrics, list) or (not metrics and not implementation_only)):
        raise ManifestError("experiment.metrics must be a non-empty list")
    for index, metric in enumerate(metrics or []):
        prefix = f"experiment.metrics[{index}]"
        if not isinstance(metric, dict) or set(metric) - {"name", "value", "unit", "confidence_interval"}:
            raise ManifestError(f"{prefix} has an invalid schema")
        for key in ("name", "unit"):
            _nonempty(metric.get(key), f"{prefix}.{key}")
        _finite_number(metric.get("value"), f"{prefix}.value")
        if "confidence_interval" in metric:
            interval = metric["confidence_interval"]
            if not isinstance(interval, dict) or set(interval) != {"lower", "upper"}:
                raise ManifestError(f"{prefix}.confidence_interval must contain lower and upper")
            lower = _finite_number(interval["lower"], f"{prefix}.confidence_interval.lower")
            upper = _finite_number(interval["upper"], f"{prefix}.confidence_interval.upper")
            if lower > upper:
                raise ManifestError(f"{prefix}.confidence_interval lower exceeds upper")

    if level == "physiological":
        for key in ("protocol_tag", "protocol_timestamp_path", "protocol_timestamp_sha256", "decision_adr", "ethics_approval_id", "reference_instrument"):
            _nonempty(experiment.get(key), f"experiment.{key}")
        decision_adr = _nonempty(experiment["decision_adr"], "experiment.decision_adr")
        if not decision_adr.startswith("docs/adr/") or not decision_adr.endswith(".md"):
            raise ManifestError("experiment.decision_adr must reference a docs/adr Markdown file")
    elif any(key in experiment for key in ("decision_adr", "ethics_approval_id", "reference_instrument")):
        raise ManifestError("decision/ethics provenance metadata is only valid for physiological evidence")
    return experiment


def validate_manifest(data: object, root: Path | None = None) -> None:
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data.get("schema_version") not in {1, 2}:
        raise ManifestError("schema_version must be 1 or 2")
    version = data["schema_version"]
    required = {"schema_version", "run", "artifacts"}
    allowed = required | ({"experiment"} if version == 2 else set())
    if not required.issubset(data) or set(data) != allowed:
        raise ManifestError("manifest contains unknown or missing top-level fields")
    run = _validate_run(data["run"])
    if version == 2:
        _validate_experiment(data["experiment"], root=root, source_commit_sha=run["commit_sha"])

    artifacts = data.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise ManifestError("artifacts must contain at least one hashed output")
    seen: set[str] = set()
    for index, artifact in enumerate(artifacts):
        prefix = f"artifacts[{index}]"
        if not isinstance(artifact, dict) or set(artifact) != {"path", "classification", "sha256", "bytes"}:
            raise ManifestError(f"{prefix} has an invalid schema")
        path = artifact.get("path")
        candidate = _canonical_relative_path(path, f"{prefix}.path")
        lowered = path.lower()
        if not any(path.startswith(allowed_prefix) for allowed_prefix in ALLOWED_ARTIFACT_PREFIXES):
            raise ManifestError(f"{prefix}.path is outside the allowed evidence output paths")
        if any(suffix.lower() in FORBIDDEN_SUFFIXES for suffix in candidate.suffixes) or any(word in lowered for word in FORBIDDEN_WORDS):
            raise ManifestError(f"{prefix}.path appears to contain prohibited raw or human data")
        if path in seen:
            raise ManifestError(f"duplicate artifact path: {path}")
        seen.add(path)
        if not isinstance(artifact["classification"], str) or artifact["classification"] not in ARTIFACT_CLASSES:
            raise ManifestError(f"{prefix}.classification must be an approved sanitized class")
        _sha(artifact["sha256"], f"{prefix}.sha256")
        if type(artifact["bytes"]) is not int or artifact["bytes"] < 0:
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
    # Failed runs are valid evidence and must remain indexed.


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
    print(f"evidence-manifest: valid (run {data['run']['run_id']}, schema v{data['schema_version']}, {len(data['artifacts'])} artifacts)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
