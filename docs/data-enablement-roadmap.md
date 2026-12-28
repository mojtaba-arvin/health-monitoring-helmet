# سامانه ایمن‌نگر (Amin-Negar) Data Enablement Adoption Roadmap

**Decision:** The first user-provided data path is offline validation and deterministic replay of non-human synthetic or bench traces only. Human-subject, worker, patient, or wearer data is not authorized by this roadmap.

## Architecture decisions

- Reuse `helmet-hal` sample types, `helmet-core` ordering/status validation, the versioned recording/session contract, evidence manifest, and dataset-rights policy.
- Keep file parsing, filesystem access, Parquet handling, intake, and replay orchestration outside the deterministic Rust core.
- Require explicit source classification and provenance. The first accepted sources are synthetic fixtures and non-human bench captures.
- Qualification means replayable under a declared HAL/software contract only. It is not physiological, scientific, clinical, safety, HIL, or physical-device evidence.
- Keep raw traces local/private. CI contains only small synthetic fixtures; no raw capture in GitHub, Actions artifacts, Releases, telemetry, or public evidence.
- Human-data expansion remains blocked on privacy/retention/access/deletion decision [#73](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/73) and ethics/consent/rights [#83](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/83). Local-only execution does not waive these prerequisites.
- Preserve hardware/HIL and M5 scientific evidence gates.

## Ordered roadmap

1. **Architecture record:** this document and [Issue #393](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/393) record the restricted adoption boundary.
2. **Non-human trace package:** implement [Issue #391](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/391) using a versioned manifest, bounded Parquet resources, path confinement, hashes, HAL semantics, and deterministic replay.
3. **Software replay acceptance:** verify offline CLI operation, deterministic behavior, failure cases, privacy-safe reports, and synthetic-only CI.
4. **Future human-data decision:** only after #73/#83 are evidenced may a separate ADR and scoped issue evaluate human-data intake. This roadmap does not authorize it.

## Acceptance boundary

An engineer can locally validate and replay an authorized non-human trace under the current software contract. No physiological validity, clinical accuracy, safety, HIL, or real-world performance claim follows.
