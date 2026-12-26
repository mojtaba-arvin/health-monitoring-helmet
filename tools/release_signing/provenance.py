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
    if not isinstance(value, str) or not value.startswith("sha256:") or not SHA256.fullmatch(value.removeprefix("sha256:")):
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
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise ProvenanceError("repository must be owner/name")
    if not SHA40.fullmatch(source_sha):
        raise ProvenanceError("source_sha must be a full lowercase Git commit SHA")
    if not workflow.startswith(".github/workflows/") or ".." in workflow.split("/"):
        raise ProvenanceError("workflow must be a repository workflow path")
    if not ref.startswith("refs/") or not invocation_id.strip() or not builder_id.strip():
        raise ProvenanceError("ref, invocation_id, and builder_id are required")
    sbom_hex = _digest(sbom_digest, "SBOM digest")
    if not isinstance(toolchain, Mapping) or not toolchain:
        raise ProvenanceError("toolchain must contain pinned tool names and versions")
    for name, version in toolchain.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(version, str) or not version.strip():
            raise ProvenanceError("toolchain entries require non-empty names and versions")
        if any(fragment in name.lower() for fragment in SECRET_KEY_FRAGMENTS) or any(fragment in version.lower() for fragment in SECRET_KEY_FRAGMENTS):
            raise ProvenanceError("toolchain metadata cannot contain secret-like field names or values")
    subjects = []
    seen = set()
    for artifact in artifacts:
        name = str(artifact.get("name", ""))
        digest = _digest(str(artifact.get("digest", "")), f"{name or 'artifact'} digest")
        if not name or name in seen:
            raise ProvenanceError("artifact subjects require unique non-empty names")
        seen.add(name)
        subjects.append({"name": name, "digest": {"sha256": digest}})
    if not subjects:
        raise ProvenanceError("at least one artifact subject is required")
    started = _timestamp(started_on, "started_on")
    finished = _timestamp(finished_on, "finished_on")
    if datetime.fromisoformat(finished.replace("Z", "+00:00")) < datetime.fromisoformat(started.replace("Z", "+00:00")):
        raise ProvenanceError("finished_on cannot precede started_on")

    source_uri = f"git+https://github.com/{repository}@{source_sha}"
    sbom_uri = f"file://sbom.spdx.json"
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
                "internalParameters": {"toolchain": dict(sorted(toolchain.items()))},
                "resolvedDependencies": [
                    {"uri": source_uri, "digest": {"gitCommit": source_sha}},
                    {"uri": sbom_uri, "digest": {"sha256": sbom_hex}},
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
    predicate = statement.get("predicate")
    if not isinstance(predicate, Mapping):
        raise ProvenanceError("provenance predicate is missing")
    definition = predicate.get("buildDefinition")
    if not isinstance(definition, Mapping):
        raise ProvenanceError("buildDefinition is missing")
    external = definition.get("externalParameters")
    if not isinstance(external, Mapping) or external.get("sourceSha") != expected_source_sha:
        raise ProvenanceError("provenance does not bind the expected exact source SHA")
    if not SHA40.fullmatch(expected_source_sha):
        raise ProvenanceError("expected source SHA is invalid")
    toolchain = (definition.get("internalParameters") or {}).get("toolchain")
    if not isinstance(toolchain, Mapping) or not toolchain:
        raise ProvenanceError("provenance must bind a non-empty toolchain")
    if any(
        not isinstance(name, str) or not name.strip()
        or not isinstance(version, str) or not version.strip()
        or any(fragment in name.lower() or fragment in version.lower() for fragment in SECRET_KEY_FRAGMENTS)
        for name, version in toolchain.items()
    ):
        raise ProvenanceError("provenance toolchain contains invalid or secret-like metadata")
    if expected_toolchain is not None and dict(toolchain) != dict(expected_toolchain):
        raise ProvenanceError("provenance toolchain differs from the expected pinned toolchain")
    sbom_hex = _digest(expected_sbom_digest, "expected SBOM digest")
    dependencies = definition.get("resolvedDependencies")
    if not isinstance(dependencies, list):
        raise ProvenanceError("resolvedDependencies are missing")
    if not any(
        isinstance(item, Mapping)
        and (item.get("digest") or {}).get("gitCommit") == expected_source_sha
        for item in dependencies
    ):
        raise ProvenanceError("provenance resolved dependencies do not bind the source commit")
    if not any(
        isinstance(item, Mapping)
        and (item.get("digest") or {}).get("sha256") == sbom_hex
        for item in dependencies
    ):
        raise ProvenanceError("provenance resolved dependencies do not bind the SPDX SBOM digest")
    run_details = predicate.get("runDetails")
    if not isinstance(run_details, Mapping):
        raise ProvenanceError("runDetails are missing")
    builder = run_details.get("builder")
    metadata = run_details.get("metadata")
    if not isinstance(builder, Mapping) or not builder.get("id"):
        raise ProvenanceError("provenance builder identity is missing")
    if not isinstance(metadata, Mapping) or not metadata.get("invocationId"):
        raise ProvenanceError("provenance invocation identity is missing")
    started = _timestamp(str(metadata.get("startedOn", "")), "startedOn")
    finished = _timestamp(str(metadata.get("finishedOn", "")), "finishedOn")
    if datetime.fromisoformat(finished.replace("Z", "+00:00")) < datetime.fromisoformat(started.replace("Z", "+00:00")):
        raise ProvenanceError("provenance finishedOn precedes startedOn")

    subjects = statement.get("subject")
    if not isinstance(subjects, list) or not subjects:
        raise ProvenanceError("provenance subjects are missing")
    actual = {}
    for item in subjects:
        if not isinstance(item, Mapping):
            raise ProvenanceError("every provenance subject must be an object")
        name = item.get("name")
        digest = item.get("digest")
        if not isinstance(name, str) or not name.strip() or name in actual or not isinstance(digest, Mapping):
            raise ProvenanceError("provenance subject names and digest objects must be unique and explicit")
        actual[name] = _digest("sha256:" + str(digest.get("sha256", "")), f"{name} subject digest")
    if expected_artifacts is not None:
        expected = {}
        for item in expected_artifacts:
            name = str(item.get("name", ""))
            if not name or name in expected:
                raise ProvenanceError("expected artifact subjects must have unique non-empty names")
            expected[name] = _digest(str(item.get("digest", "")), "expected artifact digest")
        if actual != expected:
            raise ProvenanceError("provenance subjects differ from the expected artifact digest inventory")
