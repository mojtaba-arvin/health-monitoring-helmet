//! Evidence-gated, two-layer fall-candidate confirmation contract.
//!
//! The edge detector emits only a candidate. This module models the bounded
//! server-side policy step that may promote that candidate to ConfirmedByPolicy
//! after fresh, independently configured corroboration. A policy-confirmed
//! software event is not a validated real-world fall, medical diagnosis,
//! emergency determination, or authorization to dispatch.
//!
//! All thresholds are explicit policy inputs. This module adds no impact
//! threshold, probability model, clinical rule, network I/O, or allocation.

use crate::imu::fall_candidate::{CandidateWindow, FallCandidateObservation, FallCandidateState};
use crate::imu::motion::{MotionFeatures, MotionQuality, MotionStatus};

/// Maximum number of independent corroboration sources in one policy.
pub const MAX_CORROBORATION_SOURCES: usize = 4;

/// Stable identity for one edge-generated candidate window.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FallCandidateId {
    /// Profile identity that produced the candidate.
    pub profile_id: u32,
    /// Immutable profile revision.
    pub profile_revision: u32,
    /// Driver identity that produced the candidate.
    pub driver_id: u32,
    /// Driver implementation revision.
    pub driver_version: u32,
    /// Acquisition configuration identity.
    pub configuration_id: u32,
    /// First source sequence in the candidate window.
    pub start_sequence: u64,
    /// Last source sequence in the candidate window.
    pub end_sequence: u64,
    /// First source timestamp in microseconds.
    pub start_timestamp_us: u64,
    /// Last source timestamp in microseconds.
    pub end_timestamp_us: u64,
}

/// A validated edge-side candidate, retaining its original motion evidence.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FallCandidateEvent {
    id: FallCandidateId,
    window: CandidateWindow,
    motion: MotionFeatures,
    candidate_policy_version: u16,
    common_timestamp_us: u64,
    clock_domain_id: u32,
}

impl FallCandidateEvent {
    /// Build an event only from an emitted, usable candidate observation.
    ///
    /// The original raw sample, feature quality, quantization uncertainty,
    /// algorithm version, profile, driver, and calibration reference remain
    /// available through motion().
    pub fn from_observation(
        observation: FallCandidateObservation,
        candidate_policy_version: u16,
        common_timestamp_us: u64,
        clock_domain_id: u32,
    ) -> Result<Self, FallCandidateError> {
        if candidate_policy_version == 0 {
            return Err(FallCandidateError::UnsetPolicyVersion);
        }
        if observation.state != FallCandidateState::Candidate || !observation.candidate_event {
            return Err(FallCandidateError::NotEmittedCandidate);
        }
        if clock_domain_id == 0 {
            return Err(FallCandidateError::InvalidClockDomain);
        }

        let window = observation
            .candidate_window
            .ok_or(FallCandidateError::MissingWindow)?;
        let motion = observation.motion;
        if window.sample_count == 0
            || window.start_sequence > window.end_sequence
            || window.start_timestamp_us > window.end_timestamp_us
            || window.end_sequence != motion.raw.cursor.sequence.0
            || window.end_timestamp_us != motion.raw.cursor.timestamp.0
        {
            return Err(FallCandidateError::InvalidWindow);
        }
        if motion.status != MotionStatus::Valid
            || motion.quality != MotionQuality::Valid
            || motion.uncertainty.is_none()
        {
            return Err(FallCandidateError::InvalidMotionQuality);
        }
        if motion.provenance.algorithm_version == 0
            || motion.provenance.configuration_id == 0
            || motion.provenance.configuration_id != motion.raw.configuration_id
            || !motion.provenance.source.is_valid()
            || !motion.raw.status.is_usable()
        {
            return Err(FallCandidateError::InvalidProvenance);
        }

        let source = motion.provenance.source;
        let id = FallCandidateId {
            profile_id: source.profile_id,
            profile_revision: source.profile_revision,
            driver_id: source.driver_id,
            driver_version: source.driver_version,
            configuration_id: motion.provenance.configuration_id,
            start_sequence: window.start_sequence,
            end_sequence: window.end_sequence,
            start_timestamp_us: window.start_timestamp_us,
            end_timestamp_us: window.end_timestamp_us,
        };

        Ok(Self {
            id,
            window,
            motion,
            candidate_policy_version,
            common_timestamp_us,
            clock_domain_id,
        })
    }

