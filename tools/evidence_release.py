#!/usr/bin/env python3
"""Fail-closed preflight and asset preparation for sanitized GitHub evidence Releases."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any

from tools.evidence_manifest import ManifestError, validate_manifest

ROOT = Path(__file__).resolve().parents[1]
COMMIT_SHA = re.compile(r"^[0-9a-f]{40}$")
RELEASE_TAG = re.compile(r"^evidence-[a-z0-9][a-z0-9.-]{0,62}$")
REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
SAFE_SUFFIXES = {".json", ".md", ".txt"}
SAFE_CLASSES = {"sanitized-metadata", "derived-summary", "test-report"}
MAX_ASSET_BYTES = 200 * 1024
FORBIDDEN_PATH_WORDS = (
    "human-data", "raw-recording", "raw-dataset", "participant", "subject-id",
    "patient", "worker-id", "employee-id", "device-serial", "restricted",
    "confidential", "private-data",
)
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\b(?:authorization\s*:\s*bearer|api[_-]?key|access[_-]?token|client[_-]?secret|password)\b\s*[:=]\s*['\"]?[A-Za-z0-9/+=._-]{12,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
)
IDENTIFIER_PATTERNS = (
    re.compile(r"(?i)[\"']?(?:participant|subject|patient|worker|employee|user|device)[_-](?:id|identifier|serial|name|email|phone|address)[\"']?\s*[:=]"),
    re.compile(r"(?i)[\"']?(?:national_id|passport_number|date_of_birth|dob|email|phone_number|home_address|gps_coordinates|latitude|longitude)[\"']?\s*[:=]"),
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
)


class ReleaseError(ValueError):
    """Evidence is not eligible for public Release distribution."""


def _relative_path(value: object, field: str, *, prefixes: tuple[str, ...]) -> PurePosixPath:
    if not isinstance(value, str) or not value or any(ord(char) < 32 for char in value):
        raise ReleaseError(f"{field} must be a non-empty path without control characters")
    path = PurePosixPath(value)
    if ("\\" in value or path.is_absolute() or path.as_posix() != value
            or any(part in {"", ".", ".."} for part in path.parts)):
        raise ReleaseError(f"{field} must be canonical and repository-relative")
    if not any(value.startswith(prefix) for prefix in prefixes):
        raise ReleaseError(f"{field} is outside the Release allow-list")
    return path


def _file_bytes(root: Path, relative: PurePosixPath, field: str) -> bytes:
    root_path = root.resolve()
    candidate = (root_path / Path(*relative.parts)).resolve()
    if root_path not in candidate.parents or not candidate.is_file():
        raise ReleaseError(f"{field} does not resolve to a repository file")
    payload = candidate.read_bytes()
    if len(payload) > MAX_ASSET_BYTES:
        raise ReleaseError(f"{field} exceeds the 200 KiB Release asset limit")
    return payload


def _scan_sanitized_text(payload: bytes, field: str) -> str:
    try:
        content = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ReleaseError(f"{field} is not a UTF-8 text asset") from exc
    for pattern in SECRET_PATTERNS:
        if pattern.search(content):
            raise ReleaseError(f"{field} contains a credential, token, or private-key pattern")
    for pattern in IDENTIFIER_PATTERNS:
        if pattern.search(content):
            raise ReleaseError(f"{field} contains a personal identifier or contact field")
    _scan_json_structure(content, field)
    return content


RAW_JSON_KEYS = {
    "raw_data", "raw_samples", "samples", "sample_data", "recording", "recordings",
    "waveform", "waveforms", "signal", "sensor_data", "time_series", "ecg", "ppg",
    "accelerometer_samples", "gyroscope_samples", "heart_rate_samples", "spo2_samples",
}
PERSONAL_JSON_KEYS = {
    "participant_id", "subject_id", "patient_id", "worker_id", "employee_id", "user_id",
    "device_serial", "national_id", "passport_number", "date_of_birth", "dob",
    "email", "phone", "phone_number", "home_address", "gps_coordinates", "latitude", "longitude",
}


def _scan_json_structure(content: str, field: str) -> None:
    if not field.lower().endswith(".json"):
        return
    try:
        document = json.loads(content)
    except json.JSONDecodeError as exc:
        raise ReleaseError(f"{field} is not valid JSON") from exc

    def visit(value: object) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = str(key).lower().replace("-", "_")
                if normalized in RAW_JSON_KEYS or normalized in PERSONAL_JSON_KEYS:
                    raise ReleaseError(f"{field} contains a raw-data or personal-identifier field: {normalized}")
                if normalized.endswith(("_samples", "_recording", "_waveform")):
                    raise ReleaseError(f"{field} contains a raw-data field: {normalized}")
                visit(child)
        elif isinstance(value, list):
            if len(value) > 128 and all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in value):
                raise ReleaseError(f"{field} contains a large raw numeric array")
            for child in value:
                visit(child)

    visit(document)

def _verify_source_on_main(root: Path, source_sha: str) -> None:
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", source_sha, "refs/remotes/origin/main"],
        cwd=root, capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise ReleaseError("source SHA is not verified as an ancestor of origin/main")


def _verify_index(root: Path, manifest_path: str, manifest_sha: str, manifest: dict[str, Any]) -> None:
    index_path = root / "evidence" / "index.jsonl"
    if not index_path.is_file():
        raise ReleaseError("evidence/index.jsonl is missing")
    matches: list[dict[str, Any]] = []
    try:
        lines = index_path.read_text(encoding="utf-8").splitlines()
        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ReleaseError(f"evidence index line {line_number} is not an object")
            if record.get("manifest_path") == manifest_path:
                matches.append(record)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ReleaseError("evidence index is unreadable or invalid JSONL") from exc
    if len(matches) != 1:
        raise ReleaseError("manifest must have exactly one evidence index entry")
    record = matches[0]
    run = manifest["run"]
    expected = {
        "manifest_sha256": manifest_sha,
        "code_sha": run["commit_sha"],
        "status": "success",
        "run_id": run["run_id"],
    }
    if any(record.get(key) != value for key, value in expected.items()):
        raise ReleaseError("evidence index entry does not match the successful manifest and source SHA")


def _validate_report(payload: bytes, field: str) -> None:
    try:
        report = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReleaseError(f"{field} is not valid UTF-8 JSON") from exc
    if not isinstance(report, dict):
        raise ReleaseError(f"{field} must be a JSON object")
    if report.get("inventory_complete") is not True:
        raise ReleaseError(f"{field} reports an incomplete or unverified test inventory")
    if report.get("outcome") != "success":
        raise ReleaseError(f"{field} does not report a successful outcome")
    if report.get("status") in {"failure", "failed", "cancelled", "skipped", "incomplete", "pending", "blocked"}:
        raise ReleaseError(f"{field} reports a failed or incomplete status")
    claims_gate = report.get("claims_gate")
    if not isinstance(claims_gate, dict):
        raise ReleaseError(f"{field} is missing a verifiable claims gate")
    if claims_gate.get("status") not in {"passed", "success", "pre-index-manifest-validation-passed"}:
        raise ReleaseError(f"{field} reports an unsuccessful or unverified claims gate")


def validate_release(
    *, root: Path, manifest_path: str, source_sha: str, release_tag: str, repository: str,
    m5_entry_state: str, m5_ethics_state: str = "open", m5_prereg_state: str = "open",
) -> dict[str, Any]:
    if not COMMIT_SHA.fullmatch(source_sha):
        raise ReleaseError("source SHA must be a full lowercase 40-character commit SHA")
    if not RELEASE_TAG.fullmatch(release_tag):
        raise ReleaseError("release tag must match evidence-<lowercase-run-id>")
    if not REPOSITORY.fullmatch(repository):
        raise ReleaseError("repository must be owner/name")
    if m5_entry_state != "closed":
        raise ReleaseError("M5-ENTRY (#82) is not accepted; publication remains blocked")
    manifest_rel = _relative_path(manifest_path, "manifest_path", prefixes=("evidence/runs/",))
    if manifest_rel.suffix.lower() != ".json" or manifest_rel.name != "manifest.json":
        raise ReleaseError("manifest_path must reference a canonical manifest.json")
    if any(word in manifest_rel.as_posix().lower() for word in FORBIDDEN_PATH_WORDS):
        raise ReleaseError("manifest path appears to contain raw or identifying data")
    manifest_payload = _file_bytes(root, manifest_rel, "manifest")
    _scan_sanitized_text(manifest_payload, manifest_rel.as_posix())
    try:
        manifest = json.loads(manifest_payload.decode("utf-8"))
        validate_manifest(manifest, root=root)
    except (UnicodeDecodeError, json.JSONDecodeError, ManifestError) as exc:
        raise ReleaseError(f"manifest validation failed: {exc}") from exc
    run = manifest["run"]
    if run["commit_sha"] != source_sha:
        raise ReleaseError("source SHA does not match manifest.run.commit_sha")
    if run["repository"] != repository:
        raise ReleaseError("manifest repository does not match the current repository")
    if run["conclusion"] != "success":
        raise ReleaseError("only successful runs may be released")
    manifest_sha = hashlib.sha256(manifest_payload).hexdigest()
    _verify_index(root, manifest_rel.as_posix(), manifest_sha, manifest)
    _verify_source_on_main(root, source_sha)

    experiment = manifest.get("experiment") or {}
    validation_level = experiment.get("validation_level", "implementation")
    if validation_level not in {"implementation", "simulation", "physiological"}:
        raise ReleaseError("manifest validation level is not eligible for Release")
    if validation_level != "implementation":
        if m5_ethics_state != "closed":
            raise ReleaseError("M5-ETHICS (#83) is not accepted for scientific/confirmatory publication")
        if m5_prereg_state != "closed":
            raise ReleaseError("M5-PREREG (#84) is not accepted for scientific/confirmatory publication")
        for key in ("protocol_tag", "protocol_timestamp_path", "protocol_timestamp_sha256"):
            if not experiment.get(key):
                raise ReleaseError(f"scientific/confirmatory Release requires experiment.{key}")
    dataset = experiment.get("dataset")
    if dataset is not None:
        if dataset.get("redistribution_allowed") is not True:
            raise ReleaseError("dataset redistribution permission is not explicitly true")
        restricted_terms = ("restricted", "proprietary", "non-redistributable", "confidential", "private-data", "human", "patient", "participant", "subject", "employee", "worker")
        descriptor = " ".join(str(dataset.get(key, "")) for key in ("name", "version", "license")).lower()
        if any(term in descriptor for term in restricted_terms):
            raise ReleaseError("restricted or non-redistributable dataset cannot be released")

    artifacts = manifest.get("artifacts", [])
    if not artifacts:
        raise ReleaseError("manifest has no Release-eligible artifacts")
    validated_artifacts: list[dict[str, Any]] = []
    for index, artifact in enumerate(artifacts, start=1):
        if artifact.get("classification") not in SAFE_CLASSES:
            raise ReleaseError(f"artifact {index} has a non-allow-listed classification")
        relative = _relative_path(artifact.get("path"), f"artifact {index}", prefixes=("evidence/runs/", "docs/results/"))
        if relative.suffix.lower() not in SAFE_SUFFIXES:
            raise ReleaseError(f"artifact {relative} has a non-allow-listed file type")
        lowered_path = relative.as_posix().lower()
        if any(word in lowered_path for word in FORBIDDEN_PATH_WORDS):
            raise ReleaseError(f"artifact path appears to contain raw or identifying data: {relative}")
        payload = _file_bytes(root, relative, f"artifact {relative}")
        content = _scan_sanitized_text(payload, relative.as_posix())
        if relative.suffix.lower() == ".json" and artifact.get("classification") == "test-report":
            _validate_report(payload, f"artifact {relative}")
        if len(payload) != artifact.get("bytes") or hashlib.sha256(payload).hexdigest() != artifact.get("sha256"):
            raise ReleaseError(f"artifact {relative} checksum or byte count does not match the manifest")
        basename = relative.name
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", basename):
            raise ReleaseError(f"artifact filename is not a safe Release asset name: {basename}")
        validated_artifacts.append({
            "path": relative.as_posix(),
            "classification": artifact["classification"],
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "basename": basename,
            "content": content,
        })
    return {
        "manifest": manifest,
        "manifest_path": manifest_rel.as_posix(),
        "manifest_sha256": manifest_sha,
        "source_sha": source_sha,
        "release_tag": release_tag,
        "repository": repository,
        "validation_level": validation_level,
        "artifacts": validated_artifacts,
    }


def prepare_release(validated: dict[str, Any], *, root: Path, output_dir: Path) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_copy = output_dir / "evidence-manifest.json"
    shutil.copyfile(root / validated["manifest_path"], manifest_copy)
    asset_records: list[dict[str, Any]] = [{
        "asset": manifest_copy.name, "source_path": validated["manifest_path"],
        "classification": "evidence-manifest", "bytes": manifest_copy.stat().st_size,
        "sha256": hashlib.sha256(manifest_copy.read_bytes()).hexdigest(),
    }]
    artifact_copies: list[Path] = []
    checksums = [f"{asset_records[0]['sha256']}  {manifest_copy.name}"]
    for index, artifact in enumerate(validated["artifacts"], start=1):
        asset_name = f"artifact-{index:02d}-{artifact['basename']}"
        destination = output_dir / asset_name
        shutil.copyfile(root / artifact["path"], destination)
        artifact_copies.append(destination)
        asset_records.append({
            "asset": asset_name, "source_path": artifact["path"],
            "classification": artifact["classification"], "bytes": artifact["bytes"],
            "sha256": artifact["sha256"],
        })
        checksums.append(f"{artifact['sha256']}  {asset_name}")
    experiment = validated["manifest"].get("experiment") or {}
    protocol = None
    if experiment:
        protocol_path = experiment.get("protocol_path")
        protocol_content = (root / protocol_path).read_text(encoding="utf-8") if protocol_path else ""
        version_match = re.search(r"(?im)^\s*(?:-\s*)?Version:\s*([^\s#]+)", protocol_content)
        protocol = {
            "id": experiment.get("protocol_id"),
            "version": version_match.group(1) if version_match else None,
            "tag": experiment.get("protocol_tag"),
            "path": protocol_path,
            "sha256": experiment.get("protocol_sha256"),
            "timestamp_path": experiment.get("protocol_timestamp_path"),
            "timestamp_sha256": experiment.get("protocol_timestamp_sha256"),
        }
    metadata = {
        "schema_version": 1,
        "repository": validated["repository"],
        "release_tag": validated["release_tag"],
        "source_sha": validated["source_sha"],
        "validation_level": validated["validation_level"],
        "run": {
            "run_id": validated["manifest"]["run"]["run_id"],
            "workflow": validated["manifest"]["run"]["workflow"],
            "conclusion": validated["manifest"]["run"]["conclusion"],
        },
        "manifest": {"path": validated["manifest_path"], "sha256": validated["manifest_sha256"]},
        "protocol": protocol,
        "assets": asset_records,
        "notice": "GitHub Release assets are distribution copies, not immutable backups.",
    }
    metadata_path = output_dir / "release-metadata.json"
    metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    checksums_path = output_dir / "SHA256SUMS.txt"
    checksums_path.write_text("\n".join(checksums) + "\n", encoding="utf-8")
    notes_lines = [
        "Sanitized evidence distribution for the exact source revision below.",
        "",
        f"- Source SHA: {validated['source_sha']}",
        f"- Manifest: {validated['manifest_path']}",
        f"- Manifest SHA-256: {validated['manifest_sha256']}",
        f"- Validation level: {validated['validation_level']}",
    ]
    if protocol:
        notes_lines.append(f"- Protocol: {protocol['id']} version {protocol['version'] or 'UNSPECIFIED'} (SHA-256 {protocol['sha256']})")
        if protocol.get("timestamp_path") and protocol.get("timestamp_sha256"):
            notes_lines.append(f"- Protocol timestamp proof: {protocol['timestamp_path']} (SHA-256 {protocol['timestamp_sha256']})")
    notes_lines += [
        "",
        "Artifact classifications and SHA-256 checksums are recorded in release-metadata.json and SHA256SUMS.txt.",
        "GitHub Release assets are distribution copies, not immutable backups. The indexed repository evidence remains canonical.",
    ]
    notes_path = output_dir / "release-notes.md"
    notes_path.write_text("\n".join(notes_lines) + "\n", encoding="utf-8")
    assets_path = output_dir / "assets.txt"
    asset_paths = [manifest_copy, *artifact_copies, metadata_path, checksums_path]
    assets_path.write_text("\n".join(str(path) for path in asset_paths) + "\n", encoding="utf-8")
    return {"assets": assets_path, "notes": notes_path, "metadata": metadata_path, "checksums": checksums_path}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--release-tag", required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--m5-entry-state", required=True, choices=("open", "closed"))
    parser.add_argument("--m5-ethics-state", default="open", choices=("open", "closed"))
    parser.add_argument("--m5-prereg-state", default="open", choices=("open", "closed"))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        validated = validate_release(
            root=ROOT, manifest_path=args.manifest, source_sha=args.source_sha,
            release_tag=args.release_tag, repository=args.repository,
            m5_entry_state=args.m5_entry_state, m5_ethics_state=args.m5_ethics_state,
            m5_prereg_state=args.m5_prereg_state,
        )
        outputs = prepare_release(validated, root=ROOT, output_dir=args.output_dir)
    except (OSError, UnicodeError, json.JSONDecodeError, ManifestError, ReleaseError) as exc:
        print(f"evidence-release: BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(
        f"evidence-release: preflight passed; tag={args.release_tag}; "
        f"source_sha={args.source_sha}; assets prepared; no Release was published"
    )
    print(f"assets_list={outputs['assets']}")
    print(f"release_notes={outputs['notes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
