# Evidence index (small files only)

This repository path may contain preregistered protocols, versioned JSON manifests, `index.jsonl`, and `claims.yaml` only. Keep each committed file below 200 KiB. Raw recordings, human data, bulky outputs, plots, logs, and fuzz corpora never belong in Git or GitHub Actions artifacts.

Large outputs are intended for a separately controlled private evidence repository and tagged Releases, but that repository has not been provisioned/verified. Evidence upload automation is therefore blocked. Do not claim a run is reproducible until its manifest, immutable outputs, code SHA, protocol, configuration, seeds, toolchain, dataset licence, and hashes are available.

## Manifest, index, and claim validation

- Store one manifest at `evidence/runs/<run-id>/manifest.json`. Its output artifacts may reference only `evidence/runs/` or generated `docs/results/` paths.
- Every manifest must include at least one output with a SHA-256 digest and byte count. The validator checks that the referenced file exists and that its size and digest match.
- Do not use path aliases, backslashes, traversal segments, hidden raw-data suffixes (for example `.csv.json`), or files outside the allowed output prefixes.
- `evidence/index.jsonl` is append-only. Each line records `manifest_sha256`, `manifest_path`, `code_sha`, `status`, and `run_id`. Failed, cancelled, skipped, and incomplete runs remain indexed; never delete or relabel them.
- `evidence/claims.yaml` uses JSON-compatible YAML so the validator can parse it without an optional YAML dependency. Every claim must reference an indexed manifest hash, a successful run, and the same code SHA. The code SHA must exist in main history.
- Claim labels are exactly `implementation-verification` or `physiological-validation`. Simulation evidence is never physiological validation. Physiological claims additionally require human approval, ethics approval, and a reference instrument.
- Run `python3 tools/evidence validate` for repository-wide validation. Experiment PRs must add a manifest and run `python3 tools/evidence validate --require-manifest`.
- Result tables are generated from indexed manifests; do not enter result values by hand. Every table must carry its evidence label.

Manifest schema v1 is retained for sanitized CI evidence. Experiment PRs require schema v2, which records protocol and OpenTimestamps hashes, configuration and lockfile hashes, seeds, tool versions, dataset licence and digest, pinned runner image and hardware, runtime, metrics, confidence intervals, and validation level. The validator verifies source-file hashes when those files are present in the checkout. Physiological-validation manifests additionally require human approval, ethics approval, and a reference instrument. The dedicated T4 workflow and private archive integration remain M0 implementation work; T4 stays disabled until those gates are complete.

