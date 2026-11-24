# ADR 0016: Private evidence archive, encrypted backup, and release publication

- Status: Accepted by explicit owner instruction on 2026-11-24; operational rollout blocked
- Decision owner: Repository owner
- Scope: M0 evidence retention, backup, and publication boundary
- Supersedes: The unresolved provider-selection language in ENGINEERING.md §21.6 and §21.8 only

## Context

The engineering specification previously left the large-output archive provider undecided and described a second private repository as a proposal. The owner has now explicitly selected two GitHub mechanisms: versioned Releases for approved derived bundles, and a separate private repository named `helmet-evidence` for encrypted repository backups and permitted evidence artifacts.

This is a storage/publication decision only. It does not approve human-subject data collection, ethics, dataset redistribution, scientific claims, or public release.

## Decision

1. The primary repository remains private and contains source code, protocols, schemas, small sanitized manifests, indexes, claim records, and documentation. Raw human data, direct identifiers, recordings, credentials, private keys, and restricted datasets MUST NOT enter Git, Releases, Actions artifacts, or the backup repository.
2. GitHub Releases are used for explicitly allow-listed, sanitized, derived bundles and milestone snapshots. Each release MUST identify the source commit SHA, protocol/version where applicable, manifest, SHA-256 checksums, evidence classification, and a concise change record. Releases are not treated as immutable storage; signed tags and retained checksums are separate integrity controls.
3. `helmet-evidence` is the designated second private repository for encrypted weekly source-repository backups and permitted large derived evidence outputs. The backup artifact is encrypted before upload (age or an equivalently reviewed authenticated-encryption format). The encryption recipient/public key may be available to the runner; the decryption key MUST remain offline or in a separately controlled owner-held secret store and MUST never be committed.
4. Backup automation MUST use a fine-grained token or GitHub App installation token restricted to `helmet-evidence` with only the permissions needed to write backup objects/releases. Store it as a source-repository Actions secret. Do not reuse the normal development token or grant organization/account-wide access.
5. Each backup MUST include a machine-readable manifest with source repository, source commit SHA, creation time, archive format, encrypted byte count, ciphertext SHA-256, and tool version. Backups are append-only by dated identifier; workflows MUST NOT force-push or overwrite an earlier backup.
6. A scheduled weekly backup and a periodic offline copy are required. A backup is not considered operational until the destination exists, permissions are verified, an encrypted backup is uploaded, and a restore drill reconstructs the source commit and verifies the recorded hashes. The second GitHub repository is not a substitute for an offline copy or disaster-recovery plan.
7. The archive and backup implementation remains a human-gated M0 task until the repository is provisioned, credentials are configured, and a restore drill is recorded. This ADR records the provider decision; it does not claim provisioning or backup success.
8. Public release is out of scope. Any future public export requires the existing explicit allow-list export into a fresh repository with clean history and a separate owner decision. Never change this private repository's visibility.

## Consequences

- `helmet-evidence` is the selected destination name. Its existence, creation, access, secrets, and backup readiness remain UNVERIFIED until live checks succeed.
- The current GitHub connector exposes no repository-creation operation. The repository cannot be provisioned from this execution session; no substitute repository or public repository will be created.
- M0-ARCHIVE remains human-gated for provisioning, least-privilege access, encryption-key handling, scheduled execution, offline copy, and restore evidence.
- No workflow may upload raw human data or rely on GitHub Releases as a substitute for encrypted backup.
- Retention, quota, artifact-size, and restore objectives must be verified against the live account and repository before activation.

## Owner decision

The owner explicitly approved the use of GitHub Releases for sanitized versioned bundles and a separate private `helmet-evidence` repository for encrypted backups on 2026-11-24.
