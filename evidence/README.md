# Evidence index (small files only)

This repository path may contain versioned JSON manifests, small sanitized reports, `index.jsonl`, and `claims.yaml` only. Keep each committed file below 200 KiB. Raw recordings, human data, bulky outputs, plots, raw logs, and fuzz corpora never belong in Git or GitHub Actions artifacts.

ADR 0016 records the storage boundary: GitHub Releases are for allow-listed sanitized derived bundles with source SHA, manifest, evidence classification, and SHA-256 checksums; the separate private `helmet-evidence` repository is for encrypted weekly repository backups and permitted large derived outputs. The destination has not been provisioned or access-verified, so backup readiness remains BLOCKED. Releases are not immutable storage. Raw human data, direct identifiers, recordings, restricted datasets, credentials, and private keys are prohibited from Git, Releases, Actions artifacts, and the backup repository.

## Manual GitHub Release publication

The manually triggered `.github/workflows/evidence.yml` workflow publishes only successful, indexed, allow-listed sanitized assets. It checks the exact source SHA against the manifest and main history, revalidates the manifest/index/checksums, scans the manifest and text assets for raw-data paths, personal identifiers, credentials, tokens, and private keys, and rejects incomplete reports or non-redistributable datasets.

Every Release dispatch requires M5-ENTRY (#82) to be closed. Simulation/physiological or confirmatory evidence additionally requires M5-ETHICS (#83) and M5-PREREG (#84) to be closed, with protocol/version and timestamp provenance present. These runtime gates do not block implementation and CI verification of the workflow itself; they block publication until the relevant milestone and external prerequisites are satisfied.

The workflow is manual and main-only. Validation runs with read-only permissions; only the final publisher receives `contents: write`. Release assets are distribution copies, not immutable backups. The indexed manifest and its source files remain the repository evidence record.

## Manifest, index, and claim validation

- Store one manifest at `evidence/runs/<task>/<run-id>/manifest.json`. Its output artifacts may reference only `evidence/runs/` or generated `docs/results/` paths.
- Every manifest must include at least one output with a SHA-256 digest and byte count. The validator checks that the referenced file exists and that its size and digest match.
- Do not use path aliases, backslashes, traversal segments, hidden raw-data suffixes (for example `.csv.json`), or files outside the allowed output prefixes.
- `evidence/index.jsonl` is append-only. Each line records `manifest_sha256`, `manifest_path`, `code_sha`, `status`, and `run_id`. Failed, cancelled, skipped, and incomplete runs remain indexed; never delete or relabel them.
- `evidence/claims.yaml` uses JSON-compatible YAML so the validator can parse it without an optional YAML dependency. Every claim must reference an indexed manifest hash, a successful run, and the same code SHA. The code SHA must exist in main history.
- Claim labels are exactly `implementation-verification` or `physiological-validation`. Simulation evidence is never physiological validation. Physiological claims additionally require appropriate external approvals and a reference instrument.
- Run `python3 tools/evidence validate` for repository-wide validation. Evidence-required PRs must add a schema-v2 manifest and run `python3 tools/evidence validate --require-manifest`.
- Result tables are generated from indexed manifests; do not enter result values by hand. Every table must carry its evidence label.

Manifest schema v1 is retained for sanitized CI evidence. Schema v2 records protocol/configuration and lockfile hashes, seeds, tool versions, dataset provenance when a dataset is used, pinned runner image and hardware metadata, runtime, bounded software metrics, and validation level. A software implementation-verification manifest may omit dataset metadata entirely when no dataset is used; do not invent a placeholder dataset or digest. OpenTimestamps provenance is optional for implementation-verification manifests and is required only by the applicable confirmatory/physiological protocol policy. The validator verifies source-file hashes when those files are present in the checkout. Physiological-validation manifests require their separate approval, ethics, and reference-instrument evidence.
