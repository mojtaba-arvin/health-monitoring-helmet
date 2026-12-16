//! Profile-configured IMU mounting, unit conversion, and bounded motion features.
//!
//! This module consumes raw counts only. Mounting, scale, sample-gap, and
//! threshold values are explicit profile inputs; no sensor range, sample rate,
//! orientation, or physiological threshold is inferred here.

use crate::{validate_observation, InputStatus, SampleCursor};

/// Source axis selected for one body-frame axis.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Axis {
    /// Sensor X axis.
    X,
    /// Sensor Y axis.
    Y,
    /// Sensor Z axis.
    Z,
}

impl Axis {
    const fn index(self) -> usize {
        match self {
            Self::X => 0,
            Self::Y => 1,
            Self::Z => 2,
        }
    }
}

/// Signed permutation from sensor axes into the declared body frame.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AxisMapping {
    /// Source sensor axis for body X, Y, and Z respectively.
    pub source_for_body_axis: [Axis; 3],
    /// Sign for body X, Y, and Z respectively; each must be -1 or +1.
    pub sign_for_body_axis: [i8; 3],
}

impl AxisMapping {
    /// Identity mapping, which is only valid when the profile declares it.
    pub const IDENTITY: Self = Self {
        source_for_body_axis: [Axis::X, Axis::Y, Axis::Z],
        sign_for_body_axis: [1, 1, 1],
    };

    /// Validate a complete signed axis permutation.
    pub const fn validate(self) -> Result<(), MotionConfigError> {
        let mut seen = [false; 3];
        let mut index = 0;
        while index < 3 {
            if self.sign_for_body_axis[index] != -1 && self.sign_for_body_axis[index] != 1 {
                return Err(MotionConfigError::InvalidAxisSign);
            }
            let source = self.source_for_body_axis[index].index();
            if seen[source] {
                return Err(MotionConfigError::DuplicateAxis);
            }
            seen[source] = true;
            index += 1;
        }
        Ok(())
    }

    fn apply(self, source: [i16; 3], scale: u32) -> [i64; 3] {
        let mut output = [0_i64; 3];
        let mut index = 0;
        while index < 3 {
            let raw = i64::from(source[self.source_for_body_axis[index].index()]);
            output[index] = raw * i64::from(scale) * i64::from(self.sign_for_body_axis[index]);
            index += 1;
        }
        output
    }
}

/// Explicit fixed-point conversion scales supplied by the selected profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ImuScale {
    /// Micro-metres per second squared represented by one accelerometer count.
    pub acceleration_micro_m_s2_per_count: u32,
    /// Micro-radians per second represented by one gyroscope count.
    pub angular_rate_micro_rad_s_per_count: u32,
}

/// Configuration for one exact acquisition profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MotionConfig {
    /// Nonzero acquisition configuration identity expected on every sample.
    pub configuration_id: u32,
    /// Maximum permitted interval between consecutive usable observations.
    pub max_sample_gap_us: u64,
    /// Explicit sensor-to-body mounting transform.
    pub mounting: AxisMapping,
    /// Explicit scale conversion for the selected sensor ranges.
    pub scale: ImuScale,
}

impl MotionConfig {
    /// Validate all profile-supplied identities, scales, and mounting metadata.
    pub const fn validate(self) -> Result<(), MotionConfigError> {
        if self.configuration_id == 0 || self.max_sample_gap_us == 0 {
            return Err(MotionConfigError::InvalidIdentityOrGap);
        }
        if self.scale.acceleration_micro_m_s2_per_count == 0
            || self.scale.angular_rate_micro_rad_s_per_count == 0
        {
            return Err(MotionConfigError::InvalidScale);
        }
        self.mounting.validate()
    }
}

/// Raw six-axis observation copied across the HAL/core boundary.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RawImuSample {
    /// Device timestamp and sequence.
    pub cursor: SampleCursor,
    /// Original acquisition validity state.
    pub status: InputStatus,
    /// Unconverted sensor accelerometer counts.
    pub acceleration_counts: [i16; 3],
    /// Unconverted sensor gyroscope counts.
    pub angular_rate_counts: [i16; 3],
    /// Acquisition configuration used by the producing driver.
    pub configuration_id: u32,
}

/// Result status for one raw observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum MotionStatus {
    /// A valid feature set was calculated.
    Valid,
    /// The first sample after reset has no previous sample for delta features.
    Warmup,
    /// The raw sample was unusable; the exact input status is retained.
    Unavailable(InputStatus),
    /// The sample belongs to another acquisition configuration.
    ConfigurationMismatch,
    /// Timestamp or sequence ordering did not strictly advance.
    OrderingFault,
    /// The gap since the preceding sample exceeded the profile limit.
    SampleGapExceeded,
    /// A bounded feature calculation could not be represented.
    ArithmeticOverflow,
}

