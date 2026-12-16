//! Auditable multi-sensor candidate fusion on an explicit common timebase.
//!
//! Only an IMU motion/fall-candidate event can create a fusion event. PPG
//! estimates enrich that event only when their windows are fresh and aligned.
//! This module does not interpret physiological values, apply medical
//! thresholds, confirm falls, or infer a common clock from device timestamps.

use crate::imu::fall_candidate::{
    CandidateWindow, FallCandidateObservation, FallCandidateState,
};
use crate::imu::motion::{MotionProvenance, MotionQuality, MotionStatus};
use crate::ppg::heart_rate::HeartRateEstimate;
use crate::ppg::spo2::Spo2Estimate;

/// Heart-rate output mapped by acquisition into the declared common timebase.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AlignedHeartRate {
    /// Exact quality-qualified heart-rate estimate.
    pub estimate: HeartRateEstimate,
    /// Window start after explicit source-clock conversion.
    pub common_window_start_us: u64,
    /// Window end after explicit source-clock conversion.
    pub common_window_end_us: u64,
    /// Common clock-domain identifier used by the conversion.
    pub clock_domain_id: u32,
}

/// SpO2 output mapped by acquisition into the declared common timebase.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AlignedSpo2<'a> {
    /// Exact calibrated SpO2 candidate and its source/calibration provenance.
    pub estimate: Spo2Estimate<'a>,
    /// Window start after explicit source-clock conversion.
    pub common_window_start_us: u64,
    /// Window end after explicit source-clock conversion.
    pub common_window_end_us: u64,
    /// Common clock-domain identifier used by the conversion.
    pub clock_domain_id: u32,
}

/// IMU candidate mapped by acquisition into the declared common timebase.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AlignedMotion {
    /// Exact motion/candidate output; raw source data remains embedded.
    pub observation: FallCandidateObservation,
    /// Motion observation timestamp after explicit source-clock conversion.
    pub common_timestamp_us: u64,
    /// Common clock-domain identifier used by the conversion.
    pub clock_domain_id: u32,
}

/// One fusion invocation. Missing modalities remain explicit as None.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FusionInput<'a> {
    /// Trusted current timestamp in the common clock domain.
    pub now_common_us: u64,
    /// Expected common clock-domain identifier.
    pub clock_domain_id: u32,
    /// Optional aligned heart-rate estimate.
    pub heart_rate: Option<AlignedHeartRate>,
    /// Optional aligned SpO2 estimate.
    pub spo2: Option<AlignedSpo2<'a>>,
    /// Optional aligned IMU candidate observation.
    pub motion: Option<AlignedMotion>,
}

/// Explicit time-alignment and freshness limits; no physiological thresholds.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FusionConfig {
    /// Maximum age of a source window/observation in microseconds.
    pub maximum_source_age_us: u64,
    /// Maximum end-time separation between a PPG window and the IMU candidate.
    pub maximum_cross_modal_skew_us: u64,
}

impl FusionConfig {
    /// Reject unset timing limits before any source is assessed.
    pub const fn validate(self) -> Result<(), FusionConfigError> {
        if self.maximum_source_age_us == 0 || self.maximum_cross_modal_skew_us == 0 {
            return Err(FusionConfigError::UnsetTimeBound);
        }
        Ok(())
    }
}

/// Invalid fusion configuration.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FusionConfigError {
    /// Freshness and cross-modal skew limits must both be explicit and nonzero.
    UnsetTimeBound,
    /// A common clock-domain identifier must be nonzero.
    InvalidClockDomain,
}

/// Status for one modality after source, clock, freshness and window checks.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FusionSourceStatus {
    /// No observation was supplied for this modality.
    Missing,
    /// Source is usable and within the configured freshness/alignment limits.
    Fresh,
    /// Source window/observation is older than the configured maximum age.
    Stale,
    /// Source was mapped into a different common clock domain.
    ClockDomainMismatch,
    /// Source timestamps or source-window bounds are invalid.
    InvalidWindow,
    /// Source data is present but its upstream status is unavailable/invalid.
    Unavailable,
    /// Source is fresh but outside the configured cross-modal skew.
    Misaligned,
}

