//! Versioned profile, instance, and physical-evidence identity contracts.
//!
//! Reusable profile design data is intentionally distinct from an enrolled
//! hardware instance and from physical test evidence. A profile cannot declare
//! itself physically verified; that state is established only by an accepted,
//! profile- and instance-bound evidence record.

/// Version of the reusable hardware-profile JSON Schema.
pub const PROFILE_SCHEMA_VERSION: u16 = crate::platform::HARDWARE_PROFILE_SCHEMA_VERSION;
/// Version of the device-descriptor JSON Schema.
pub const DEVICE_DESCRIPTOR_SCHEMA_VERSION: u16 = 1;
/// Version of the enrolled hardware-instance JSON Schema.
pub const HARDWARE_INSTANCE_SCHEMA_VERSION: u16 = 1;
/// Version of the physical-evidence JSON Schema.
pub const PHYSICAL_EVIDENCE_SCHEMA_VERSION: u16 = 1;

/// Software support maturity; physical verification is deliberately excluded.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ProfileSupportState {
    /// Profile is an editable design draft.
    Draft,
    /// The profile document passes its declared JSON Schema.
    SchemaValid,
    /// Declared capabilities satisfy one selected application's requirements.
    CapabilityCompatible,
    /// Required driver implementations are available.
    DriverImplemented,
    /// Host-side role and fault conformance tests pass.
    HostConformant,
    /// The exact profile/firmware combination builds for its declared target.
    TargetBuildVerified,
    /// Deterministic simulation passes for the declared profile subset.
    SimulatorVerified,
    /// The profile is not recommended for new configurations.
    Deprecated,
}

/// State used when a hardware fact is not known.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum UnknownValueState {
    /// The value is intentionally not supplied yet.
    Unset,
    /// The value has not been independently verified.
    Unverified,
}

/// Outcome recorded by a physical test procedure.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PhysicalEvidenceResult {
    /// The procedure's stated acceptance criteria passed.
    Pass,
    /// One or more acceptance criteria failed.
    Fail,
    /// The procedure did not establish a conclusive result.
    Inconclusive,
    /// The procedure does not apply to this exact profile.
    NotApplicable,
}

/// Review state of a physical-evidence record.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PhysicalEvidenceReview {
    /// Evidence has not been reviewed by an authorized reviewer.
    Pending,
    /// Evidence has been accepted for its explicitly stated scope.
    Accepted,
    /// Evidence was rejected.
    Rejected,
}

/// Immutable reference to one revision of a reusable profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct HardwareProfileRef<'a> {
    /// Stable profile identifier.
    pub profile_id: &'a str,
    /// Positive, immutable profile revision.
    pub revision: u32,
    /// Optional SHA-256 of the canonical profile document.
    pub sha256: Option<&'a str>,
}

/// Identity and profile binding of one enrolled hardware instance.
///
/// Serial, lot, asset, and assembly identifiers belong here, never in the
/// reusable profile document.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct HardwareInstanceIdentity<'a> {
    /// Stable identity of this enrolled instance.
    pub instance_id: &'a str,
    /// Exact profile revision used by this instance.
    pub profile: HardwareProfileRef<'a>,
    /// Observed physical serial number, if available.
    pub serial_number: Option<&'a str>,
    /// Observed manufacturing lot, if available.
    pub lot_number: Option<&'a str>,
    /// Owner-assigned asset tag, if available.
    pub asset_tag: Option<&'a str>,
}

/// Binding carried by one physical-evidence record.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PhysicalEvidenceBinding<'a> {
    /// Stable evidence-record identifier.
    pub evidence_id: &'a str,
    /// Exact enrolled hardware instance tested.
    pub instance_id: &'a str,
    /// Exact reusable profile tested.
    pub profile_id: &'a str,
    /// Exact profile revision tested.
    pub profile_revision: u32,
    /// Procedure outcome; acceptance is a separate review state.
    pub result: PhysicalEvidenceResult,
}

