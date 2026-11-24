# ADR 0016: Sanitized evidence publication through GitHub Releases

- Status: Accepted owner decision, 2026-11-24
- Decision owner: Repository owner
- Scope: Retention of approved derived evidence; not disaster-recovery backup

## Context

The project needs a durable location for small, approved, sanitized derived evidence bundles without relying on short-lived Actions artifacts. The owner selected GitHub Releases as the agreed publication path. The owner also clarified that provisioning a second private backup repository and performing a backup/restore drill are not M0 exit requirements.

## Decision

1. GitHub Releases are the agreed destination for allow-listed, sanitized, derived evidence bundles and milestone snapshots.
2. Every published bundle must identify the source commit SHA, protocol/version where applicable, manifest, evidence classification, and SHA-256 checksums.
3. Raw human/health data, direct identifiers, recordings, restricted datasets, credentials, tokens, and private keys MUST NOT enter Git, Releases, Actions artifacts, or public evidence.
4. Release assets are not Actions artifacts and are not subject to the default 90-day Actions artifact retention policy. They are not immutable backups: a write-authorized actor can delete a Release or its assets. Do not claim otherwise.
5. A second private repository named `helmet-evidence`, encrypted repository backups, scheduled backup automation, offline copies, and restore drills are not part of M0 and are not required to close it. Do not provision or gate M0 on them.
6. Implement and verify sanitized Release-asset publication as part of the later evidence/experiment workflow when its milestone entry criteria and applicable human approvals are satisfied. This implementation work is not an independent M0 closeout gate.
7. Public release is out of scope. Any future public export requires a separate owner decision and a clean allow-listed export.

## Consequences

- No private backup destination or backup credential is assumed to exist.
- Do not upload raw or identifying human data to any GitHub storage location.
- Do not describe Release assets as immutable, as a backup, or as a restore-tested archive.
- The M0 plan must not contain a private archive provisioning/restore task or dependency.