/// High-level fusion state; it is not a diagnosis or a confirmed incident.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FusionState {
    /// No current IMU candidate event is present.
    NoCandidate,
    /// An IMU candidate event is present; PPG data is optional context.
    MotionCandidate,
    /// The IMU source is absent, stale, invalid, or in another clock domain.
    Unavailable,
}

/// Reason that source evidence is incomplete or disagrees temporally.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FusionDisagreement {
    /// All supplied sources are fresh and temporally aligned.
    None,
    /// One or more optional modalities were not supplied or were not fresh.
    MissingOrUnavailableModality,
    /// A source uses a different common clock domain.
    ClockDomainMismatch,
    /// One or more source windows exceed the configured cross-modal skew.
    TemporalMisalignment,
    /// The IMU source is present but has not emitted a candidate event.
    NoMotionCandidate,
    /// The IMU source is unavailable or invalid.
    MotionSourceUnavailable,
}

/// Fusion confidence remains unassessed; no probability is inferred.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FusionConfidence {
    /// No validated cross-modal probability model is configured.
    Unassessed,
}

/// Stable identity of one candidate window from one IMU source.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FusionEventId {
    /// Profile identifier from the IMU source metadata.
    pub profile_id: u32,
    /// Profile revision from the IMU source metadata.
    pub profile_revision: u32,
    /// Driver identifier from the IMU source metadata.
    pub driver_id: u32,
    /// Driver version from the IMU source metadata.
    pub driver_version: u32,
    /// Acquisition configuration identity.
    pub configuration_id: u32,
    /// First source sequence in the candidate window.
    pub start_sequence: u64,
    /// Last source sequence in the candidate window.
    pub end_sequence: u64,
    /// First source timestamp in the candidate window.
    pub start_timestamp_us: u64,
    /// Last source timestamp in the candidate window.
    pub end_timestamp_us: u64,
}

/// Event kind emitted by this software-only fusion stage.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FusionEventKind {
    /// IMU motion/fall candidate; not a confirmed fall or emergency.
    MotionCandidate,
}

/// Auditable candidate event with original windows and uncertainty preserved.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FusionEvent<'a> {
    /// Stable source-window identity.
    pub id: FusionEventId,
    /// Candidate event kind.
    pub kind: FusionEventKind,
    /// Exact IMU candidate window.
    pub motion_window: CandidateWindow,
    /// Exact IMU source provenance.
    pub motion_provenance: MotionProvenance,
    /// Common-time timestamp of the IMU observation.
    pub motion_common_timestamp_us: u64,
    /// Fresh, aligned heart-rate context; its source window and uncertainty remain intact.
    pub heart_rate: Option<HeartRateEstimate>,
    /// Fresh, aligned SpO2 context; its source window and uncertainty remain intact.
    pub spo2: Option<Spo2Estimate<'a>>,
    /// Common-time timestamp when this fusion result was produced.
    pub created_at_common_us: u64,
}

/// Complete fusion output. Original inputs remain available even when stale or misaligned.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FusionResult<'a> {
    /// High-level candidate state.
    pub state: FusionState,
    /// Candidate event, if the fresh IMU observation emitted one.
    pub event: Option<FusionEvent<'a>>,
    /// Heart-rate source status.
    pub heart_rate_status: FusionSourceStatus,
    /// SpO2 source status.
    pub spo2_status: FusionSourceStatus,
    /// IMU source status.
    pub motion_status: FusionSourceStatus,
    /// Explicit source disagreement/incompleteness reason.
    pub disagreement: FusionDisagreement,
    /// No probability is asserted.
    pub confidence: FusionConfidence,
    /// Original heart-rate input, including stale/misaligned evidence.
    pub heart_rate_input: Option<AlignedHeartRate>,
    /// Original SpO2 input, including stale/misaligned evidence.
    pub spo2_input: Option<AlignedSpo2<'a>>,
    /// Original IMU input, including unavailable evidence.
    pub motion_input: Option<AlignedMotion>,
    /// Common-time evaluation timestamp.
    pub evaluated_at_common_us: u64,
}

