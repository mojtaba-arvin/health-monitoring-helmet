# ADR 0023: Local package and replay for non-human sensor traces

- **Status:** Accepted for software-engineering scope only
- **Date:** 2026-12-06
- **Decision owner:** Owner-authorized engineering agent under Issue #391
- **Tracking:** [Issue #391](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/391)
- **Related:** ADR 0005 (dataset rights), ADR 0006 (sensor contracts), ADR 0009 (privacy and retention, tracked by #73), ADR 0016 (evidence archive and backup), ADR 0018 (phase-independent evidence infrastructure), Issue #83 (ethics, consent, legal basis and data access), Issues #79/#80/#81 (hardware/HIL).

## Context

The current repository defines raw typed PPG and IMU observations in helmet-hal, explicit validity states and monotonic timestamp/sequence validation in helmet-core, and a deterministic software simulator. The engineering specification describes a versioned Parquet recording/session format and a manifest with schema, configuration, provenance and integrity metadata.

The gateway package is explicitly a placeholder. There is no implemented user-facing recording importer or local replay CLI. The simulator queue is a HAL test backend, not a file ingestion boundary. The evidence manifest is a sanitized output/provenance record, not a raw dataset intake system.

This creates a small engineering gap: device integrators and software engineers cannot yet supply a local trace package, validate it against the current raw sample contract, and replay it through deterministic software checks. Solving this gap does not require public or maintainer-owned raw data.

The domain is safety-sensitive and the repository is public. ADR 0005 prohibits raw dataset mirroring and restricts dataset use by source-specific rights. ADR 0009 is still being completed under Issue #73, and Issue #83 governs external ethics, consent, legal basis and data access. Local processing does not remove privacy, consent, rights or retention obligations.

## Decision

### 1. First adoption level: local trace package only

Implement a local offline package and validator/qualification CLI for:
- deterministic synthetic fixtures; and
- non-human bench captures with documented source ownership and rights.

This is a Level 0/1 engineering input boundary. It is not a generic data workspace, multi-user catalog, cloud ingestion service, or production gateway.

### 2. Human data is excluded from this first scope

The initial source profile MUST reject or classify as unsupported:
- human-subject, patient, worker or wearer recordings;
- PPG/ECG/IMU traces collected from people;
- identity maps or direct identifiers;
- sources with unknown human-data status or unverified rights.

No raw human data may enter Git, Actions, Releases, issues, PRs, public artifacts or the repository's evidence archive. A future human-data profile requires a separate ADR after the privacy/retention policy in #73, ethics/data-rights requirements in #83, and an approved storage/retention/deletion path are evidenced. This ADR does not close or replace those Issues.

### 3. Preserve the existing HAL sample semantics

The trace schema maps directly to current raw PPG and IMU observations:
- monotonic acquisition timestamp in microseconds;
- per-device increasing sequence number;
- explicit InputStatus;
- opaque raw optical ADC count, channel and LED-slot identifiers;
- raw inertial acceleration/angular-rate counts;
- configuration identifier.

The schema must not invent sample rate, sensor part/revision, calibration, physical units, optical geometry, physiological labels, fall labels, thresholds, or derived bpm/SpO2. Sensor/configuration references must resolve to an approved contract or an explicit synthetic-fixture profile. Unresolved hardware properties remain unknown and cannot be inferred by the importer.

### 4. Separate package metadata from raw resources

Use a versioned package manifest plus bounded Parquet resource files, consistent with the recording intent in ENGINEERING.md §9. The package manifest records:
- package/schema identity and version;
- source class (synthetic fixture or non-human bench capture);
- source/provenance reference and ownership/rights declaration;
- modality/resource references, sizes and SHA-256;
- sensor-contract and configuration references;
- validation/qualification report identity and intended software-replay use.

The local package uses only relative resource paths beneath one configured root. Do not put absolute host paths, secrets, direct identifiers or raw sample values in a shareable manifest.

### 5. Validation and capability qualification are distinct

Technical validation checks package structure, schema, supported source class, resource integrity, bounds, timestamp/sequence ordering, status encoding and contract references.

Qualification is scoped to the named capability: deterministic software replay under the declared HAL contract. Results can be accepted, partially qualified, unsupported or rejected, with explicit reasons. A successful replay says only that the supplied trace can exercise the declared software contract.

The tool must preserve raw values and every fault status. It must not turn a missing, stale, saturated, invalid, transport-fault or device-fault sample into a plausible healthy value. Replay must reject non-monotonic timestamps and non-increasing sequence numbers according to helmet-core semantics.

### 6. Keep parsing and storage outside the processing core

The Parquet parser, filesystem access, package validation and CLI belong in an outer tool/application boundary. helmet-core remains deterministic, no_std, platform-independent and free of I/O. helmet-hal retains typed sample ports and transport-neutral contracts. The importer may adapt validated rows into the existing HAL types; it must not change the core sample semantics to accommodate malformed data.

### 7. Local privacy, integrity and resource safety

- No network access or external account is needed for local validation/replay.
- Treat files, archives, metadata and path names as untrusted input.
- Enforce package-root path confinement, reject traversal and symlink escapes, and bound compressed/uncompressed size, file count, rows, parser time and memory.
- Verify manifest and resource SHA-256 before replay.
- Do not execute uploaded scripts or macros.
- Keep source files and detailed per-row failures local; CI uses only small synthetic fixtures.
- Do not upload source traces to GitHub, CI, Releases, telemetry or public evidence.
- Document local retention and deletion; pseudonymous IDs may still be personal data.

### 8. Evidence and claim boundary

A trace package is not itself an evidence manifest. The existing evidence/index/claims flow remains restricted to small sanitized outputs and content-free provenance. A successful local replay is software implementation verification only; it is not physiological validation, clinical accuracy, safety effectiveness, physical sensor characterization, HIL, or real-world helmet performance. Simulation and synthetic fixtures remain software tests, not scientific ground truth.

Hardware and sensor acceptance remains owned by the M4 Issues and gates. No raw-data importer may select a sensor, calibration, sample rate or threshold by assumption.

## Alternatives considered

### Build a general BYOD data workspace

Rejected. The product is not yet a multi-tenant data workspace, and gateway/recording functionality is not implemented. A general catalog, accounts, remote upload, cloud storage or arbitrary connector framework would exceed the current product boundary.

### Reuse the evidence manifest as an intake manifest

Rejected. The evidence manifest describes validated run outputs, hashes and claims. It intentionally disallows raw recordings and is not a resource-ingestion schema.

### Accept all public physiological datasets

Rejected. Public availability is not a uniform license or proof of redistribution rights. ADR 0005 records conflicting or non-commercial terms, missing file-level permissions and population/placement limitations. Raw datasets remain external and are not mirrored.

### Accept human traces locally before privacy/ethics decisions

Rejected. Local-only execution does not establish lawful basis, informed consent, data-owner rights, purpose limitation, secure retention/deletion or ethics approval. Human-data support remains separately gated.

### Put file parsing into helmet-core

Rejected. It would violate the deterministic no_std processing-core boundary and couple core behavior to storage formats and untrusted input parsing.

## Consequences

- Engineers can validate and replay synthetic/non-human bench traces locally without a maintainer dataset.
- The package becomes an explicit, versioned data contract rather than an undocumented file convention.
- Existing HAL and core semantics remain unchanged.
- No raw human or sensitive health dataset is made publishable.
- Future sensor/recording user workflows have a clear migration point, but real human data remains unavailable until its external and repository privacy prerequisites are met.
- The feature does not unblock M3, M4, M5, HIL, ethics, or scientific gates.

## Revisit when

Revisit human-data import only after #73 and #83 are evidenced and a specific supported use, lawful basis, consent/rights model, storage location, retention/deletion procedure, and verification plan are documented. Revisit broader workspace architecture only after real concurrent-user, catalog, access-control or deployment requirements are established.