    /// Stable source-window identity.
    pub const fn id(&self) -> FallCandidateId {
        self.id
    }

    /// Exact candidate window.
    pub const fn window(&self) -> CandidateWindow {
        self.window
    }

    /// Original motion record, including raw input and provenance.
    pub const fn motion(&self) -> MotionFeatures {
        self.motion
    }

    /// Version of the edge-side candidate policy.
    pub const fn candidate_policy_version(&self) -> u16 {
        self.candidate_policy_version
    }

    /// Candidate event time converted by acquisition into the declared common clock.
    pub const fn common_timestamp_us(&self) -> u64 {
        self.common_timestamp_us
    }

    /// Common clock-domain identifier used for candidate/evidence alignment.
    pub const fn clock_domain_id(&self) -> u32 {
        self.clock_domain_id
    }
}

/// Candidate construction failures; none can be interpreted as a fall.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallCandidateError {
    /// Candidate policy version must be explicit and nonzero.
    UnsetPolicyVersion,
    /// Candidate time must be mapped into a nonzero common clock domain.
    InvalidClockDomain,
    /// The source observation did not emit a candidate event.
    NotEmittedCandidate,
    /// The candidate event did not retain a source window.
    MissingWindow,
    /// Window bounds do not match the candidate's final raw observation.
    InvalidWindow,
    /// Motion status, quality, or uncertainty is not usable.
    InvalidMotionQuality,
    /// Algorithm, configuration, raw-input, or source provenance is incomplete.
    InvalidProvenance,
}

/// Namespace for an independently configured corroboration source.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CorroborationSourceKind {
    /// A separately configured sensor or signal source.
    IndependentSensor,
    /// An authorized review workflow; no personal identity is stored here.
    AuthorizedReview,
}

/// Stable, non-personal identity of a configured corroboration source.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CorroborationSource {
    /// Source namespace.
    pub kind: CorroborationSourceKind,
    /// Stable nonzero source identifier within the namespace.
    pub id: u32,
}

/// Quality state for one corroboration record.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CorroborationQuality {
    /// The source explicitly marked this evidence usable.
    Qualified,
    /// The source was unavailable or did not produce evidence.
    Unavailable,
    /// The source record failed its own validation.
    Invalid,
}

/// One corroboration record bound to an exact candidate and policy version.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CorroborationEvidence {
    /// Exact edge candidate this evidence refers to.
    pub candidate_id: FallCandidateId,
    /// Independently configured source identity.
    pub source: CorroborationSource,
    /// Source timestamp in the same explicitly mapped time domain as the candidate.
    pub observed_at_us: u64,
    /// Source quality for this record.
    pub quality: CorroborationQuality,
    /// Confirmation policy version used to produce this evidence.
    pub confirmation_policy_version: u16,
    /// Common clock-domain identifier for observed_at_us.
    pub clock_domain_id: u32,
}

/// Explicit server-side confirmation policy; no defaults or impact thresholds.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FallConfirmationPolicy {
    /// Common clock domain used by the trusted server time and all evidence.
    pub clock_domain_id: u32,
    /// Required edge-side candidate policy version.
    pub candidate_policy_version: u16,
    /// Version of this independent corroboration policy.
    pub confirmation_policy_version: u16,
    /// Maximum age of a candidate when evaluated, in microseconds.
    pub maximum_candidate_age_us: u64,
    /// Maximum age of each corroboration record, in microseconds.
    pub maximum_evidence_age_us: u64,
    /// Maximum absolute time skew from the candidate window end, in microseconds.
    pub maximum_evidence_skew_us: u64,
    /// Number of distinct configured sources required for policy confirmation.
    pub required_independent_sources: u8,
    /// Explicit allowlist of corroboration sources.
    pub configured_sources: [Option<CorroborationSource>; MAX_CORROBORATION_SOURCES],
    /// Number of populated entries at the start of configured_sources.
    pub configured_source_count: u8,
}