/// Fuse exact candidate outputs without introducing physiological thresholds.
///
/// An IMU candidate remains a candidate when PPG context is missing or
/// misaligned. PPG values never independently create an alert/event. The
/// caller must supply common-clock mappings from the acquisition/timebase
/// layer; device timestamps are never compared across clock domains directly.
pub fn fuse<'a>(
    input: FusionInput<'a>,
    config: FusionConfig,
) -> Result<FusionResult<'a>, FusionConfigError> {
    config.validate()?;
    if input.clock_domain_id == 0 {
        return Err(FusionConfigError::InvalidClockDomain);
    }

    let mut heart_rate_status = match input.heart_rate {
        Some(source) => assess_window(
            source.common_window_start_us,
            source.common_window_end_us,
            source.clock_domain_id,
            input.clock_domain_id,
            input.now_common_us,
            config.maximum_source_age_us,
        ),
        None => FusionSourceStatus::Missing,
    };
    let mut spo2_status = match input.spo2 {
        Some(source) => assess_window(
            source.common_window_start_us,
            source.common_window_end_us,
            source.clock_domain_id,
            input.clock_domain_id,
            input.now_common_us,
            config.maximum_source_age_us,
        ),
        None => FusionSourceStatus::Missing,
    };
    let motion_status = match input.motion {
        Some(source) => assess_motion(
            source,
            input.clock_domain_id,
            input.now_common_us,
            config.maximum_source_age_us,
        ),
        None => FusionSourceStatus::Missing,
    };

    let motion_candidate = input.motion.filter(|source| {
        motion_status == FusionSourceStatus::Fresh
            && source.observation.candidate_event
            && source.observation.state == FallCandidateState::Candidate
    });

    if let Some(motion) = motion_candidate {
        if let Some(heart_rate) = input.heart_rate {
            if heart_rate_status == FusionSourceStatus::Fresh
                && heart_rate
                    .common_window_end_us
                    .abs_diff(motion.common_timestamp_us)
                    > config.maximum_cross_modal_skew_us
            {
                heart_rate_status = FusionSourceStatus::Misaligned;
            }
        }
        if let Some(spo2) = input.spo2 {
            if spo2_status == FusionSourceStatus::Fresh
                && spo2
                    .common_window_end_us
                    .abs_diff(motion.common_timestamp_us)
                    > config.maximum_cross_modal_skew_us
            {
                spo2_status = FusionSourceStatus::Misaligned;
            }
        }
        if heart_rate_status == FusionSourceStatus::Fresh
            && spo2_status == FusionSourceStatus::Fresh
        {
            if let (Some(heart_rate), Some(spo2)) = (input.heart_rate, input.spo2) {
                if heart_rate
                    .common_window_end_us
                    .abs_diff(spo2.common_window_end_us)
                    > config.maximum_cross_modal_skew_us
                {
                    heart_rate_status = FusionSourceStatus::Misaligned;
                    spo2_status = FusionSourceStatus::Misaligned;
                }
            }
        }
    }

    let event = match (motion_candidate, input.motion) {
        (Some(candidate), Some(motion)) => {
            candidate
                .observation
                .candidate_window
                .map(|window| FusionEvent {
                    id: event_id(motion, window),
                    kind: FusionEventKind::MotionCandidate,
                    motion_window: window,
                    motion_provenance: motion.observation.motion.provenance,
                    motion_common_timestamp_us: motion.common_timestamp_us,
                    heart_rate: if heart_rate_status == FusionSourceStatus::Fresh {
                        input.heart_rate.map(|source| source.estimate)
                    } else {
                        None
                    },
                    spo2: if spo2_status == FusionSourceStatus::Fresh {
                        input.spo2.map(|source| source.estimate)
                    } else {
                        None
                    },
                    created_at_common_us: input.now_common_us,
                })
        },
        _ => None,
    };

    let state = if event.is_some() {
        FusionState::MotionCandidate
    } else if motion_status == FusionSourceStatus::Fresh {
        FusionState::NoCandidate
    } else {
        FusionState::Unavailable
    };

    let disagreement = if motion_status != FusionSourceStatus::Fresh {
        FusionDisagreement::MotionSourceUnavailable
    } else if event.is_none() {
        FusionDisagreement::NoMotionCandidate
    } else if heart_rate_status == FusionSourceStatus::ClockDomainMismatch
        || spo2_status == FusionSourceStatus::ClockDomainMismatch
    {
        FusionDisagreement::ClockDomainMismatch
    } else if heart_rate_status == FusionSourceStatus::Misaligned
        || spo2_status == FusionSourceStatus::Misaligned
    {
        FusionDisagreement::TemporalMisalignment
    } else if heart_rate_status != FusionSourceStatus::Fresh
        || spo2_status != FusionSourceStatus::Fresh
    {
        FusionDisagreement::MissingOrUnavailableModality
    } else {
        FusionDisagreement::None
    };

    Ok(FusionResult {
        state,
        event,
        heart_rate_status,
        spo2_status,
        motion_status,
        disagreement,
        confidence: FusionConfidence::Unassessed,
        heart_rate_input: input.heart_rate,
        spo2_input: input.spo2,
        motion_input: input.motion,
        evaluated_at_common_us: input.now_common_us,
    })
}

