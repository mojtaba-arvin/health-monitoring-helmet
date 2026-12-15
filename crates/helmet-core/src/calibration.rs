//! Exact-profile calibration eligibility checks.
//!
//! This module validates whether a versioned calibration artifact may be used
//! with one exact profile/device/driver/configuration tuple. It does not apply
//! calibration coefficients or claim measurement accuracy. The caller must
//! supply a trusted UTC clock and verify the artifact's provenance before
//! setting `provenance_verified`.

/// UTC Unix time in whole seconds.
///
/// This is wall-clock time, not the monotonic acquisition clock used by
/// `helmet_core::TimestampMicros`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct UnixTimeSeconds(pub u64);

/// Lifecycle state of a versioned calibration artifact.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CalibrationState {
    /// Candidate record; never eligible for measurement processing.
    Draft,
    /// Reviewed record whose exact binding and validity window may be checked.
    Accepted,
    /// Explicitly revoked by an authorized reviewer.
    Revoked,
    /// Replaced by a newer record for the same calibration scope.
    Superseded,
}

/// Purpose of a calibration artifact. Algorithm tuning is deliberately
/// ineligible as a substitute for physical sensor calibration.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CalibrationKind {
    /// Calibration performed as part of sensor/assembly manufacture.
    FactoryCalibration,
    /// Traceable field verification of an installed sensor.
    FieldVerification,
    /// Algorithm parameter tuning; not a sensor calibration certificate.
    AlgorithmTuning,
}

/// Immutable identity tuple to which a calibration record is bound.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CalibrationBinding<'a> {
    /// Stable hardware profile identifier.
    pub profile_id: &'a str,
    /// Exact profile revision.
    pub profile_revision: u32,
    /// SHA-256 of the canonical profile document.
    pub profile_sha256: &'a str,
    /// Stable device descriptor identifier within the profile.
    pub device_id: &'a str,
    /// Exact installed hardware revision; unknown placeholders are rejected.
    pub hardware_revision: &'a str,
    /// Exact driver catalog identifier.
    pub driver_id: &'a str,
    /// Exact driver version.
    pub driver_version: &'a str,
    /// SHA-256 of the canonical device/driver configuration.
    pub configuration_sha256: &'a str,
}

/// Minimal validated view of a calibration record.
///
/// The full artifact remains a versioned JSON document. This view contains
/// only the facts required for fail-closed eligibility checks and avoids
/// allocation or JSON parsing in the `no_std` core.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CalibrationRecordRef<'a> {
    /// Stable artifact identifier.
    pub record_id: &'a str,
    /// Revision of the calibration artifact itself.
    pub revision: u32,
    /// Purpose of this calibration artifact.
    pub kind: CalibrationKind,
    /// Review/lifecycle state from the canonical artifact.
    pub state: CalibrationState,
    /// Exact profile/device/driver/configuration binding.
    pub binding: CalibrationBinding<'a>,
    /// UTC time at which calibration was performed.
    pub performed_at: UnixTimeSeconds,
    /// First UTC second at which the record is valid.
    pub valid_from: UnixTimeSeconds,
    /// Exclusive UTC expiry boundary for this record.
    pub valid_until: UnixTimeSeconds,
    /// Exclusive expiry boundary of the instrument's own calibration record.
    /// Missing instrument traceability is not eligible.
    pub instrument_valid_until: Option<UnixTimeSeconds>,
    /// True only after the referenced instrument calibration record is verified.
    pub instrument_calibration_verified: bool,
    /// True only after the caller verifies artifact digest and provenance.
    pub provenance_verified: bool,
}

/// Reason a calibration artifact is not eligible for the requested binding.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CalibrationError {
    /// No calibration record was supplied for a required device.
    MissingRecord,
    /// Trusted UTC time is unavailable; validity cannot be established.
    ClockUnavailable,
    /// The record identifier is empty or an unknown placeholder.
    InvalidRecordId,
    /// Calibration artifact revision must be positive.
    InvalidRecordRevision,
    /// The expected or stored identity tuple is incomplete or malformed.
    InvalidBinding,
    /// Draft or rejected records are not eligible for measurement processing.
    StateNotAccepted,
    /// Algorithm-tuning records cannot satisfy physical sensor calibration.
    WrongCalibrationKind,
    /// The record was explicitly revoked.
    Revoked,
    /// The record was superseded by a newer revision.
    Superseded,
    /// Profile identifier, revision, or canonical digest differs.
    ProfileMismatch,
    /// Device descriptor identity differs.
    DeviceMismatch,
    /// Installed hardware revision differs.
    HardwareRevisionMismatch,
    /// Driver identifier or version differs.
    DriverMismatch,
    /// Canonical configuration digest differs.
    ConfigurationMismatch,
    /// Validity dates are inconsistent or extend beyond instrument calibration.
    InvalidValidityWindow,
    /// Calibration was performed after the supplied current time.
    PerformedAfterNow,
    /// The record's validity window has not started.
    NotYetValid,
    /// The calibration record has expired.
    Expired,
    /// The instrument calibration record is missing or unverified.
    InstrumentCalibrationUnverified,
    /// The instrument's own calibration validity has expired.
    InstrumentCalibrationExpired,
    /// Artifact digest/provenance has not been verified by the caller.
    MissingProvenance,
}

