# Evidence index (small files only)

This repository path may contain preregistered protocols, versioned JSON manifests, `index.jsonl`, and `claims.yaml` only. Keep each committed file below 200 KiB. Raw recordings, human data, bulky outputs, plots, logs, and fuzz corpora never belong in Git or GitHub Actions artifacts.

Validate sanitized run metadata with `python3 tools/evidence_manifest.py <manifest.json>` against `manifest.schema.json`; failed/cancelled/skipped runs remain evidence and must not be relabelled as success.

Large outputs are intended for a separately controlled private evidence repository and tagged Releases, but that repository has not been provisioned/verified. Evidence upload automation is therefore blocked. Do not claim a run is reproducible until its manifest, immutable outputs, code SHA, protocol, configuration, seeds, toolchain, dataset licence, and hashes are available.
