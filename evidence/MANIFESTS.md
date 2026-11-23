# Evidence manifests and retention

## Purpose

Every retained CI/evaluation result is tied to an immutable repository, workflow run, exact commit SHA, conclusion, and content digest. A manifest is provenance metadata, not proof of scientific validity.

## Manifest format and validation

- Schema: `evidence/manifest.schema.json`.
- Validator: `python3 tools/evidence_manifest.py path/to/manifest.json`.
- Failure, cancellation, skipped, and incomplete runs are valid evidence states and must not be silently discarded or relabelled as success.
- Artifact entries require a repository-relative path, approved sanitized classification, SHA-256, and byte count.
- The validator rejects common raw-data extensions, obvious human-data path markers, path traversal, duplicate paths, and unapproved classifications. It is a guardrail, not a substitute for human privacy review.

## Storage tiers

1. **Repository**: schema, sanitized examples, compact manifests, and small textual summaries only.
2. **Private evidence archive**: larger non-sensitive test reports and derived outputs, only after the owner verifies the destination repository, least-privilege credentials, retention, and access controls.
3. **Never store in Git, Actions artifacts, or Releases**: health data, human recordings, raw datasets, subject identifiers, credentials, tokens, private research proposals, budgets, prompts, or agent conversations.

Do not assume the private `helmet-evidence` repository exists or is accessible. Archive provisioning, backup, restore, and retention remain BLOCKED until independently verified.

## Reproducibility fields

Record run ID, workflow name, repository, exact full commit SHA, start/completion timestamps, conclusion, artifact paths, SHA-256, byte count, toolchain versions, configuration identifiers, deterministic seed where applicable, and relevant test command. Store only sanitized configuration metadata; never embed secrets or human data.

## Restore and integrity protocol

A future archive integration must:
- use a separately scoped credential with write access only to the intended private destination;
- upload only after classification and manifest validation;
- verify uploaded content by digest;
- preserve failed-run manifests and prior versions;
- perform a documented restore drill into a temporary location and compare every digest;
- record operator, timestamp, source run, destination release, and result.

Until the destination and permissions are verified, do not implement an upload action or claim backup readiness.
