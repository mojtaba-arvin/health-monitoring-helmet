# ADR 0023: Local package and replay for non-human sensor traces

- **Status:** Accepted for software-engineering scope only
- **Date:** 2026-12-06
- **Decision authority:** Owner-authorized engineering agent under Issue #391
- **Tracking:** [Issue #391](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/391)
- **Related:** ADR 0005 (dataset rights), ADR 0006 (sensor contracts), ADR 0009 (privacy and retention, tracked by #73), ADR 0016 (evidence publication), ADR 0017 (evidence-based decisions), Issue #83 (ethics, consent, legal basis and data access), Issues #79/#80/#81 (hardware/HIL).

## Context

The repository defines raw typed PPG and IMU observations in helmet-hal, explicit validity states and monotonic timestamp/sequence validation in helmet-core, and a deterministic software simulator. The engineering specification describes a versioned Parquet recording/session format and a manifest with schema, configuration, provenance and integrity metadata.

The gateway package is a placeholder. There is no user-facing recording importer or local replay CLI. The simulator queue is a HAL test backend, not a file ingestion boundary. The evidence manifest is a sanitized output/provenance record, not a raw dataset intake system.

## Decision

### 1. First adoption level: local trace package only

Implement an offline package and CLI for deterministic synthetic fixtures and non-human bench captures with documented source ownership and rights. This is an engineering input boundary, not a general dataset workspace, multi-user catalog, cloud ingestion service or production gateway.

### 2. Human data is excluded

The initial source profile MUST reject:
- human-subject, patient, worker or wearer recordings;
- PPG/ECG/IMU traces collected from people;
- identity maps and direct identifiers;
- sources with unknown human-data status or unverified rights.

A source must explicitly declare human_data=false. This is a fail-closed declaration, not a legal determination. A future human-data profile requires separate evidence for the privacy/retention policy in #73, ethics/data-rights requirements in #83, and an approved storage/retention/deletion path. This ADR does not close or replace those Issues.

### 3. Preserve the existing HAL sample semantics

The package maps directly to current raw PPG and IMU observations:
- monotonic acquisition timestamp in microseconds;
- per-device increasing sequence number;
- explicit InputStatus;
- opaque raw optical ADC count, channel and LED-slot identifiers;
- raw inertial acceleration/angular-rate counts;
- configuration identifier.

The IMU vectors retain the HAL's fixed three-count arrays rather than inventing an axis mapping. A read_kind field distinguishes Sample from Unavailable. Unavailable rows retain a trace event cursor, require a non-valid status and null raw fields; sample rows preserve raw fields even when their status is faulty. Missing data is never zero-filled. The schema does not invent sample rate, sensor part/revision, calibration, physical units, optical geometry, physiological labels, fall labels, thresholds, or derived bpm/SpO2. The only supported contract identifier is helmet-hal/raw-sample-v1. Every row's configuration identifier must be declared in the manifest; declaration does not prove a physical configuration or calibration.

### 4. Versioned package and Parquet resources

A version-2 package contains manifest.json, manifest.sha256, and one or both Parquet resources. It distinguishes Sample from Unavailable reads: unavailable PPG raw fields are null, while unavailable fixed-size IMU vectors contain three null elements (the vector itself remains present). The manifest schema is published at contracts/sensors/trace-package.schema.json. Resource columns and Arrow types are fixed by the CLI and mirror the HAL types. Resource paths are canonical relative paths under the package root. The detached manifest digest avoids a self-referential hash.

### 5. Validation and qualification are distinct

Validation checks manifest shape, source class, resource schema, file and uncompressed-size bounds, root confinement, symlink rejection, manifest/resource SHA-256, configuration references, timestamp/sequence ordering and status encodings. It uses helmet_py to invoke the existing Rust helmet-core validator; it does not reimplement the ordering contract.

Qualification is scoped to deterministic software replay under the declared HAL contract. A package without fault rows is replayable; a package containing explicit non-valid InputStatus rows is partially_qualified and remains replayable with those faults preserved. Invalid ordering, malformed data, unsupported source, unknown references or integrity failures are rejected with exact reasons.

### 6. Keep parsing outside the core

Parquet parsing, filesystem access, package validation and CLI remain in tools/trace_package.py. helmet-core remains no_std, deterministic and free of I/O. helmet-hal and core sample types are unchanged. The CLI streams Parquet in bounded batches and replay emits local JSONL preserving all raw fields and statuses.

### 7. Privacy and resource safety

- No network access or external account is used by inspect, seal, validate or replay.
- Raw source files and detailed replay output remain local and private.
- The CLI enforces a 1 MiB manifest, 128 MiB compressed resource, 512 MiB uncompressed resource and 1,000,000 rows per resource; processing uses bounded batches.
- Traversal, symlink paths, unknown schema fields, undeclared configurations and hash mismatches fail closed.
- CI uses only tiny synthetic fixtures. Raw traces are never uploaded to GitHub, CI, Releases, telemetry or public evidence.
- Local retention and deletion are the operator's responsibility. Pseudonymous IDs may still be personal data.

### 8. Evidence boundary

A successful replay is software implementation verification only. It is not physiological validation, clinical accuracy, safety effectiveness, physical sensor characterization, HIL, or real-world helmet performance. Simulation and synthetic fixtures are not scientific ground truth. Hardware acceptance remains owned by M4; human-data requirements remain separate under #73 and #83.

## Alternatives considered

- **General BYOD data workspace:** rejected; it would introduce accounts, multi-tenancy, remote upload, cloud storage and catalog scope before the gateway exists.
- **Reuse the evidence manifest:** rejected; it describes sanitized outputs and intentionally excludes raw recordings.
- **Accept all public physiological datasets:** rejected; public availability does not establish uniform licences or redistribution rights, and ADR 0005 records source-specific restrictions.
- **Accept human traces locally before privacy/ethics decisions:** rejected; local-only processing does not establish lawful basis, consent, rights, purpose limitation, secure retention/deletion or ethics approval.
- **Put file parsing into helmet-core:** rejected; it violates the deterministic no_std boundary.

## Consequences

Engineers can inspect, seal, validate and replay synthetic/non-human bench traces locally without a maintainer-provided raw dataset. The trace package is a versioned data contract, not an evidence manifest. Existing HAL/core semantics remain unchanged. The feature does not unblock M3, M4, M5, HIL, ethics or scientific gates.

## Revisit when

Revisit human-data import only after #73 and #83 are evidenced and a specific supported use, lawful basis, consent/rights model, storage location, retention/deletion procedure and verification plan are documented. Revisit a broader workspace only after actual concurrent-user, catalog, access-control or deployment requirements are established.