fn is_known_identifier(value: &str) -> bool {
    let trimmed = value.trim();
    !trimmed.is_empty()
        && trimmed == value
        && trimmed != "UNSET"
        && trimmed != "UNVERIFIED"
        && trimmed != "UNKNOWN"
        && trimmed != "UNASSIGNED"
}

fn is_sha256_hex(value: &str) -> bool {
    if value.len() != 64 {
        return false;
    }

    value.bytes().all(|byte| {
        (byte >= b'0' && byte <= b'9') || (byte >= b'a' && byte <= b'f')
    })
}

impl CalibrationBinding<'_> {
    fn is_well_formed(self) -> bool {
        is_known_identifier(self.profile_id)
            && self.profile_revision > 0
            && is_sha256_hex(self.profile_sha256)
            && is_known_identifier(self.device_id)
            && is_known_identifier(self.hardware_revision)
            && is_known_identifier(self.driver_id)
            && is_known_identifier(self.driver_version)
            && is_sha256_hex(self.configuration_sha256)
    }
}

/// Validate one accepted calibration artifact against the exact runtime
/// profile/device/driver/configuration and a trusted UTC timestamp.
///
/// A missing record, missing clock, unknown hardware revision, unverified
/// instrument calibration, stale profile hash, expired validity window, or
/// unverified provenance fails closed. This function only checks eligibility;
/// it does not apply coefficients or prove physical calibration accuracy.
pub fn validate_calibration_record(
    record: Option<CalibrationRecordRef<'_>>,
    expected: CalibrationBinding<'_>,
    now: Option<UnixTimeSeconds>,
) -> Result<(), CalibrationError> {
    let record = match record {
        Some(record) => record,
        None => return Err(CalibrationError::MissingRecord),
    };
    let now = match now {
        Some(now) => now,
        None => return Err(CalibrationError::ClockUnavailable),
    };

    if !is_known_identifier(record.record_id) {
        return Err(CalibrationError::InvalidRecordId);
    }
    if record.revision == 0 {
        return Err(CalibrationError::InvalidRecordRevision);
    }
    if !expected.is_well_formed() || !record.binding.is_well_formed() {
        return Err(CalibrationError::InvalidBinding);
    }

    match record.state {
        CalibrationState::Draft => return Err(CalibrationError::StateNotAccepted),
        CalibrationState::Accepted => {}
        CalibrationState::Revoked => return Err(CalibrationError::Revoked),
        CalibrationState::Superseded => return Err(CalibrationError::Superseded),
    }

    if record.kind == CalibrationKind::AlgorithmTuning {
        return Err(CalibrationError::WrongCalibrationKind);
    }

    if record.binding.profile_id != expected.profile_id
        || record.binding.profile_revision != expected.profile_revision
        || record.binding.profile_sha256 != expected.profile_sha256
    {
        return Err(CalibrationError::ProfileMismatch);
    }
    if record.binding.device_id != expected.device_id {
        return Err(CalibrationError::DeviceMismatch);
    }
    if record.binding.hardware_revision != expected.hardware_revision {
        return Err(CalibrationError::HardwareRevisionMismatch);
    }
    if record.binding.driver_id != expected.driver_id
        || record.binding.driver_version != expected.driver_version
    {
        return Err(CalibrationError::DriverMismatch);
    }
    if record.binding.configuration_sha256 != expected.configuration_sha256 {
        return Err(CalibrationError::ConfigurationMismatch);
    }
    if !record.provenance_verified {
        return Err(CalibrationError::MissingProvenance);
    }

    if record.valid_from.0 < record.performed_at.0
        || record.valid_until.0 <= record.valid_from.0
    {
        return Err(CalibrationError::InvalidValidityWindow);
    }

    if !record.instrument_calibration_verified {
        return Err(CalibrationError::InstrumentCalibrationUnverified);
    }
    let instrument_valid_until = match record.instrument_valid_until {
        Some(valid_until) => valid_until,
        None => return Err(CalibrationError::InstrumentCalibrationUnverified),
    };
    if record.valid_until.0 > instrument_valid_until.0 {
        return Err(CalibrationError::InvalidValidityWindow);
    }
    if record.performed_at.0 > now.0 {
        return Err(CalibrationError::PerformedAfterNow);
    }
    if now.0 < record.valid_from.0 {
        return Err(CalibrationError::NotYetValid);
    }
    if now.0 >= instrument_valid_until.0 {
        return Err(CalibrationError::InstrumentCalibrationExpired);
    }
    if now.0 >= record.valid_until.0 {
        return Err(CalibrationError::Expired);
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const PROFILE_SHA: &str =
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const CONFIG_SHA: &str =
        "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

    fn binding() -> CalibrationBinding<'static> {
        CalibrationBinding {
            profile_id: "helmet.reference",
            profile_revision: 3,
            profile_sha256: PROFILE_SHA,
            device_id: "imu-primary",
            hardware_revision: "REV-A",
            driver_id: "tdk-icm42686",
            driver_version: "0.2.0",
            configuration_sha256: CONFIG_SHA,
        }
    }

    fn record() -> CalibrationRecordRef<'static> {
        CalibrationRecordRef {
            record_id: "calibration.imu-primary.3",
            revision: 3,
            kind: CalibrationKind::FieldVerification,
            state: CalibrationState::Accepted,
            binding: binding(),
            performed_at: UnixTimeSeconds(850_000),
            valid_from: UnixTimeSeconds(900_000),
            valid_until: UnixTimeSeconds(1_100_000),
            instrument_valid_until: Some(UnixTimeSeconds(1_200_000)),
            instrument_calibration_verified: true,
            provenance_verified: true,
        }
    }

    const NOW: UnixTimeSeconds = UnixTimeSeconds(1_000_000);

    /// Accepted calibration requires an exact profile/device/driver/configuration binding.
    #[test]
    fn test_calibration_exact_binding_is_eligible() {
        assert_eq!(
            validate_calibration_record(Some(record()), binding(), Some(NOW)),
            Ok(())
        );
    }

    /// Missing records and missing trusted UTC time fail closed.
    #[test]
    fn test_calibration_missing_record_or_clock_fails_closed() {
        assert_eq!(
            validate_calibration_record(None, binding(), Some(NOW)),
            Err(CalibrationError::MissingRecord)
        );
        assert_eq!(
            validate_calibration_record(Some(record()), binding(), None),
            Err(CalibrationError::ClockUnavailable)
        );
    }

    /// Draft, revoked and superseded artifacts are never eligible.
    #[test]
    fn test_calibration_lifecycle_states_fail_closed() {
        let mut candidate = record();
        candidate.state = CalibrationState::Draft;
        assert_eq!(
            validate_calibration_record(Some(candidate), binding(), Some(NOW)),
            Err(CalibrationError::StateNotAccepted)
        );

        let mut revoked = record();
        revoked.state = CalibrationState::Revoked;
        assert_eq!(
            validate_calibration_record(Some(revoked), binding(), Some(NOW)),
            Err(CalibrationError::Revoked)
        );

        let mut superseded = record();
        superseded.state = CalibrationState::Superseded;
        assert_eq!(
            validate_calibration_record(Some(superseded), binding(), Some(NOW)),
            Err(CalibrationError::Superseded)
        );
    }

    /// Factory calibration and field verification are both physical calibration kinds.
    #[test]
    fn test_factory_calibration_is_eligible_with_verified_instrument() {
        let mut factory = record();
        factory.kind = CalibrationKind::FactoryCalibration;
        assert_eq!(
            validate_calibration_record(Some(factory), binding(), Some(NOW)),
            Ok(())
        );
    }

    /// Algorithm tuning is never accepted as a physical sensor calibration.
    #[test]
    fn test_algorithm_tuning_cannot_be_used_as_sensor_calibration() {
        let mut tuning = record();
        tuning.kind = CalibrationKind::AlgorithmTuning;
        assert_eq!(
            validate_calibration_record(Some(tuning), binding(), Some(NOW)),
            Err(CalibrationError::WrongCalibrationKind)
        );
    }

    /// Every immutable identity component is checked independently.
    #[test]
    fn test_calibration_binding_mismatches_are_rejected() {
        let mut expected = binding();
        expected.profile_revision = 4;
        assert_eq!(
            validate_calibration_record(Some(record()), expected, Some(NOW)),
            Err(CalibrationError::ProfileMismatch)
        );

        let mut expected = binding();
        expected.device_id = "ppg-front";
        assert_eq!(
            validate_calibration_record(Some(record()), expected, Some(NOW)),
            Err(CalibrationError::DeviceMismatch)
        );

        let mut expected = binding();
        expected.hardware_revision = "REV-B";
        assert_eq!(
            validate_calibration_record(Some(record()), expected, Some(NOW)),
            Err(CalibrationError::HardwareRevisionMismatch)
        );

        let mut expected = binding();
        expected.driver_version = "0.3.0";
        assert_eq!(
            validate_calibration_record(Some(record()), expected, Some(NOW)),
            Err(CalibrationError::DriverMismatch)
        );

        let mut expected = binding();
        expected.configuration_sha256 = PROFILE_SHA;
        assert_eq!(
            validate_calibration_record(Some(record()), expected, Some(NOW)),
            Err(CalibrationError::ConfigurationMismatch)
        );
    }

    /// Artifact revisions must be positive and stable identifiers must be present.
    #[test]
    fn test_calibration_record_identity_is_required() {
        let mut invalid_revision = record();
        invalid_revision.revision = 0;
        assert_eq!(
            validate_calibration_record(Some(invalid_revision), binding(), Some(NOW)),
            Err(CalibrationError::InvalidRecordRevision)
        );

        let mut invalid_id = record();
        invalid_id.record_id = "";
        assert_eq!(
            validate_calibration_record(Some(invalid_id), binding(), Some(NOW)),
            Err(CalibrationError::InvalidRecordId)
        );
    }

    /// Unknown revisions and malformed hashes cannot be accepted as exact bindings.
    #[test]
    fn test_calibration_unknown_revision_and_malformed_digest_are_rejected() {
        let mut expected = binding();
        expected.hardware_revision = "UNVERIFIED";
        assert_eq!(
            validate_calibration_record(Some(record()), expected, Some(NOW)),
            Err(CalibrationError::InvalidBinding)
        );

        let mut expected = binding();
        expected.profile_sha256 = "not-a-sha256";
        assert_eq!(
            validate_calibration_record(Some(record()), expected, Some(NOW)),
            Err(CalibrationError::InvalidBinding)
        );

        let mut expected = binding();
        expected.hardware_revision = "UNASSIGNED";
        assert_eq!(
            validate_calibration_record(Some(record()), expected, Some(NOW)),
            Err(CalibrationError::InvalidBinding)
        );

        let mut expected = binding();
        expected.hardware_revision = "   ";
        assert_eq!(
            validate_calibration_record(Some(record()), expected, Some(NOW)),
            Err(CalibrationError::InvalidBinding)
        );
    }

    /// Instrument traceability and verified provenance are mandatory.
    #[test]
    fn test_calibration_instrument_and_provenance_are_required() {
        let mut missing_instrument = record();
        missing_instrument.instrument_valid_until = None;
        missing_instrument.instrument_calibration_verified = false;
        assert_eq!(
            validate_calibration_record(Some(missing_instrument), binding(), Some(NOW)),
            Err(CalibrationError::InstrumentCalibrationUnverified)
        );

        let mut unverified_provenance = record();
        unverified_provenance.provenance_verified = false;
        assert_eq!(
            validate_calibration_record(Some(unverified_provenance), binding(), Some(NOW)),
            Err(CalibrationError::MissingProvenance)
        );
    }

    /// Validity windows are bounded by performance time and instrument calibration.
    #[test]
    fn test_calibration_validity_and_expiry_are_checked() {
        let mut invalid_window = record();
        invalid_window.valid_from = UnixTimeSeconds(800_000);
        assert_eq!(
            validate_calibration_record(Some(invalid_window), binding(), Some(NOW)),
            Err(CalibrationError::InvalidValidityWindow)
        );

        let mut not_yet_valid = record();
        not_yet_valid.valid_from = UnixTimeSeconds(1_050_000);
        assert_eq!(
            validate_calibration_record(Some(not_yet_valid), binding(), Some(NOW)),
            Err(CalibrationError::NotYetValid)
        );

        let mut extends_beyond_instrument = record();
        extends_beyond_instrument.valid_until = UnixTimeSeconds(1_300_000);
        assert_eq!(
            validate_calibration_record(
                Some(extends_beyond_instrument),
                binding(),
                Some(NOW)
            ),
            Err(CalibrationError::InvalidValidityWindow)
        );

        let mut expired = record();
        expired.valid_until = UnixTimeSeconds(999_999);
        assert_eq!(
            validate_calibration_record(Some(expired), binding(), Some(NOW)),
            Err(CalibrationError::Expired)
        );

        let mut instrument_expired = record();
        instrument_expired.instrument_valid_until = Some(UnixTimeSeconds(999_999));
        instrument_expired.valid_until = UnixTimeSeconds(999_999);
        assert_eq!(
            validate_calibration_record(Some(instrument_expired), binding(), Some(NOW)),
            Err(CalibrationError::InstrumentCalibrationExpired)
        );

        let mut record_after_now = record();
        record_after_now.performed_at = UnixTimeSeconds(1_050_000);
        record_after_now.valid_from = UnixTimeSeconds(1_060_000);
        assert_eq!(
            validate_calibration_record(Some(record_after_now), binding(), Some(NOW)),
            Err(CalibrationError::PerformedAfterNow)
        );
    }
}