/// Typed errors for profile configuration.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum MotionConfigError {
    /// Configuration identity or maximum sample gap is zero.
    InvalidIdentityOrGap,
    /// A required fixed-point scale is zero.
    InvalidScale,
    /// An axis sign is not -1 or +1.
    InvalidAxisSign,
    /// Two body axes map to the same source axis.
    DuplicateAxis,
}

/// Converted motion features with the original raw observation retained.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MotionFeatures {
    /// Original input; never normalized, rewritten, or discarded.
    pub raw: RawImuSample,
    /// Feature validity for this exact input.
    pub status: MotionStatus,
    /// Body-frame acceleration in micro-metres per second squared.
    pub acceleration_micro_m_s2: Option<[i64; 3]>,
    /// Body-frame angular rate in micro-radians per second.
    pub angular_rate_micro_rad_s: Option<[i64; 3]>,
    /// L1 magnitude of angular rate; not a Euclidean norm.
    pub angular_rate_l1_micro_rad_s: Option<u64>,
    /// L1 magnitude of the change in acceleration since the previous sample.
    pub acceleration_delta_l1_micro_m_s2: Option<u64>,
}

/// Stateful processor for one exact profile/configuration.
pub struct MotionProcessor {
    config: MotionConfig,
    last_cursor: Option<SampleCursor>,
    previous_acceleration: Option<[i64; 3]>,
}

impl MotionProcessor {
    /// Construct a processor only from explicit, validated profile metadata.
    pub fn new(config: MotionConfig) -> Result<Self, MotionConfigError> {
        config.validate()?;
        Ok(Self {
            config,
            last_cursor: None,
            previous_acceleration: None,
        })
    }

    /// Clear ordering and feature history after a fault or configuration break.
    pub fn reset(&mut self) {
        self.last_cursor = None;
        self.previous_acceleration = None;
    }

    fn unavailable(raw: RawImuSample, status: MotionStatus) -> MotionFeatures {
        MotionFeatures {
            raw,
            status,
            acceleration_micro_m_s2: None,
            angular_rate_micro_rad_s: None,
            angular_rate_l1_micro_rad_s: None,
            acceleration_delta_l1_micro_m_s2: None,
        }
    }

    fn l1(values: [i64; 3]) -> Option<u64> {
        values[0]
            .unsigned_abs()
            .checked_add(values[1].unsigned_abs())?
            .checked_add(values[2].unsigned_abs())
    }

    fn delta_l1(current: [i64; 3], previous: [i64; 3]) -> Option<u64> {
        current[0]
            .abs_diff(previous[0])
            .checked_add(current[1].abs_diff(previous[1]))?
            .checked_add(current[2].abs_diff(previous[2]))
    }

