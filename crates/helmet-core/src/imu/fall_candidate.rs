//! Profile-configured motion and fall-candidate state machine.
//!
//! A candidate is only a software event requiring later interpretation. This
//! module never confirms a fall, diagnoses injury, or creates an emergency
//! response. Thresholds and temporal parameters have no defaults and must be
//! supplied by the selected profile.

use super::motion::{MotionFeatures, MotionStatus};

/// Explicit thresholds and temporal behavior for one profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FallCandidateConfig {
    /// Minimum acceleration-delta L1 value that marks ordinary motion.
    pub motion_acceleration_delta_micro_m_s2: u64,
    /// Minimum angular-rate L1 value that marks ordinary motion.
    pub motion_angular_rate_micro_rad_s: u64,
    /// Minimum acceleration-delta L1 value for a candidate event.
    pub candidate_acceleration_delta_micro_m_s2: u64,
    /// Minimum angular-rate L1 value for a candidate event.
    pub candidate_angular_rate_micro_rad_s: u64,
    /// Consecutive candidate observations required before emitting an event.
    pub confirmation_samples: u8,
    /// Valid observations suppressed after a candidate event.
    pub refractory_samples: u16,
}

impl FallCandidateConfig {
    /// Validate explicit thresholds and nonzero temporal parameters.
    pub const fn validate(self) -> Result<(), FallCandidateConfigError> {
        if self.motion_acceleration_delta_micro_m_s2 == 0
            || self.motion_angular_rate_micro_rad_s == 0
            || self.candidate_acceleration_delta_micro_m_s2 == 0
            || self.candidate_angular_rate_micro_rad_s == 0
            || self.confirmation_samples == 0
            || self.refractory_samples == 0
        {
            return Err(FallCandidateConfigError::UnsetParameter);
        }
        if self.candidate_acceleration_delta_micro_m_s2 < self.motion_acceleration_delta_micro_m_s2
            || self.candidate_angular_rate_micro_rad_s < self.motion_angular_rate_micro_rad_s
        {
            return Err(FallCandidateConfigError::CandidateBelowMotionThreshold);
        }
        Ok(())
    }
}

/// Fall-candidate configuration errors.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallCandidateConfigError {
    /// Every threshold and temporal parameter must be explicitly nonzero.
    UnsetParameter,
    /// Candidate thresholds must not be below their corresponding motion thresholds.
    CandidateBelowMotionThreshold,
}

/// Observable state for one input observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallCandidateState {
    /// Input was unavailable, invalid, or discontinuous.
    Unavailable,
    /// The motion processor has no previous sample for a delta feature.
    Warmup,
    /// No configured motion threshold was crossed.
    Stationary,
    /// A configured motion threshold was crossed.
    Motion,
    /// A candidate event was emitted; this is not a confirmed fall.
    Candidate,
    /// Candidate emission is temporarily suppressed by the configured refractory period.
    Refractory,
}

/// Bounded consecutive-sample window that produced a candidate.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CandidateWindow {
    /// Sequence number of the first consecutive candidate sample.
    pub start_sequence: u64,
    /// Sequence number of the sample that completed or extended the window.
    pub end_sequence: u64,
    /// Timestamp of the first sample in microseconds.
    pub start_timestamp_us: u64,
    /// Timestamp of the last sample in microseconds.
    pub end_timestamp_us: u64,
    /// Number of consecutive candidate samples represented.
    pub sample_count: u8,
}

/// One state-machine output, retaining the exact feature record.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FallCandidateObservation {
    /// Original motion features and raw sample.
    pub motion: MotionFeatures,
    /// Candidate detector state for this observation.
    pub state: FallCandidateState,
    /// True only on the observation that emits a candidate event.
    pub candidate_event: bool,
    /// Consecutive candidate window, when one is being accumulated or emitted.
    pub candidate_window: Option<CandidateWindow>,
}

/// Stateful bounded candidate detector for one profile.
pub struct FallCandidateDetector {
    config: FallCandidateConfig,
    consecutive_candidates: u8,
    candidate_window_start_sequence: Option<u64>,
    candidate_window_start_timestamp_us: Option<u64>,
    refractory_remaining: u16,
}