impl FallConfirmationPolicy {
    /// Validate every required policy value and source entry.
    pub fn validate(self) -> Result<(), FallConfirmationPolicyError> {
        if self.clock_domain_id == 0 {
            return Err(FallConfirmationPolicyError::InvalidClockDomain);
        }
        if self.candidate_policy_version == 0 || self.confirmation_policy_version == 0 {
            return Err(FallConfirmationPolicyError::UnsetPolicyVersion);
        }
        if self.maximum_candidate_age_us == 0
            || self.maximum_evidence_age_us == 0
            || self.maximum_evidence_skew_us == 0
        {
            return Err(FallConfirmationPolicyError::UnsetTimeLimit);
        }

        let count = self.configured_source_count as usize;
        if count == 0 || count > MAX_CORROBORATION_SOURCES {
            return Err(FallConfirmationPolicyError::InvalidSourceCount);
        }
        if self.required_independent_sources == 0
            || self.required_independent_sources as usize > count
        {
            return Err(FallConfirmationPolicyError::InvalidRequiredSourceCount);
        }

        let mut index = 0;
        while index < MAX_CORROBORATION_SOURCES {
            if index < count {
                let source = match self.configured_sources[index] {
                    Some(source) => source,
                    None => return Err(FallConfirmationPolicyError::MissingConfiguredSource),
                };
                if source.id == 0 {
                    return Err(FallConfirmationPolicyError::InvalidConfiguredSource);
                }
                let mut previous = 0;
                while previous < index {
                    if self.configured_sources[previous] == Some(source) {
                        return Err(FallConfirmationPolicyError::DuplicateConfiguredSource);
                    }
                    previous += 1;
                }
            } else if self.configured_sources[index].is_some() {
                return Err(FallConfirmationPolicyError::UnexpectedConfiguredSource);
            }
            index += 1;
        }
        Ok(())
    }

    fn allows(self, candidate: CorroborationSource) -> bool {
        let mut index = 0;
        while index < self.configured_source_count as usize {
            if self.configured_sources[index] == Some(candidate) {
                return true;
            }
            index += 1;
        }
        false
    }
}

/// Invalid or incomplete confirmation policy.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallConfirmationPolicyError {
    /// Common clock-domain identity must be explicit and nonzero.
    InvalidClockDomain,
    /// Both candidate and confirmation policy versions are required.
    UnsetPolicyVersion,
    /// All candidate/evidence age and skew bounds must be explicit and nonzero.
    UnsetTimeLimit,
    /// The configured source count must be between one and the fixed maximum.
    InvalidSourceCount,
    /// Required independent sources must be nonzero and no greater than the allowlist.
    InvalidRequiredSourceCount,
    /// Every configured source slot must be populated.
    MissingConfiguredSource,
    /// A configured source identifier must be nonzero.
    InvalidConfiguredSource,
    /// The allowlist must not contain duplicate source identities.
    DuplicateConfiguredSource,
    /// Slots after the declared source count must be empty.
    UnexpectedConfiguredSource,
}

/// Server-side outcome. ConfirmedByPolicy is not a validated physical fall.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallConfirmationState {
    /// Candidate is retained for review; corroboration is absent or insufficient.
    CandidateNeedsReview,
    /// The configured policy's independent corroboration requirement was met.
    ConfirmedByPolicy,
}

/// Why the candidate remains at the review state.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallConfirmationReason {
    /// Candidate timestamp is later than the trusted evaluation time.
    CandidateFromFuture,
    /// Candidate exceeded the configured maximum age.
    CandidateStale,
    /// Candidate policy version does not match the configured policy.
    CandidatePolicyVersionMismatch,
    /// Candidate and server policy use different clock domains.
    ClockDomainMismatch,
    /// Not enough distinct, fresh, configured sources qualified.
    InsufficientCorroboration,
}

/// Complete auditable result, retaining the original candidate and accepted sources.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FallConfirmationResult {
    /// Original edge candidate, raw motion sample, window and provenance.
    pub candidate: FallCandidateEvent,
    /// Candidate or policy-confirmed software state.
    pub state: FallConfirmationState,
    /// Confirmation policy version used for this evaluation.
    pub confirmation_policy_version: u16,
    /// Distinct accepted corroboration sources.
    pub accepted_sources: [Option<CorroborationSource>; MAX_CORROBORATION_SOURCES],
    /// Number of distinct accepted corroboration sources.
    pub accepted_source_count: u8,
    /// Number of supplied records rejected by the policy.
    pub rejected_evidence_count: u8,
    /// Present while the result remains at candidate/review state.
    pub reason: Option<FallConfirmationReason>,
}

