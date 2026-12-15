# Calibration record lifecycle

Calibration is a versioned evidence artifact, not a mutable field on a sensor descriptor. A profile may reference a calibration record, but the record remains independently reviewable, revocable and replaceable.

Schema: [`calibration-record.schema.json`](../../schemas/calibration-record.schema.json)  
Core eligibility contract: [`helmet_core::calibration`](../../crates/helmet-core/src/calibration.rs)

## Calibration kinds

| Kind | Purpose | Eligible as sensor calibration? | Instrument traceability |
|---|---|---:|---|
| `FACTORY_CALIBRATION` | Manufacturer or assembly-level calibration | Yes, after acceptance | Required |
| `FIELD_VERIFICATION` | Traceable verification of an installed device | Yes, after acceptance | Required |
| `ALGORITHM_TUNING` | Algorithm/model parameter tuning against a named dataset | **No** | Not applicable; algorithm and dataset digests are required |

An accepted algorithm-tuning record is not a calibration certificate. The core validator returns `WrongCalibrationKind` if an algorithm-tuning record is presented as a sensor calibration.

## Lifecycle

- `DRAFT`: candidate artifact. Unknown hardware, instrument, procedure, dates, coefficients and uncertainty may be represented explicitly. It is never eligible for measurement processing.
- `ACCEPTED`: independently reviewed artifact with an exact binding, complete provenance, a valid time window and the evidence required by its calibration kind.
- `REVOKED`: previously accepted artifact withdrawn with `revoked_at`, `revoked_by` and a reason. It is never eligible.
- `SUPERSEDED`: previously accepted artifact replaced by the exact `superseded_by` record. It is never eligible.

Expiry is derived from the record's validity window and the instrument's own calibration expiry. It is not a persisted lifecycle state. At the exclusive `valid_until` boundary the record is expired.

## Exact binding

Every record is bound to all of the following:

1. `profile_id`, profile revision and SHA-256 of the canonical profile document.
2. `device_id`, vendor, model and the inspected hardware revision.
3. Exact driver catalog ID and driver version.
4. SHA-256 of the canonical device/driver configuration.
5. The calibration procedure ID, revision and digest.

A profile revision, device revision, driver version or configuration change invalidates the old binding. Create and review a new record; do not silently carry calibration forward.

The profile's `calibration.references` entry resolves the record by `calibration_id`, `device_id` and record revision. The registry/adapter must resolve that reference to the canonical artifact and verify its digest before constructing the core view.

## Evidence required for physical calibration

For `FACTORY_CALIBRATION` and `FIELD_VERIFICATION`, an accepted record requires:

- A named operator (`operator_id`) and a distinct independent reviewer.
- Procedure identity, revision and SHA-256.
- Instrument identity, its calibration-record ID, calibration-record SHA-256 and instrument-calibration validity end.
- UTC `performed_at`, `valid_from` and `valid_until`.
- One or more fixed-point coefficients with explicit units.
- Uncertainty, unit and coverage factor.
- Raw measurement range, unit and resolution.
- Environmental context recorded, or an explicit `NOT_APPLICABLE` reason.
- Complete provenance sources and no unresolved `unknowns`.

The validity interval must start no earlier than the calibration procedure's completion, have a positive duration, and end no later than the instrument's own calibration validity. A missing or expired instrument record fails closed.

## Numeric representation

Coefficients and uncertainty use fixed-point values rather than binary floating-point JSON numbers:

`actual_value = value_scaled × 10^scale10`

For example, `value_scaled=1000000` and `scale10=-6` is a synthetic representation of 1.0. It is a format illustration only, not a calibration result.

Units are mandatory. The uncertainty's `coverage_factor_milli` is an integer representation of the coverage factor (for example, 2000 represents 2.000). Raw ranges use integer counts and an explicit resolution. No coefficient or uncertainty may be inferred from a datasheet or invented to make a record appear accepted.

## Algorithm tuning

An `ALGORITHM_TUNING` record identifies:

- Algorithm ID, version and source digest.
- Dataset ID, revision and digest.
- Procedure, operator, reviewer, fixed-point parameter values, uncertainty and provenance.

It has no calibrated instrument or physical raw-range claim. It is useful for algorithm reproducibility, but it cannot satisfy the sensor-calibration gate and cannot be substituted for `FACTORY_CALIBRATION` or `FIELD_VERIFICATION`.

## Runtime eligibility

`validate_calibration_record` receives:

- A resolved record view.
- The exact expected profile/device/driver/configuration binding.
- A trusted UTC clock value.

It rejects missing records or clocks, unknown identity placeholders, malformed digests, mismatched revisions, non-accepted lifecycle states, unverified artifact provenance, unverified/expired instrument calibration, invalid time ordering and expired records. The adapter may set `provenance_verified` and `instrument_calibration_verified` only after verifying the referenced artifact and instrument-record digests.

This artifact does not establish physical calibration. This core contract checks eligibility only. It does not parse JSON, apply coefficients, estimate measurement accuracy or establish physical calibration. The artifact and its repository fixtures do not establish physical calibration; only independently reviewed, traceable evidence from the identified physical device and calibrated instruments can do so. The caller must fail closed if a trusted UTC clock or provenance verifier is unavailable.

## Privacy and evidence boundary

Calibration records contain hardware/configuration and metrology provenance, not participant data. Raw PPG/IMU streams, patient identifiers and clinical conclusions do not belong in this artifact. The schema rejects unmodeled properties.

Repository fixtures are synthetic and test schema behavior only. They are not physical calibration certificates, laboratory evidence, HIL results, or evidence that a sensor meets an accuracy specification.