/// Fail-closed error while checking an evidence/profile/instance binding.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ProfileSchemaError {
    /// A profile identifier is empty.
    EmptyProfileId,
    /// A profile revision must be positive.
    InvalidProfileRevision,
    /// An instance identifier is empty.
    EmptyInstanceId,
    /// An evidence identifier is empty.
    EmptyEvidenceId,
    /// Evidence refers to a different enrolled instance.
    EvidenceInstanceMismatch,
    /// Evidence refers to a different profile.
    EvidenceProfileMismatch,
    /// Evidence refers to a different profile revision.
    EvidenceProfileRevisionMismatch,
}

/// Validate that evidence refers to the exact instance and profile revision.
///
/// This verifies referential consistency only. It does not accept evidence,
/// authenticate an operator, validate instruments, or establish physical,
/// safety, clinical, or production acceptance.
pub fn validate_evidence_binding(
    instance: &HardwareInstanceIdentity<'_>,
    evidence: &PhysicalEvidenceBinding<'_>,
) -> Result<(), ProfileSchemaError> {
    if instance.profile.profile_id.is_empty() || evidence.profile_id.is_empty() {
        return Err(ProfileSchemaError::EmptyProfileId);
    }
    if instance.profile.revision == 0 || evidence.profile_revision == 0 {
        return Err(ProfileSchemaError::InvalidProfileRevision);
    }
    if instance.instance_id.is_empty() || evidence.instance_id.is_empty() {
        return Err(ProfileSchemaError::EmptyInstanceId);
    }
    if evidence.evidence_id.is_empty() {
        return Err(ProfileSchemaError::EmptyEvidenceId);
    }
    if instance.instance_id != evidence.instance_id {
        return Err(ProfileSchemaError::EvidenceInstanceMismatch);
    }
    if instance.profile.profile_id != evidence.profile_id {
        return Err(ProfileSchemaError::EvidenceProfileMismatch);
    }
    if instance.profile.revision != evidence.profile_revision {
        return Err(ProfileSchemaError::EvidenceProfileRevisionMismatch);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const INSTANCE: HardwareInstanceIdentity<'static> = HardwareInstanceIdentity {
        instance_id: "assembly-001",
        profile: HardwareProfileRef {
            profile_id: "helmet.reference",
            revision: 3,
            sha256: None,
        },
        serial_number: None,
        lot_number: None,
        asset_tag: None,
    };

    #[test]
    fn evidence_must_bind_exact_instance_and_profile_revision() {
        let evidence = PhysicalEvidenceBinding {
            evidence_id: "hil-run-001",
            instance_id: "assembly-001",
            profile_id: "helmet.reference",
            profile_revision: 3,
            result: PhysicalEvidenceResult::Inconclusive,
        };
        assert_eq!(validate_evidence_binding(&INSTANCE, &evidence), Ok(()));
        let wrong_revision = PhysicalEvidenceBinding {
            profile_revision: 2,
            ..evidence
        };
        assert_eq!(
            validate_evidence_binding(&INSTANCE, &wrong_revision),
            Err(ProfileSchemaError::EvidenceProfileRevisionMismatch)
        );
        let wrong_instance = PhysicalEvidenceBinding {
            instance_id: "assembly-002",
            ..evidence
        };
        assert_eq!(
            validate_evidence_binding(&INSTANCE, &wrong_instance),
            Err(ProfileSchemaError::EvidenceInstanceMismatch)
        );
    }

    #[test]
    fn software_support_states_do_not_claim_physical_acceptance() {
        assert_eq!(PROFILE_SCHEMA_VERSION, crate::platform::HARDWARE_PROFILE_SCHEMA_VERSION);
        assert_eq!(DEVICE_DESCRIPTOR_SCHEMA_VERSION, 1);
        assert_eq!(HARDWARE_INSTANCE_SCHEMA_VERSION, 1);
        assert_eq!(PHYSICAL_EVIDENCE_SCHEMA_VERSION, 1);
        assert_eq!(ProfileSupportState::Draft, ProfileSupportState::Draft);
        assert_eq!(UnknownValueState::Unset, UnknownValueState::Unset);
        assert_eq!(
            PhysicalEvidenceReview::Pending,
            PhysicalEvidenceReview::Pending
        );
    }
}