/// Evaluation errors. Invalid evidence is rejected, never promoted.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallConfirmationError {
    /// The supplied policy did not pass validation.
    InvalidPolicy(FallConfirmationPolicyError),
    /// Evidence count exceeded the fixed bounded processing capacity.
    TooManyEvidenceRecords,
}

/// Evaluate a candidate using only fresh, distinct, allowlisted corroboration.
///
/// The caller supplies now_us from the server's trusted clock domain. The
/// function is deterministic, bounded, allocation-free, and performs no
/// dispatch or network operation.
pub fn evaluate_fall_confirmation(
    policy: FallConfirmationPolicy,
    candidate: FallCandidateEvent,
    now_us: u64,
    evidence: &[CorroborationEvidence],
) -> Result<FallConfirmationResult, FallConfirmationError> {
    policy
        .validate()
        .map_err(FallConfirmationError::InvalidPolicy)?;
    if evidence.len() > MAX_CORROBORATION_SOURCES {
        return Err(FallConfirmationError::TooManyEvidenceRecords);
    }

    let candidate_time_us = candidate.common_timestamp_us;
    let early_reason = if candidate.clock_domain_id != policy.clock_domain_id {
        Some(FallConfirmationReason::ClockDomainMismatch)
    } else if candidate.candidate_policy_version != policy.candidate_policy_version {
        Some(FallConfirmationReason::CandidatePolicyVersionMismatch)
    } else if now_us < candidate_time_us {
        Some(FallConfirmationReason::CandidateFromFuture)
    } else if now_us - candidate_time_us > policy.maximum_candidate_age_us {
        Some(FallConfirmationReason::CandidateStale)
    } else {
        None
    };

    let mut accepted_sources = [None; MAX_CORROBORATION_SOURCES];
    let mut accepted_source_count = 0u8;
    let mut rejected_evidence_count = 0u8;

    if early_reason.is_none() {
        for record in evidence {
            let valid = record.candidate_id == candidate.id
                && record.source.id != 0
                && policy.allows(record.source)
                && record.quality == CorroborationQuality::Qualified
                && record.confirmation_policy_version == policy.confirmation_policy_version
                && record.clock_domain_id == policy.clock_domain_id
                && record.observed_at_us <= now_us
                && now_us - record.observed_at_us <= policy.maximum_evidence_age_us
                && record.observed_at_us.abs_diff(candidate_time_us)
                    <= policy.maximum_evidence_skew_us;

            if !valid {
                rejected_evidence_count = rejected_evidence_count.saturating_add(1);
                continue;
            }

            let mut duplicate = false;
            let mut index = 0;
            while index < accepted_source_count as usize {
                if accepted_sources[index] == Some(record.source) {
                    duplicate = true;
                    break;
                }
                index += 1;
            }
            if duplicate {
                rejected_evidence_count = rejected_evidence_count.saturating_add(1);
                continue;
            }

            accepted_sources[accepted_source_count as usize] = Some(record.source);
            accepted_source_count += 1;
        }
    } else {
        rejected_evidence_count = evidence.len().min(u8::MAX as usize) as u8;
    }

    let reason = early_reason.or_else(|| {
        if accepted_source_count < policy.required_independent_sources {
            Some(FallConfirmationReason::InsufficientCorroboration)
        } else {
            None
        }
    });
    let state = if reason.is_none() {
        FallConfirmationState::ConfirmedByPolicy
    } else {
        FallConfirmationState::CandidateNeedsReview
    };

    Ok(FallConfirmationResult {
        candidate,
        state,
        confirmation_policy_version: policy.confirmation_policy_version,
        accepted_sources,
        accepted_source_count,
        rejected_evidence_count,
        reason,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::imu::motion::{
        MotionConfidence, MotionProvenance, MotionSourceMetadata, MotionUncertainty, RawImuSample,
    };
    use crate::{InputStatus, SampleCursor, SequenceNumber, TimestampMicros};

    const SOURCE_A: CorroborationSource = CorroborationSource {
        kind: CorroborationSourceKind::IndependentSensor,
        id: 21,
    };
    const SOURCE_B: CorroborationSource = CorroborationSource {
        kind: CorroborationSourceKind::AuthorizedReview,
        id: 22,
    };

    fn source_metadata() -> MotionSourceMetadata {
        MotionSourceMetadata {
            profile_id: 7,
            profile_revision: 3,
            driver_id: 11,
            driver_version: 2,
            calibration_id: Some(5),
        }
    }

    fn candidate_observation() -> FallCandidateObservation {
        let source = source_metadata();
        let raw = RawImuSample {
            cursor: SampleCursor {
                timestamp: TimestampMicros(2_000),
                sequence: SequenceNumber(4),
            },
            status: InputStatus::Valid,
            acceleration_counts: [12, 0, 0],
            angular_rate_counts: [1, 0, 0],
            configuration_id: 9,
            source,
        };
        let motion = MotionFeatures {
            raw,
            provenance: MotionProvenance {
                algorithm_version: 4,
                configuration_id: 9,
                source,
            },
            status: MotionStatus::Valid,
            quality: MotionQuality::Valid,
            confidence: MotionConfidence::Unassessed,
            uncertainty: Some(MotionUncertainty {
                acceleration_lsb_micro_m_s2: 100,
                angular_rate_lsb_micro_rad_s: 200,
            }),
            acceleration_direction: None,
            rejection_reason: None,
            acceleration_micro_m_s2: Some([1_200, 0, 0]),
            angular_rate_micro_rad_s: Some([200, 0, 0]),
            angular_rate_l1_micro_rad_s: Some(200),
            acceleration_delta_l1_micro_m_s2: Some(600),
        };
        FallCandidateObservation {
            motion,
            state: FallCandidateState::Candidate,
            candidate_event: true,
            candidate_window: Some(CandidateWindow {
                start_sequence: 3,
                end_sequence: 4,
                start_timestamp_us: 1_000,
                end_timestamp_us: 2_000,
                sample_count: 2,
            }),
        }
    }

    fn candidate() -> FallCandidateEvent {
        FallCandidateEvent::from_observation(candidate_observation(), 3, 12_000, 7).unwrap()
    }

    fn policy() -> FallConfirmationPolicy {
        FallConfirmationPolicy {
            clock_domain_id: 7,
            candidate_policy_version: 3,
            confirmation_policy_version: 8,
            maximum_candidate_age_us: 5_000,
            maximum_evidence_age_us: 4_000,
            maximum_evidence_skew_us: 1_000,
            required_independent_sources: 2,
            configured_sources: [Some(SOURCE_A), Some(SOURCE_B), None, None],
            configured_source_count: 2,
        }
    }

    fn evidence(
        candidate: FallCandidateEvent,
        source: CorroborationSource,
        observed_at_us: u64,
    ) -> CorroborationEvidence {
        CorroborationEvidence {
            candidate_id: candidate.id(),
            source,
            observed_at_us,
            quality: CorroborationQuality::Qualified,
            confirmation_policy_version: 8,
            clock_domain_id: 7,
        }
    }

    #[test]
    fn test_candidate_event_contains_window_quality_and_algorithm_provenance() {
        let event = candidate();
        assert_eq!(
            event.window(),
            CandidateWindow {
                start_sequence: 3,
                end_sequence: 4,
                start_timestamp_us: 1_000,
                end_timestamp_us: 2_000,
                sample_count: 2,
            }
        );
        assert_eq!(event.motion().quality, MotionQuality::Valid);
        assert_eq!(
            event.motion().uncertainty,
            Some(MotionUncertainty {
                acceleration_lsb_micro_m_s2: 100,
                angular_rate_lsb_micro_rad_s: 200,
            })
        );
        assert_eq!(event.motion().raw, candidate_observation().motion.raw);
        assert_eq!(event.motion().provenance.algorithm_version, 4);
        assert_eq!(event.motion().provenance.source, source_metadata());
        assert_eq!(event.candidate_policy_version(), 3);
    }

    #[test]
    fn test_server_confirmation_requires_independent_configured_corroboration() {
        let candidate = candidate();
        let no_evidence = evaluate_fall_confirmation(policy(), candidate, 13_000, &[]).unwrap();
        assert_eq!(
            no_evidence.state,
            FallConfirmationState::CandidateNeedsReview
        );
        assert_eq!(
            no_evidence.reason,
            Some(FallConfirmationReason::InsufficientCorroboration)
        );

        let one_source = [evidence(candidate, SOURCE_A, 12_500)];
        let one_result =
            evaluate_fall_confirmation(policy(), candidate, 13_000, &one_source).unwrap();
        assert_eq!(
            one_result.state,
            FallConfirmationState::CandidateNeedsReview
        );
        assert_eq!(one_result.accepted_source_count, 1);

        let two_sources = [
            evidence(candidate, SOURCE_A, 12_500),
            evidence(candidate, SOURCE_B, 12_700),
        ];
        let result = evaluate_fall_confirmation(policy(), candidate, 13_000, &two_sources).unwrap();
        assert_eq!(result.state, FallConfirmationState::ConfirmedByPolicy);
        assert_eq!(result.accepted_source_count, 2);
        assert_eq!(result.confirmation_policy_version, 8);
        assert_eq!(result.candidate, candidate);
        assert_eq!(result.reason, None);
    }

    #[test]
    fn test_missing_or_stale_inputs_never_upgrade_candidate_to_confirmed() {
        let candidate = candidate();
        let stale_candidate = evaluate_fall_confirmation(
            policy(),
            candidate,
            20_000,
            &[
                evidence(candidate, SOURCE_A, 12_500),
                evidence(candidate, SOURCE_B, 12_700),
            ],
        )
        .unwrap();
        assert_eq!(
            stale_candidate.state,
            FallConfirmationState::CandidateNeedsReview
        );
        assert_eq!(
            stale_candidate.reason,
            Some(FallConfirmationReason::CandidateStale)
        );

        let stale_evidence = [
            evidence(candidate, SOURCE_A, 12_500),
            evidence(candidate, SOURCE_B, 12_700),
        ];
        let stale_policy = FallConfirmationPolicy {
            maximum_evidence_age_us: 100,
            ..policy()
        };
        let stale_result =
            evaluate_fall_confirmation(stale_policy, candidate, 13_000, &stale_evidence).unwrap();
        assert_eq!(
            stale_result.state,
            FallConfirmationState::CandidateNeedsReview
        );
        assert_eq!(stale_result.accepted_source_count, 0);

        let future_evidence = [
            evidence(candidate, SOURCE_A, 13_500),
            evidence(candidate, SOURCE_B, 13_600),
        ];
        let future_result =
            evaluate_fall_confirmation(policy(), candidate, 13_000, &future_evidence).unwrap();
        assert_eq!(
            future_result.state,
            FallConfirmationState::CandidateNeedsReview
        );
        assert_eq!(future_result.accepted_source_count, 0);
    }

    #[test]
    fn duplicate_unconfigured_and_unqualified_evidence_do_not_count() {
        let candidate = candidate();
        let duplicate = [
            evidence(candidate, SOURCE_A, 12_500),
            evidence(candidate, SOURCE_A, 12_600),
        ];
        let duplicate_result =
            evaluate_fall_confirmation(policy(), candidate, 13_000, &duplicate).unwrap();
        assert_eq!(
            duplicate_result.state,
            FallConfirmationState::CandidateNeedsReview
        );
        assert_eq!(duplicate_result.accepted_source_count, 1);

        let unknown = CorroborationSource {
            kind: CorroborationSourceKind::IndependentSensor,
            id: 99,
        };
        let mut unqualified = evidence(candidate, SOURCE_B, 12_600);
        unqualified.quality = CorroborationQuality::Unavailable;
        let rejected = [evidence(candidate, unknown, 12_500), unqualified];
        let rejected_result =
            evaluate_fall_confirmation(policy(), candidate, 13_000, &rejected).unwrap();
        assert_eq!(
            rejected_result.state,
            FallConfirmationState::CandidateNeedsReview
        );
        assert_eq!(rejected_result.accepted_source_count, 0);
        assert_eq!(rejected_result.rejected_evidence_count, 2);
    }

    #[test]
    fn candidate_and_confirmation_policy_versions_must_match() {
        let candidate = candidate();
        let wrong_candidate_policy = FallConfirmationPolicy {
            candidate_policy_version: 4,
            ..policy()
        };
        let records = [
            evidence(candidate, SOURCE_A, 12_500),
            evidence(candidate, SOURCE_B, 12_600),
        ];
        let mismatch =
            evaluate_fall_confirmation(wrong_candidate_policy, candidate, 13_000, &records)
                .unwrap();
        assert_eq!(
            mismatch.reason,
            Some(FallConfirmationReason::CandidatePolicyVersionMismatch)
        );
        assert_eq!(mismatch.state, FallConfirmationState::CandidateNeedsReview);

        let mut wrong_evidence = records;
        wrong_evidence[1].confirmation_policy_version = 7;
        let result =
            evaluate_fall_confirmation(policy(), candidate, 13_000, &wrong_evidence).unwrap();
        assert_eq!(result.state, FallConfirmationState::CandidateNeedsReview);
        assert_eq!(result.accepted_source_count, 1);
    }

    #[test]
    fn candidate_identity_and_time_alignment_are_required() {
        let candidate = candidate();
        let mut other = evidence(candidate, SOURCE_A, 12_500);
        other.candidate_id.start_sequence = 99;
        let misaligned = [other, evidence(candidate, SOURCE_B, 12_600)];
        let result = evaluate_fall_confirmation(policy(), candidate, 13_000, &misaligned).unwrap();
        assert_eq!(result.state, FallConfirmationState::CandidateNeedsReview);
        assert_eq!(result.accepted_source_count, 1);

        let outside_window = [
            evidence(candidate, SOURCE_A, 12_500),
            evidence(candidate, SOURCE_B, 14_000),
        ];
        let result =
            evaluate_fall_confirmation(policy(), candidate, 14_500, &outside_window).unwrap();
        assert_eq!(result.state, FallConfirmationState::CandidateNeedsReview);
        assert_eq!(result.accepted_source_count, 1);
    }

    #[test]
    fn clock_domain_mismatch_never_confirms_a_candidate() {
        let candidate = candidate();
        let mismatched = FallConfirmationPolicy {
            clock_domain_id: 9,
            ..policy()
        };
        let records = [
            evidence(candidate, SOURCE_A, 12_500),
            evidence(candidate, SOURCE_B, 12_600),
        ];
        let result = evaluate_fall_confirmation(mismatched, candidate, 13_000, &records).unwrap();
        assert_eq!(result.state, FallConfirmationState::CandidateNeedsReview);
        assert_eq!(
            result.reason,
            Some(FallConfirmationReason::ClockDomainMismatch)
        );

        let mut wrong_domain_evidence = records;
        wrong_domain_evidence[1].clock_domain_id = 9;
        let result =
            evaluate_fall_confirmation(policy(), candidate, 13_000, &wrong_domain_evidence)
                .unwrap();
        assert_eq!(result.state, FallConfirmationState::CandidateNeedsReview);
        assert_eq!(result.accepted_source_count, 1);
    }

    #[test]
    fn invalid_candidate_observations_and_policy_are_rejected() {
        let mut not_candidate = candidate_observation();
        not_candidate.candidate_event = false;
        assert_eq!(
            FallCandidateEvent::from_observation(not_candidate, 3, 12_000, 7),
            Err(FallCandidateError::NotEmittedCandidate)
        );
        assert_eq!(
            FallCandidateEvent::from_observation(candidate_observation(), 0, 12_000, 7),
            Err(FallCandidateError::UnsetPolicyVersion)
        );

        let mut invalid_policy = policy();
        invalid_policy.configured_sources[1] = Some(SOURCE_A);
        assert_eq!(
            invalid_policy.validate(),
            Err(FallConfirmationPolicyError::DuplicateConfiguredSource)
        );
        invalid_policy = policy();
        invalid_policy.clock_domain_id = 0;
        assert_eq!(
            invalid_policy.validate(),
            Err(FallConfirmationPolicyError::InvalidClockDomain)
        );
        invalid_policy = policy();
        invalid_policy.required_independent_sources = 3;
        assert_eq!(
            invalid_policy.validate(),
            Err(FallConfirmationPolicyError::InvalidRequiredSourceCount)
        );
    }

    #[test]
    fn too_many_evidence_records_fail_closed() {
        let candidate = candidate();
        let records = [
            evidence(candidate, SOURCE_A, 12_500),
            evidence(candidate, SOURCE_B, 12_600),
            evidence(candidate, SOURCE_A, 12_700),
            evidence(candidate, SOURCE_B, 12_800),
            evidence(candidate, SOURCE_A, 12_900),
        ];
        assert_eq!(
            evaluate_fall_confirmation(policy(), candidate, 13_000, &records),
            Err(FallConfirmationError::TooManyEvidenceRecords)
        );
    }
}