    /// Convert one raw observation while preserving its exact source record.
    ///
    /// The L1 magnitudes are deliberately named and documented; they are not
    /// Euclidean magnitudes and must not be interpreted as physical thresholds
    /// without profile-specific acceptance.
    pub fn process_sample(&mut self, raw: RawImuSample) -> MotionFeatures {
        if !raw.status.is_usable() {
            self.reset();
            return Self::unavailable(raw, MotionStatus::Unavailable(raw.status));
        }
        if raw.configuration_id != self.config.configuration_id {
            self.reset();
            return Self::unavailable(raw, MotionStatus::ConfigurationMismatch);
        }
        if let Some(previous) = self.last_cursor {
            if validate_observation(Some(previous), raw.cursor, InputStatus::Valid).is_err() {
                self.reset();
                return Self::unavailable(raw, MotionStatus::OrderingFault);
            }
            if raw.cursor.timestamp.0 - previous.timestamp.0 > self.config.max_sample_gap_us {
                let acceleration = self.config.mounting.apply(
                    raw.acceleration_counts,
                    self.config.scale.acceleration_micro_m_s2_per_count,
                );
                let angular_rate = self.config.mounting.apply(
                    raw.angular_rate_counts,
                    self.config.scale.angular_rate_micro_rad_s_per_count,
                );
                self.last_cursor = Some(raw.cursor);
                self.previous_acceleration = Some(acceleration);
                return Self::unavailable(raw, MotionStatus::SampleGapExceeded);
            }
        }

        let acceleration = self.config.mounting.apply(
            raw.acceleration_counts,
            self.config.scale.acceleration_micro_m_s2_per_count,
        );
        let angular_rate = self.config.mounting.apply(
            raw.angular_rate_counts,
            self.config.scale.angular_rate_micro_rad_s_per_count,
        );
        let angular_rate_l1 = match Self::l1(angular_rate) {
            Some(value) => value,
            None => {
                self.reset();
                return Self::unavailable(raw, MotionStatus::ArithmeticOverflow);
            }
        };
        let acceleration_delta = match self.previous_acceleration {
            Some(previous) => match Self::delta_l1(acceleration, previous) {
                Some(value) => Some(value),
                None => {
                    self.reset();
                    return Self::unavailable(raw, MotionStatus::ArithmeticOverflow);
                }
            },
            None => None,
        };

        self.last_cursor = Some(raw.cursor);
        self.previous_acceleration = Some(acceleration);

        MotionFeatures {
            raw,
            status: if acceleration_delta.is_some() {
                MotionStatus::Valid
            } else {
                MotionStatus::Warmup
            },
            acceleration_micro_m_s2: Some(acceleration),
            angular_rate_micro_rad_s: Some(angular_rate),
            angular_rate_l1_micro_rad_s: Some(angular_rate_l1),
            acceleration_delta_l1_micro_m_s2: acceleration_delta,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{SequenceNumber, TimestampMicros};

    fn sample(
        sequence: u64,
        timestamp: u64,
        acceleration: [i16; 3],
        gyro: [i16; 3],
    ) -> RawImuSample {
        RawImuSample {
            cursor: SampleCursor {
                timestamp: TimestampMicros(timestamp),
                sequence: SequenceNumber(sequence),
            },
            status: InputStatus::Valid,
            acceleration_counts: acceleration,
            angular_rate_counts: gyro,
            configuration_id: 7,
        }
    }

    fn config() -> MotionConfig {
        MotionConfig {
            configuration_id: 7,
            max_sample_gap_us: 20_000,
            mounting: AxisMapping {
                source_for_body_axis: [Axis::Y, Axis::X, Axis::Z],
                sign_for_body_axis: [1, -1, 1],
            },
            scale: ImuScale {
                acceleration_micro_m_s2_per_count: 100,
                angular_rate_micro_rad_s_per_count: 200,
            },
        }
    }

    #[test]
    fn test_imu_motion_candidate_synthetic_traces() {
        let mut processor = MotionProcessor::new(config()).unwrap();
        let first = processor.process_sample(sample(1, 1_000, [10, 20, 30], [1, 2, 3]));
        assert_eq!(first.status, MotionStatus::Warmup);
        assert_eq!(first.acceleration_micro_m_s2, Some([2_000, -1_000, 3_000]));
        let second = processor.process_sample(sample(2, 2_000, [12, 24, 31], [2, 3, 4]));
        assert_eq!(second.status, MotionStatus::Valid);
        assert_eq!(second.acceleration_delta_l1_micro_m_s2, Some(700));
        assert_eq!(second.angular_rate_l1_micro_rad_s, Some(1_800));
        let replay = {
            let mut other = MotionProcessor::new(config()).unwrap();
            let _ = other.process_sample(sample(1, 1_000, [10, 20, 30], [1, 2, 3]));
            other.process_sample(sample(2, 2_000, [12, 24, 31], [2, 3, 4]))
        };
        assert_eq!(second, replay);
    }

    #[test]
    fn invalid_samples_are_preserved_and_reset_history() {
        let mut processor = MotionProcessor::new(config()).unwrap();
        let _ = processor.process_sample(sample(1, 1_000, [0; 3], [0; 3]));
        let mut invalid = sample(2, 2_000, [10; 3], [10; 3]);
        invalid.status = InputStatus::FifoOverrun;
        let result = processor.process_sample(invalid);
        assert_eq!(result.raw, invalid);
        assert_eq!(
            result.status,
            MotionStatus::Unavailable(InputStatus::FifoOverrun)
        );
        assert_eq!(
            processor
                .process_sample(sample(3, 3_000, [0; 3], [0; 3]))
                .status,
            MotionStatus::Warmup
        );
    }

    #[test]
    fn ordering_configuration_and_gap_faults_fail_closed() {
        let mut processor = MotionProcessor::new(config()).unwrap();
        let _ = processor.process_sample(sample(1, 1_000, [0; 3], [0; 3]));
        assert_eq!(
            processor
                .process_sample(sample(1, 2_000, [0; 3], [0; 3]))
                .status,
            MotionStatus::OrderingFault
        );
        let _ = processor.process_sample(sample(1, 1_000, [0; 3], [0; 3]));
        assert_eq!(
            processor
                .process_sample(sample(2, 30_000, [0; 3], [0; 3]))
                .status,
            MotionStatus::SampleGapExceeded
        );
    }

    #[test]
    fn invalid_mounting_and_zero_scale_are_rejected() {
        let mut invalid = config();
        invalid.mounting.sign_for_body_axis[0] = 0;
        assert_eq!(invalid.validate(), Err(MotionConfigError::InvalidAxisSign));
        let mut no_scale = config();
        no_scale.scale.acceleration_micro_m_s2_per_count = 0;
        assert_eq!(no_scale.validate(), Err(MotionConfigError::InvalidScale));
    }
}