fn assess_window(
    start_us: u64,
    end_us: u64,
    source_clock_domain_id: u32,
    expected_clock_domain_id: u32,
    now_us: u64,
    maximum_age_us: u64,
) -> FusionSourceStatus {
    if source_clock_domain_id != expected_clock_domain_id {
        return FusionSourceStatus::ClockDomainMismatch;
    }
    if start_us > end_us || end_us > now_us {
        return FusionSourceStatus::InvalidWindow;
    }
    if now_us - end_us > maximum_age_us {
        return FusionSourceStatus::Stale;
    }
    FusionSourceStatus::Fresh
}

fn assess_motion(
    source: AlignedMotion,
    expected_clock_domain_id: u32,
    now_us: u64,
    maximum_age_us: u64,
) -> FusionSourceStatus {
    if source.clock_domain_id != expected_clock_domain_id {
        return FusionSourceStatus::ClockDomainMismatch;
    }
    if source.common_timestamp_us > now_us {
        return FusionSourceStatus::InvalidWindow;
    }
    let observation = source.observation;
    let motion = observation.motion;
    if observation.state == FallCandidateState::Unavailable
        || !motion.raw.status.is_usable()
        || !motion.provenance.source.is_valid()
        || motion.provenance.algorithm_version == 0
        || motion.provenance.configuration_id == 0
        || motion.raw.source != motion.provenance.source
        || motion.raw.configuration_id != motion.provenance.configuration_id
        || !matches!(motion.status, MotionStatus::Valid | MotionStatus::Warmup)
        || !matches!(motion.quality, MotionQuality::Valid | MotionQuality::Warmup)
    {
        return FusionSourceStatus::Unavailable;
    }
    if now_us - source.common_timestamp_us > maximum_age_us {
        return FusionSourceStatus::Stale;
    }
    if observation.candidate_event {
        if observation.state != FallCandidateState::Candidate
            || motion.status != MotionStatus::Valid
            || motion.quality != MotionQuality::Valid
        {
            return FusionSourceStatus::Unavailable;
        }
        if let Some(window) = observation.candidate_window {
            if window.sample_count == 0
                || window.start_sequence > window.end_sequence
                || window.start_timestamp_us > window.end_timestamp_us
                || window.end_sequence != motion.raw.cursor.sequence.0
                || window.end_timestamp_us != motion.raw.cursor.timestamp.0
            {
                return FusionSourceStatus::InvalidWindow;
            }
        } else {
            return FusionSourceStatus::InvalidWindow;
        }
    }
    FusionSourceStatus::Fresh
}