impl FallCandidateDetector {
    /// Construct a detector only from explicit profile parameters.
    pub fn new(config: FallCandidateConfig) -> Result<Self, FallCandidateConfigError> {
        config.validate()?;
        Ok(Self {
            config,
            consecutive_candidates: 0,
            candidate_window_start_sequence: None,
            candidate_window_start_timestamp_us: None,
            refractory_remaining: 0,
        })
    }

    /// Clear debounce and refractory state after an input discontinuity.
    pub fn reset(&mut self) {
        self.consecutive_candidates = 0;
        self.candidate_window_start_sequence = None;
        self.candidate_window_start_timestamp_us = None;
        self.refractory_remaining = 0;
    }

    fn output(
        motion: MotionFeatures,
        state: FallCandidateState,
        candidate_event: bool,
        candidate_window: Option<CandidateWindow>,
    ) -> FallCandidateObservation {
        FallCandidateObservation {
            motion,
            state,
            candidate_event,
            candidate_window,
        }
    }

    /// Consume one motion feature record without making a confirmed-fall claim.
    pub fn process(&mut self, motion: MotionFeatures) -> FallCandidateObservation {
        match motion.status {
            MotionStatus::Unavailable(_)
            | MotionStatus::ConfigurationMismatch
            | MotionStatus::OrderingFault
            | MotionStatus::SampleGapExceeded
            | MotionStatus::ArithmeticOverflow
            | MotionStatus::InvalidSourceMetadata => {
                self.reset();
                return Self::output(motion, FallCandidateState::Unavailable, false, None);
            }
            MotionStatus::Warmup => {
                self.consecutive_candidates = 0;
                self.candidate_window_start_sequence = None;
                self.candidate_window_start_timestamp_us = None;
                return Self::output(motion, FallCandidateState::Warmup, false, None);
            }
            MotionStatus::Valid => {}
        }

        let acceleration_delta = match motion.acceleration_delta_l1_micro_m_s2 {
            Some(value) => value,
            None => {
                self.reset();
                return Self::output(motion, FallCandidateState::Unavailable, false, None);
            }
        };
        let angular_rate = match motion.angular_rate_l1_micro_rad_s {
            Some(value) => value,
            None => {
                self.reset();
                return Self::output(motion, FallCandidateState::Unavailable, false, None);
            }
        };

        if self.refractory_remaining > 0 {
            self.refractory_remaining -= 1;
            self.consecutive_candidates = 0;
            self.candidate_window_start_sequence = None;
            self.candidate_window_start_timestamp_us = None;
            return Self::output(motion, FallCandidateState::Refractory, false, None);
        }

        let candidate_hit = acceleration_delta
            >= self.config.candidate_acceleration_delta_micro_m_s2
            || angular_rate >= self.config.candidate_angular_rate_micro_rad_s;
        let candidate_window = if candidate_hit {
            if self.consecutive_candidates == 0 {
                self.candidate_window_start_sequence = Some(motion.raw.cursor.sequence.0);
                self.candidate_window_start_timestamp_us = Some(motion.raw.cursor.timestamp.0);
            }
            self.consecutive_candidates = self.consecutive_candidates.saturating_add(1);
            let window = CandidateWindow {
                start_sequence: self
                    .candidate_window_start_sequence
                    .unwrap_or(motion.raw.cursor.sequence.0),
                end_sequence: motion.raw.cursor.sequence.0,
                start_timestamp_us: self
                    .candidate_window_start_timestamp_us
                    .unwrap_or(motion.raw.cursor.timestamp.0),
                end_timestamp_us: motion.raw.cursor.timestamp.0,
                sample_count: self.consecutive_candidates,
            };
            if self.consecutive_candidates >= self.config.confirmation_samples {
                self.consecutive_candidates = 0;
                self.candidate_window_start_sequence = None;
                self.candidate_window_start_timestamp_us = None;
                self.refractory_remaining = self.config.refractory_samples;
                return Self::output(motion, FallCandidateState::Candidate, true, Some(window));
            }
            Some(window)
        } else {
            self.consecutive_candidates = 0;
            self.candidate_window_start_sequence = None;
            self.candidate_window_start_timestamp_us = None;
            None
        };

        let motion_hit = acceleration_delta >= self.config.motion_acceleration_delta_micro_m_s2
            || angular_rate >= self.config.motion_angular_rate_micro_rad_s;
        Self::output(
            motion,
            if motion_hit {
                FallCandidateState::Motion
            } else {
                FallCandidateState::Stationary
            },
            false,
            candidate_window,
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::imu::motion::{AxisMapping, ImuScale, MotionConfig, MotionProcessor, RawImuSample};
    use crate::{InputStatus, SampleCursor, SequenceNumber, TimestampMicros};

    fn detector_config() -> FallCandidateConfig {
        FallCandidateConfig {
            motion_acceleration_delta_micro_m_s2: 100,
            motion_angular_rate_micro_rad_s: 100,
            candidate_acceleration_delta_micro_m_s2: 500,
            candidate_angular_rate_micro_rad_s: 500,
            confirmation_samples: 2,
            refractory_samples: 2,
        }
    }

    fn motion_sample(sequence: u64, timestamp: u64, acceleration: [i16; 3]) -> RawImuSample {
        RawImuSample {
            cursor: SampleCursor {
                timestamp: TimestampMicros(timestamp),
                sequence: SequenceNumber(sequence),
            },
            status: InputStatus::Valid,
            acceleration_counts: acceleration,
            angular_rate_counts: [0; 3],
            configuration_id: 9,
            source: source_metadata(),
        }
    }

    fn source_metadata() -> super::super::motion::MotionSourceMetadata {
        super::super::motion::MotionSourceMetadata {
            profile_id: 9,
            profile_revision: 1,
            driver_id: 2,
            driver_version: 1,
            calibration_id: None,
        }
    }

    fn processor() -> MotionProcessor {
        MotionProcessor::new(MotionConfig {
            configuration_id: 9,
            max_sample_gap_us: 10_000,
            mounting: AxisMapping::IDENTITY,
            scale: ImuScale {
                acceleration_micro_m_s2_per_count: 100,
                angular_rate_micro_rad_s_per_count: 100,
            },
            expected_source: source_metadata(),
        })
        .unwrap()
    }

    #[test]
    fn test_fall_candidate_never_claims_confirmed_fall() {
        let mut processor = processor();
        let mut detector = FallCandidateDetector::new(detector_config()).unwrap();
        let _ = detector.process(processor.process_sample(motion_sample(1, 1_000, [0; 3])));
        let first = detector.process(processor.process_sample(motion_sample(2, 2_000, [2, 0, 0])));
        assert_eq!(first.state, FallCandidateState::Motion);
        assert!(!first.candidate_event);
        let second = detector.process(processor.process_sample(motion_sample(3, 3_000, [8, 0, 0])));
        assert_eq!(second.state, FallCandidateState::Motion);
        assert!(!second.candidate_event);
        let third = detector.process(processor.process_sample(motion_sample(4, 4_000, [14, 0, 0])));
        assert_eq!(third.state, FallCandidateState::Candidate);
        assert!(third.candidate_event);
        assert_eq!(
            third.candidate_window,
            Some(CandidateWindow {
                start_sequence: 3,
                end_sequence: 4,
                start_timestamp_us: 3_000,
                end_timestamp_us: 4_000,
                sample_count: 2,
            })
        );
        let after = detector.process(processor.process_sample(motion_sample(5, 5_000, [20, 0, 0])));
        assert_eq!(after.state, FallCandidateState::Refractory);
        assert!(!after.candidate_event);
    }

    #[test]
    fn invalid_motion_resets_candidate_and_refractory_state() {
        let mut processor = processor();
        let mut detector = FallCandidateDetector::new(detector_config()).unwrap();
        let _ = detector.process(processor.process_sample(motion_sample(1, 1_000, [0; 3])));
        let valid = detector.process(processor.process_sample(motion_sample(2, 2_000, [2, 0, 0])));
        assert_eq!(valid.state, FallCandidateState::Motion);
        let mut invalid = motion_sample(3, 3_000, [8, 0, 0]);
        invalid.status = InputStatus::Stale;
        let unavailable = detector.process(processor.process_sample(invalid));
        assert_eq!(unavailable.state, FallCandidateState::Unavailable);
    }

    #[test]
    fn candidate_thresholds_and_temporal_parameters_are_required() {
        let mut invalid = detector_config();
        invalid.confirmation_samples = 0;
        assert_eq!(
            invalid.validate(),
            Err(FallCandidateConfigError::UnsetParameter)
        );
        let mut inverted = detector_config();
        inverted.candidate_acceleration_delta_micro_m_s2 = 1;
        assert_eq!(
            inverted.validate(),
            Err(FallCandidateConfigError::CandidateBelowMotionThreshold)
        );
    }
}
