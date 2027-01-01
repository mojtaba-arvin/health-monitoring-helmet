# ADR 0040: Isolated synthetic-first research environment

- **Status:** Accepted for the software baseline; human-data activation remains prohibited
- **Decision owner:** Repository maintainer for engineering architecture; future controller, data owner, privacy/security owners, ethics body, and qualified counsel remain external decision-makers
- **Date:** 2027-01-01
- **Related work:** #1003, #83 (M5 ethics), #569 (M5 data-flow preparation), ADR 0005, ADR 0009, ADR 0027, ADR 0031, ADR 0037

## Context

The repository needs a reproducible research workspace with a dataset catalog, source/version hashes, retention metadata, scoped access, pseudonymization, consent receipts, and import-to-result lineage. The operational Gateway and Central services already have their own stores, identity, audit, retention, and consent controls. Research artifacts must not share those operational databases or silently inherit operational access.

The repository does not have an ethics determination or approval to recruit participants or collect, import, process, export, or publish human data. ADR 0027 is preparatory only. M5-ETHICS #83 remains NOT_GRANTED, and M5 data-flow preparation is not an approval to use participant data. Software work can proceed with synthetic fixtures only.

A dependency on the final M5 ethics decision would incorrectly block implementation of an isolated synthetic-only workspace. The ethics decision is a gate for human-data activation, not for building or testing the software boundary.

## Decision

1. **Separate workspace and storage.** Research files and metadata use an explicit research root and a dedicated research SQLite database. The root/database must not be equal to, inside, or contain the configured Gateway or Central operational storage roots. Research code must not import or instantiate `gateway.store.SQLiteStore` or `central.store.CentralStore`. The workspace contains research metadata and explicitly admitted research files only; it is not an operational event store.
2. **Synthetic-only default.** Dataset classes are explicit. A `synthetic` dataset is accepted only when its dataset ID, owner, source URI/version, SHA-256, workspace-relative path, and finite retention exactly match the repository-maintained `research/synthetic-fixtures.json` allowlist. Exports read only the hash-verified registered file; callers cannot inject arbitrary rows. `deidentified` and `human` datasets are treated as human-data operations and fail closed by default. A caller cannot enable them with a boolean supplied by a dataset file or request.
3. **Reuse consent contracts without reusing operational data.** Reuse `gateway.consent.models` and `gateway.consent.registry` for their versioned, pseudonymous, append-only consent contract. Instantiate the registry only against the dedicated research database. Do not use the operational Gateway database, operational bearer tokens, or operational event records as research consent or identity state.
4. **Human-data activation gate.** The default `ConsentPolicy` remains `alert_only_mode=True` and `human_data_enabled=False`. Activation requires all explicit approvals already represented by the consent contract: `ethics_approval`, `privacy_legal_approval`, `data_rights_approval`, `controller_approval`, and `retention_policy_approved`, plus an active, unrevoked, purpose/scope/recipient-matched consent receipt. Missing, stale, ambiguous, or absent evidence denies the operation. The current `ResearchWorkspace` constructor does not accept a policy override, so callers cannot enable human-data use in this software-only phase; any future activation requires a separate reviewed implementation after genuine evidence exists. This software gate is not itself an ethics approval or lawful-basis determination.
5. **Dataset catalog and retention.** Each immutable dataset version records an opaque dataset ID, owner, source URI, source version, SHA-256 of the admitted file, classification, purpose, schema version, retention policy, creation time, and expiry. Retention must be finite and positive. Expiry/deletion events are auditable; a missing retention value is rejected rather than treated as indefinite retention.
6. **Pseudonymous research exports.** Direct identifiers are removed from research exports. Subject pseudonyms are derived with a workspace-held HMAC secret that is never committed, logged, or placed in CI artifacts. The secret is supplied by the deployment environment. Raw identifiers and reversible identity maps are not stored in the catalog or exported. Pseudonymization is not anonymization and does not authorize human-data processing.
7. **Least-privilege research access.** Research authorization is separate from operational Gateway tokens and requires an explicit role, dataset allow-list, and purpose allow-list. Researcher, data-steward, privacy-officer, and auditor roles receive distinct actions. Wildcard dataset or purpose grants are rejected. Dataset scope and purpose are checked on every read, export, experiment, consent, and lineage operation.
8. **Append-only lineage.** Every admitted dataset has an immutable lineage chain with `import`, `transform`, `experiment`, and `result` stages. Events carry input/output SHA-256 values, tool version, configuration hash, timestamp, and a parent event reference. Non-import stages must reference a prior event for the same dataset. Lineage records contain no direct identifiers or participant payloads.
9. **Human-data prerequisites remain external.** M5-ETHICS #83 and the other M5 requirements remain prerequisites only for human-data activation. They are not prerequisites for implementing or testing the synthetic-only workspace. No M5 issue is closed or marked approved by this ADR.

## Security and privacy boundaries

- No human health data, raw PPG/IMU payloads, direct identifiers, consent forms, credentials, or participant files are admitted to Git, GitHub Issues, CI artifacts, or releases.
- Research catalog, consent receipts, lineage, and dataset files are stored under the isolated research root. The operational Gateway/Central stores remain separate.
- HMAC secrets are deployment-managed and never default to a repository constant. Missing secrets fail closed for pseudonymized export.
- A pseudonym is still linkable data when a key or auxiliary information exists; do not describe pseudonymization as anonymization.
- Retention metadata and logical deletion do not prove physical erasure from filesystem snapshots, SQLite WAL pages, backups, or flash media. Those properties remain deployment-specific and UNVERIFIED.
- Synthetic gas, physiology, motion, and location fixtures are not ground truth and must not be used for operational safety, clinical decisions, or human-subject research.

## Consequences

The repository can implement and test the workspace now with synthetic fixtures, including catalog metadata, scoped access, pseudonymized export behavior, consent receipt lifecycle, and lineage. The default configuration remains unable to ingest or export human data. Future human-data activation requires the genuine external evidence and approvals listed above, a reviewed policy change, and regression tests; it cannot be enabled by changing a dataset classification or environment variable alone.

The research environment is not a production deployment, a legal determination, a DPIA, a consent instrument, a data-owner permission, an ethics approval, a clinical validation, or a claim of regulatory compliance.

## Verification obligations

- Prove research storage paths are disjoint from configured Gateway and Central operational stores.
- Prove dataset catalog records owner, source, source version, content hash, and finite retention.
- Prove consent records are versioned, scoped, immutable, auditable, and revocable.
- Prove exports contain no direct identity fields or raw identifier values.
- Prove role, dataset, and purpose scopes are enforced.
- Prove import → transform → experiment → result lineage is linked by immutable hashes and parent references.
- Prove human/deidentified dataset operations remain denied with the default M5 policy and absent approvals.