fn event_id(source: AlignedMotion, window: CandidateWindow) -> FusionEventId {
    let metadata = source.observation.motion.provenance.source;
    FusionEventId {
        profile_id: metadata.profile_id,
        profile_revision: metadata.profile_revision,
        driver_id: metadata.driver_id,
        driver_version: metadata.driver_version,
        configuration_id: source.observation.motion.provenance.configuration_id,
        start_sequence: window.start_sequence,
        end_sequence: window.end_sequence,
        start_timestamp_us: window.start_timestamp_us,
        end_timestamp_us: window.end_timestamp_us,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::imu::fall_candidate::{CandidateWindow, FallCandidateObservation};
    use crate::imu::motion::{
        AccelerationDirection, Axis, MotionConfidence, MotionFeatures, MotionQuality,
        MotionSourceMetadata, MotionStatus, MotionUncertainty, RawImuSample,
    };
    use crate::ppg::quality::PpgProvenance;
    use crate::{InputStatus, SampleCursor, SequenceNumber, TimestampMicros};

    fn cursor(timestamp: u64, sequence: u64) -> SampleCursor {
        SampleCursor {
            timestamp: TimestampMicros(timestamp),
            sequence: SequenceNumber(sequence),
        }
    }

    fn heart_rate_estimate() -> HeartRateEstimate {
        HeartRateEstimate {
            algorithm_id: 31,
            algorithm_version: 1,
            rate_millibpm: 72_000,
            minimum_rate_millibpm: 71_000,
            maximum_rate_millibpm: 73_000,
            uncertainty_millibpm: 1_000,
            confidence: crate::ppg::heart_rate::HeartRateConfidence::Moderate,
            interval_count: 4,
            rejected_interval_count: 0,
            sample_count: 50,
            calibration_id: 11,
            provenance: PpgProvenance {
                device_instance_id: 7,
                profile_revision: 3,
                driver_revision: 2,
                configuration_id: 86141,
                source_clock_id: 1,
                calibration_id: Some(11),
            },
            channel_id: 1,
            led_slot_id: 1,
            window_start: cursor(1_000, 1),
            window_end: cursor(5_001_000, 51),
            quality_config_id: 5,
            quality_config_version: 1,
            window_duration_us: 5_000_000,
        }
    }

    fn spo2_estimate() -> Spo2Estimate<'static> {
        Spo2Estimate {
            spo2_millipercent: 80_244,
            minimum_spo2_millipercent: 79_744,
            maximum_spo2_millipercent: 80_744,
            uncertainty_millipercent: 500,
            ratio_q16: 129_473,
            red_ac_counts: 100,
            infrared_ac_counts: 100,
            red_dc_counts: 1_025,
            infrared_dc_counts: 2_025,
            sensor_calibration_record_id: "calibration.ppg-primary.1",
            sensor_calibration_revision: 1,
            calibration_id: 11,
            algorithm_tuning_record_id: "algorithm.spo2.max86141.synthetic",
            algorithm_tuning_revision: 1,
            algorithm_id: "spo2-ratio-candidate",
            algorithm_version: "1.0.0",
            algorithm_source_sha256:
                "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
            dataset_id: "synthetic-red-ir-reference",
            dataset_revision: "1",
            dataset_sha256: "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd",
            profile_id: "helmet.reference",
            profile_revision: 3,
            device_id: "ppg-primary",
            hardware_revision: "REV-A",
            driver_id: "max86141",
            driver_version: "0.1.0",
            configuration_sha256:
                "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            red_wavelength_nm: 660,
            infrared_wavelength_nm: 940,
            red_channel_id: 1,
            infrared_channel_id: 2,
            red_led_slot_id: 1,
            infrared_led_slot_id: 2,
            provenance: PpgProvenance {
                device_instance_id: 7,
                profile_revision: 3,
                driver_revision: 2,
                configuration_id: 86141,
                source_clock_id: 1,
                calibration_id: Some(11),
            },
            quality_config_id: 5,
            quality_config_version: 1,
            sample_count_per_channel: 32,
            window_start: cursor(2_000, 2),
            window_end: cursor(3_102_000, 34),
            window_duration_us: 3_100_000,
        }
    }

    fn motion_observation() -> FallCandidateObservation {
        let source = MotionSourceMetadata {
            profile_id: 1,
            profile_revision: 1,
            driver_id: 2,
            driver_version: 1,
            calibration_id: Some(3),
        };
        let raw = RawImuSample {
            cursor: cursor(950_000, 42),
            status: InputStatus::Valid,
            acceleration_counts: [0, 0, 0],
            angular_rate_counts: [0, 0, 0],
            configuration_id: 9,
            source,
        };
        let motion = MotionFeatures {
            raw,
            provenance: MotionProvenance {
                algorithm_version: 1,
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
            acceleration_direction: Some(AccelerationDirection {
                axis: Axis::Z,
                polarity: 1,
            }),
            rejection_reason: None,
            acceleration_micro_m_s2: Some([0, 0, 9_800_000]),
            angular_rate_micro_rad_s: Some([0, 0, 0]),
            angular_rate_l1_micro_rad_s: Some(0),
            acceleration_delta_l1_micro_m_s2: Some(1_000_000),
        };
        FallCandidateObservation {
            motion,
            state: FallCandidateState::Candidate,
            candidate_event: true,
            candidate_window: Some(CandidateWindow {
                start_sequence: 40,
                end_sequence: 42,
                start_timestamp_us: 900_000,
                end_timestamp_us: 950_000,
                sample_count: 3,
            }),
        }
    }

    fn input() -> FusionInput<'static> {
        FusionInput {
            now_common_us: 10_000_000,
            clock_domain_id: 1,
            heart_rate: Some(AlignedHeartRate {
                estimate: heart_rate_estimate(),
                common_window_start_us: 9_000_000,
                common_window_end_us: 9_800_000,
                clock_domain_id: 1,
            }),
            spo2: Some(AlignedSpo2 {
                estimate: spo2_estimate(),
                common_window_start_us: 9_100_000,
                common_window_end_us: 9_900_000,
                clock_domain_id: 1,
            }),
            motion: Some(AlignedMotion {
                observation: motion_observation(),
                common_timestamp_us: 9_850_000,
                clock_domain_id: 1,
            }),
        }
    }

    fn config() -> FusionConfig {
        FusionConfig {
            maximum_source_age_us: 1_000_000,
            maximum_cross_modal_skew_us: 200_000,
        }
    }

    #[test]
    fn test_fusion_preserves_source_windows_and_uncertainty() {
        let result = fuse(input(), config()).unwrap();
        assert_eq!(result.state, FusionState::MotionCandidate);
        assert_eq!(result.disagreement, FusionDisagreement::None);
        assert_eq!(result.heart_rate_status, FusionSourceStatus::Fresh);
        assert_eq!(result.spo2_status, FusionSourceStatus::Fresh);
        let event = result.event.unwrap();
        assert_eq!(event.kind, FusionEventKind::MotionCandidate);
        assert_eq!(event.heart_rate.unwrap().uncertainty_millibpm, 1_000);
        assert_eq!(event.spo2.unwrap().uncertainty_millipercent, 500);
        assert_eq!(event.heart_rate.unwrap().window_start, cursor(1_000, 1));
        assert_eq!(event.spo2.unwrap().window_duration_us, 3_100_000);
        assert_eq!(event.motion_window.start_sequence, 40);
        assert_eq!(event.motion_window.end_sequence, 42);
    }

    #[test]
    fn test_fusion_suppresses_misaligned_context_without_losing_motion_candidate() {
        let mut source = input();
        let mut heart_rate = source.heart_rate.unwrap();
        heart_rate.common_window_end_us = 9_400_000;
        source.heart_rate = Some(heart_rate);
        let result = fuse(source, config()).unwrap();
        assert_eq!(result.state, FusionState::MotionCandidate);
        assert_eq!(result.heart_rate_status, FusionSourceStatus::Misaligned);
        assert_eq!(
            result.disagreement,
            FusionDisagreement::TemporalMisalignment
        );
        let event = result.event.unwrap();
        assert!(event.heart_rate.is_none());
        assert!(event.spo2.is_some());
        assert!(result.heart_rate_input.is_some());
    }

    #[test]
    fn test_fusion_marks_stale_sources_and_does_not_infer_a_physiological_event() {
        let mut source = input();
        let mut spo2 = source.spo2.unwrap();
        spo2.common_window_start_us = 7_500_000;
        spo2.common_window_end_us = 8_000_000;
        source.spo2 = Some(spo2);
        let result = fuse(source, config()).unwrap();
        assert_eq!(result.state, FusionState::MotionCandidate);
        assert_eq!(result.spo2_status, FusionSourceStatus::Stale);
        assert_eq!(
            result.disagreement,
            FusionDisagreement::MissingOrUnavailableModality
        );

        source.motion = None;
        let result = fuse(source, config()).unwrap();
        assert_eq!(result.state, FusionState::Unavailable);
        assert!(result.event.is_none());
    }
}
