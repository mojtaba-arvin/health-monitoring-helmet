"""SLSA v1 provenance generation and fail-closed binding checks."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Iterable, Mapping


SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
SLSA_PREDICATE = "https://slsa.dev/provenance/v1"
STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
SECRET_KEY_FRAGMENTS = ("token", "password", "secret", "private_key", "private-key")


class ProvenanceError(ValueError):
    """Build provenance is incomplete or does not bind its declared subjects."""


def _digest(value: str, description: str) -> str:
    valid = isinstance(value, str) and value.startswith("sha256:")
    if not valid or not SHA256.fullmatch(value.removeprefix("sha256:")):
        raise ProvenanceError(f"{description} must be sha256:<64 lowercase hex>")
    return value.removeprefix("sha256:")


def _timestamp(value: str, description: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ProvenanceError(f"{description} timestamp is required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ProvenanceError(f"{description} timestamp must be ISO-8601") from exc
    if parsed.tzinfo is None:
        raise ProvenanceError(f"{description} timestamp must include a timezone")
    return parsed.isoformat().replace("+00:00", "Z")


def _validate_source_identity(
    repository: str,
    source_sha: str,
    workflow: str,
    ref: str,
    invocation_id: str,
    builder_id: str,
) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ProvenanceError("repository must be owner/name")
    if not SHA40.fullmatch(source_sha):
        raise ProvenanceError("source_sha must be a full lowercase Git commit SHA")
    if not workflow.startswith(".github/workflows/") or ".." in workflow.split("/"):
        raise ProvenanceError("workflow must be a repository workflow path")
    if not ref.startswith("refs/") or not invocation_id.strip() or not builder_id.strip():
        raise ProvenanceError("ref, invocation_id, and builder_id are required")


def _normalize_toolchain(toolchain: Mapping[str, str]) -> dict[str, str]:
    if not isinstance(toolchain, Mapping) or not toolchain:
        raise ProvenanceError("toolchain must contain pinned tool names and versions")
    normalized = {}
    for name, version in toolchain.items():
        valid = isinstance(name, str) and name.strip() and isinstance(version, str) and version.strip()
        if not valid:
            raise ProvenanceError("toolchain entries require non-empty names and versions")
        sensitive = any(part in name.lower() or part in version.lower() for part in SECRET_KEY_FRAGMENTS)
        if sensitive:
            raise ProvenanceError("toolchain metadata cannot contain secret-like field names or values")
        normalized[name] = version
    return dict(sorted(normalized.items()))


def _normalize_subjects(artifacts: Iterable[Mapping[str, str]]) -> list[dict[str, Any]]:
    subjects = []
    names = set()
    for artifact in artifacts:
        if not isinstance(artifact, Mapping):
            raise ProvenanceError("artifact subjects must be objects")
        name = str(artifact.get("name", ""))
        digest = _digest(str(artifact.get("digest", "")), f"{name or 'artifact'} digest")
        if not name or name in names:
            raise ProvenanceError("artifact subjects require unique non-empty names")
        names.add(name)
        subjects.append({"name": name, "digest": {"sha256": digest}})
    if not subjects:
        raise ProvenanceError("at least one artifact subject is required")
    return subjects


def _time_window(started_on: str, finished_on: str) -> tuple[str, str]:
    started = _timestamp(started_on, "started_on")
    finished = _timestamp(finished_on, "finished_on")
    start_value = datetime.fromisoformat(started.replace("Z", "+00:00"))
    finish_value = datetime.fromisoformat(finished.replace("Z", "+00:00"))
    if finish_value < start_value:
        raise ProvenanceError("finished_on cannot precede started_on")
    return started, finished


def _build_statement(
    repository: str,
    source_sha: str,
    workflow: str,
    ref: str,
    invocation_id: str,
    builder_id: str,
    toolchain: dict[str, str],
    sbom_hex: str,
    subjects: list[dict[str, Any]],
    started: str,
    finished: str,
) -> dict[str, Any]:
    source_uri = f"git+https://github.com/{repository}@{source_sha}"
    return {
        "_type": STATEMENT_TYPE,
        "subject": subjects,
        "predicateType": SLSA_PREDICATE,
        "predicate": {
            "buildDefinition": {
                "buildType": f"https://github.com/{repository}/release-signing/build-type/v1",
                "externalParameters": {
                    "repository": repository,
                    "sourceSha": source_sha,
                    "workflow": workflow,
                    "ref": ref,
                },
                "internalParameters": {"toolchain": toolchain},
                "resolvedDependencies": [
                    {"uri": source_uri, "digest": {"gitCommit": source_sha}},
                    {"uri": "file://sbom.spdx.json", "digest": {"sha256": sbom_hex}},
                ],
            },
            "runDetails": {
                "builder": {"id": builder_id},
                "metadata": {
                    "invocationId": invocation_id,
                    "startedOn": started,
                    "finishedOn": finished,
                },
            },
        },
    }


def create_provenance(
    *,
    repository: str,
    source_sha: str,
    workflow: str,
    ref: str,
    invocation_id: str,
    builder_id: str,
    toolchain: Mapping[str, str],
    sbom_digest: str,
    artifacts: Iterable[Mapping[str, str]],
    started_on: str,
    finished_on: str,
) -> dict[str, Any]:
    _validate_source_identity(repository, source_sha, workflow, ref, invocation_id, builder_id)
    normalized_tools = _normalize_toolchain(toolchain)
    sbom_hex = _digest(sbom_digest, "SBOM digest")
    subjects = _normalize_subjects(artifacts)
    started, finished = _time_window(started_on, finished_on)
    return _build_statement(
        repository, source_sha, workflow, ref, invocation_id, builder_id,
        normalized_tools, sbom_hex, subjects, started, finished,
    )


def _require_mapping(value: Any, description: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ProvenanceError(f"{description} is missing or malformed")
    return value


def _verify_source_sha(external: Mapping[str, Any], expected_sha: str) -> None:
    if not SHA40.fullmatch(expected_sha) or external.get("sourceSha") != expected_sha:
        raise ProvenanceError("provenance does not bind the expected exact source SHA")


def _dependency_has_digest(item: Any, key: str, expected: str) -> bool:
    if not isinstance(item, Mapping):
        return False
    digest = item.get("digest")
    return isinstance(digest, Mapping) and digest.get(key) == expected


def _verify_resolved_dependencies(definition: Mapping[str, Any], source_sha: str, sbom_hex: str) -> None:
    dependencies = definition.get("resolvedDependencies")
    if not isinstance(dependencies, list):
        raise ProvenanceError("resolvedDependencies are missing")
    source_found = any(_dependency_has_digest(item, "gitCommit", source_sha) for item in dependencies)
    sbom_found = any(_dependency_has_digest(item, "sha256", sbom_hex) for item in dependencies)
    if not source_found:
        raise ProvenanceError("provenance resolved dependencies do not bind the source commit")
    if not sbom_found:
        raise ProvenanceError("provenance resolved dependencies do not bind the SPDX SBOM digest")


def _verify_toolchain(definition: Mapping[str, Any], expected: Mapping[str, str] | None) -> None:
    internal = _require_mapping(definition.get("internalParameters"), "internalParameters")
    actual = _normalize_toolchain(internal.get("toolchain"))
    if expected is not None and actual != _normalize_toolchain(expected):
        raise ProvenanceError("provenance toolchain differs from the expected pinned toolchain")


def _verify_run_details(predicate: Mapping[str, Any]) -> None:
    details = _require_mapping(predicate.get("runDetails"), "runDetails")
    builder = _require_mapping(details.get("builder"), "builder")
    metadata = _require_mapping(details.get("metadata"), "metadata")
    if not builder.get("id") or not metadata.get("invocationId"):
        raise ProvenanceError("provenance builder and invocation identities are required")
    _time_window(str(metadata.get("startedOn", "")), str(metadata.get("finishedOn", "")))


def _expected_subject_map(artifacts: Iterable[Mapping[str, str]]) -> dict[str, str]:
    expected = {}
    for artifact in artifacts:
        if not isinstance(artifact, Mapping):
            raise ProvenanceError("expected artifact subjects must be objects")
        name = str(artifact.get("name", ""))
        if not name or name in expected:
            raise ProvenanceError("expected artifact subjects must have unique non-empty names")
        expected[name] = _digest(str(artifact.get("digest", "")), "expected artifact digest")
    return expected


def _verify_subjects(statement: Mapping[str, Any], expected: Iterable[Mapping[str, str]] | None) -> None:
    subjects = statement.get("subject")
    if not isinstance(subjects, list) or not subjects:
        raise ProvenanceError("provenance subjects are missing")
    actual = {}
    for item in subjects:
        record = _require_mapping(item, "provenance subject")
        name = record.get("name")
        digest = _require_mapping(record.get("digest"), "subject digest")
        if not isinstance(name, str) or not name.strip() or name in actual:
            raise ProvenanceError("provenance subject names must be unique and explicit")
        actual[name] = _digest("sha256:" + str(digest.get("sha256", "")), f"{name} subject digest")
    if expected is not None and actual != _expected_subject_map(expected):
        raise ProvenanceError("provenance subjects differ from the expected artifact digest inventory")


def verify_provenance(
    statement: Mapping[str, Any],
    *,
    expected_source_sha: str,
    expected_sbom_digest: str,
    expected_toolchain: Mapping[str, str] | None = None,
    expected_artifacts: Iterable[Mapping[str, str]] | None = None,
) -> None:
    if statement.get("_type") != STATEMENT_TYPE or statement.get("predicateType") != SLSA_PREDICATE:
        raise ProvenanceError("unsupported in-toto/SLSA provenance statement")
    predicate = _require_mapping(statement.get("predicate"), "provenance predicate")
    definition = _require_mapping(predicate.get("buildDefinition"), "buildDefinition")
    external = _require_mapping(definition.get("externalParameters"), "externalParameters")
    _verify_source_sha(external, expected_source_sha)
    sbom_hex = _digest(expected_sbom_digest, "expected SBOM digest")
    _verify_resolved_dependencies(definition, expected_source_sha, sbom_hex)
    _verify_toolchain(definition, expected_toolchain)
    _verify_run_details(predicate)
    _verify_subjects(statement, expected_artifacts)
