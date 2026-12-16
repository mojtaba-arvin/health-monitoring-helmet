//! Raw-preserving PPG signal and transport quality assessment.
//!
//! All thresholds are supplied by the exact profile/configuration. This module
//! has no sensor-specific defaults and does not derive physiological estimates.

use crate::{InputStatus, SampleCursor};

/// Maximum number of exact saturation codes a profile may declare.
pub const MAX_SATURATION_CODES: usize = 4;
/// Unit used by every raw_count field and raw-count quality metric.
pub const PPG_RAW_UNIT: &str = "adc-counts";
/// Maximum observations accepted in one quality window.
pub const MAX_PPG_WINDOW_SAMPLES: usize = 4096;

/// Provenance attached to each raw observation by the acquisition/session layer.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PpgProvenance {
    /// Stable, non-secret device instance identifier.
    pub device_instance_id: u64,
    /// Exact hardware profile revision.
    pub profile_revision: u32,
    /// Exact driver revision.
    pub driver_revision: u32,
    /// Active acquisition configuration identifier.
    pub configuration_id: u32,
    /// Source monotonic clock identity.
    pub source_clock_id: u32,
    /// Exact calibration record identifier, if one is applicable.
    pub calibration_id: Option<u32>,
}

/// Raw PPG observation. The ADC count and all provenance remain intact.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PpgRawSample {
    /// Per-device timestamp and sequence.
    pub cursor: SampleCursor,
    /// Raw acquisition validity reported by the driver.
    pub status: InputStatus,
    /// Opaque channel identifier from the sensor profile.
    pub channel_id: u8,
    /// Opaque LED slot identifier from the sensor profile.
    pub led_slot_id: u8,
    /// Unconverted ADC count.
    pub raw_count: u32,
    /// Profile, driver, device, configuration and calibration binding.
    pub provenance: PpgProvenance,
}

/// Sensor-specific saturation rule supplied by the profile/configuration.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SaturationRule {
    /// Exact raw codes that indicate clipping for this sensor configuration.
    pub exact_codes: [u32; MAX_SATURATION_CODES],
    /// Number of active entries in exact_codes.
    pub exact_code_count: u8,
    /// Optional lower bound at which this configured sensor is considered clipped.
    pub minimum: Option<u32>,
}

/// Caller-selected flatline rule; no universal amplitude threshold is assumed.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FlatlineRule {
    /// Minimum number of valid observations in the assessed window.
    pub window_samples: u16,
    /// Maximum configured peak-to-peak raw-count span for a flatline.
    pub max_peak_to_peak: u32,
}

/// Complete versioned-by-caller quality thresholds for one acquisition setup.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PpgQualityConfig {
    /// Stable identifier for this exact threshold set.
    pub quality_config_id: u32,
    /// Positive revision of this exact threshold set.
    pub quality_config_version: u32,
    /// Minimum valid observations required for a usable window.
    pub minimum_valid_samples: u16,
    /// Maximum accepted sequence-number delta between adjacent observations.
    pub max_sequence_gap: u64,
    /// Maximum accepted timestamp delta in microseconds.
    pub max_timestamp_gap_us: u64,
    /// Maximum invalid-sample fraction in permille.
    pub max_invalid_permille: u16,
    /// Sensor/profile-specific saturation declaration.
    pub saturation: SaturationRule,
    /// Optional aligned IMU motion threshold in caller-defined Q16 score units.
    pub motion_threshold_q16: Option<u32>,
    /// Optional caller-supplied flatline rule.
    pub flatline: Option<FlatlineRule>,
}

/// Configuration validation errors.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum QualityError {
    /// Required sample count or continuity bounds are zero or out of range.
    InvalidContinuityConfig,
    /// Quality threshold configuration identity is incomplete.
    InvalidConfigIdentity,
    /// Invalid-sample fraction must be in the inclusive range 0..=1000.
    InvalidInvalidFraction,
    /// More saturation codes were supplied than the fixed bounded capacity.
    TooManySaturationCodes,
    /// At least one exact saturation code or threshold must be declared.
    InvalidSaturationRule,
    /// Flatline assessment requires a bounded window of at least two samples.
    InvalidFlatlineWindow,
    /// No observations were supplied for assessment.
    EmptyWindow,
    /// The caller supplied more than the fixed maximum window size.
    WindowTooLarge,
}

impl PpgQualityConfig {
    /// Validate caller-supplied thresholds without adding defaults.
    pub const fn validate(self) -> Result<(), QualityError> {
        if self.quality_config_id == 0 || self.quality_config_version == 0 {
            return Err(QualityError::InvalidConfigIdentity);
        }
        if self.minimum_valid_samples == 0
            || self.minimum_valid_samples as usize > MAX_PPG_WINDOW_SAMPLES
            || self.max_sequence_gap == 0
            || self.max_timestamp_gap_us == 0
        {
            return Err(QualityError::InvalidContinuityConfig);
        }
        if self.max_invalid_permille > 1000 {
            return Err(QualityError::InvalidInvalidFraction);
        }
        if self.saturation.exact_code_count as usize > MAX_SATURATION_CODES {
            return Err(QualityError::TooManySaturationCodes);
        }
        if self.saturation.exact_code_count == 0 && self.saturation.minimum.is_none() {
            return Err(QualityError::InvalidSaturationRule);
        }
        if let Some(rule) = self.flatline {
            if rule.window_samples < 2 || rule.window_samples as usize > MAX_PPG_WINDOW_SAMPLES {
                return Err(QualityError::InvalidFlatlineWindow);
            }
        }
        Ok(())
    }
}

/// Quality state for one raw-observation window.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PpgQualityState {
    /// Too few valid observations to assess this window.
    InsufficientData,
    /// All configured checks passed for the supplied window.
    Good,
    /// The window is retained but has a configured degradation condition.
    Degraded,
    /// Integrity, continuity, provenance or saturation checks failed.
    Invalid,
}

/// Bit flags explaining the quality decision.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PpgQualityFlags(pub u32);

impl PpgQualityFlags {
    /// At least one expected observation was missing.
    pub const MISSING: u32 = 1 << 0;
    /// At least one observation was stale.
    pub const STALE: u32 = 1 << 1;
    /// At least one observation or raw count was saturated.
    pub const SATURATED: u32 = 1 << 2;
    /// At least one observation was invalid or carried a generic fault.
    pub const INVALID_SAMPLE: u32 = 1 << 3;
    /// At least one bus/transport operation failed.
    pub const TRANSPORT_FAULT: u32 = 1 << 4;
    /// At least one sensor-reported device fault occurred.
    pub const DEVICE_FAULT: u32 = 1 << 5;
    /// At least one sensor FIFO overrun occurred.
    pub const FIFO_OVERRUN: u32 = 1 << 6;
    /// Adjacent sequence numbers exceeded the configured gap.
    pub const SEQUENCE_GAP: u32 = 1 << 7;
    /// Adjacent timestamps exceeded the configured gap.
    pub const TIMESTAMP_GAP: u32 = 1 << 8;
    /// Timestamp or sequence ordering did not strictly advance.
    pub const NON_MONOTONIC: u32 = 1 << 9;
    /// Device/profile/driver/configuration/calibration/channel provenance changed.
    pub const MIXED_PROVENANCE: u32 = 1 << 10;
    /// The configured peak-to-peak flatline rule matched.
    pub const FLATLINE: u32 = 1 << 11;
    /// Invalid observations exceeded the configured fraction.
    pub const EXCESSIVE_INVALID: u32 = 1 << 12;
    /// Required device/profile/driver/configuration/clock provenance is incomplete.
    pub const INCOMPLETE_PROVENANCE: u32 = 1 << 13;
    /// Aligned IMU motion exceeded the caller-supplied threshold.
    pub const MOTION_DEGRADED: u32 = 1 << 14;
    /// Motion assessment was configured but no aligned IMU summary was supplied.
    pub const MOTION_UNAVAILABLE: u32 = 1 << 15;

    /// Test whether a flag is present.
    pub const fn contains(self, flag: u32) -> bool {
        self.0 & flag != 0
    }

    fn insert(&mut self, flag: u32) {
        self.0 |= flag;
    }
}

/// Time-aligned IMU motion summary for the exact PPG window.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MotionIndicator {
    /// Device instance that produced the IMU summary.
    pub device_instance_id: u64,
    /// Monotonic clock identity shared with the PPG window.
    pub source_clock_id: u32,
    /// Inclusive start timestamp of the IMU summary window.
    pub window_start_us: u64,
    /// Last timestamp of the IMU summary window.
    pub window_end_us: u64,
    /// Caller-computed motion/noise score in Q16 units.
    pub score_q16: u32,
    /// Revision of the IMU motion summary algorithm.
    pub source_revision: u32,
}

/// Deterministic quality summary. It never mutates or removes the raw samples.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PpgQualityReport {
    /// Exact quality-threshold configuration identifier and revision.
    pub quality_config_id: u32,
    /// Exact quality-threshold configuration revision.
    pub quality_config_version: u32,
    /// Provenance of the first observation in the window.
    pub provenance: PpgProvenance,
    /// Channel represented by the window.
    pub channel_id: u8,
    /// LED slot represented by the window.
    pub led_slot_id: u8,
    /// First source cursor.
    pub window_start: SampleCursor,
    /// Last source cursor.
    pub window_end: SampleCursor,
    /// Total observations supplied by the caller.
    pub total_samples: u32,
    /// Observations with valid status and no configured saturation.
    pub valid_samples: u32,
    /// Observations rejected by status or saturation.
    pub invalid_samples: u32,
    /// Saturated observations, including configured raw-code matches.
    pub saturated_samples: u32,
    /// Missing observations.
    pub missing_samples: u32,
    /// Stale observations.
    pub stale_samples: u32,
    /// FIFO-overrun observations.
    pub fifo_overrun_samples: u32,
    /// Transport-fault observations.
    pub transport_fault_samples: u32,
    /// Device-fault observations.
    pub device_fault_samples: u32,
    /// Adjacent sequence gaps above the configured bound.
    pub sequence_gaps: u32,
    /// Adjacent timestamp gaps above the configured bound.
    pub timestamp_gaps: u32,
    /// Minimum valid raw ADC count, if one exists.
    pub minimum_raw_count: Option<u32>,
    /// Maximum valid raw ADC count, if one exists.
    pub maximum_raw_count: Option<u32>,
    /// Peak-to-peak span of valid raw ADC counts, if one exists.
    pub peak_to_peak_raw_count: Option<u32>,
    /// Aligned IMU motion score, when supplied.
    pub motion_score_q16: Option<u32>,
    /// Revision of the algorithm that produced the motion score.
    pub motion_source_revision: Option<u32>,
    /// Explanation flags.
    pub flags: PpgQualityFlags,
    /// Final configured quality state.
    pub state: PpgQualityState,
}

pub(super) fn is_saturated(raw_count: u32, rule: SaturationRule) -> bool {
    if let Some(minimum) = rule.minimum {
        if raw_count >= minimum {
            return true;
        }
    }
    let count = core::cmp::min(rule.exact_code_count as usize, MAX_SATURATION_CODES);
    let mut index = 0;
    while index < count {
        if raw_count == rule.exact_codes[index] {
            return true;
        }
        index += 1;
    }
    false
}

fn provenance_complete(provenance: PpgProvenance) -> bool {
    provenance.device_instance_id != 0
        && provenance.profile_revision != 0
        && provenance.driver_revision != 0
        && provenance.configuration_id != 0
        && provenance.source_clock_id != 0
}

fn same_source(first: PpgRawSample, current: PpgRawSample) -> bool {
    first.provenance == current.provenance
        && first.channel_id == current.channel_id
        && first.led_slot_id == current.led_slot_id
}

/// Assess one bounded raw-sample window using only caller-supplied thresholds.
///
/// Samples are borrowed immutably. No filtering, calibration, physiology
/// estimation, allocation, or silent sample removal occurs here.
pub fn assess_window(
    samples: &[PpgRawSample],
    config: PpgQualityConfig,
) -> Result<PpgQualityReport, QualityError> {
    assess_window_with_motion(samples, config, None)
}

/// Assess PPG quality with an optional time-aligned IMU motion summary.
///
/// Motion is only classified when the caller configures a threshold. A missing
/// configured motion summary is reported as unavailable, not silently treated
/// as zero motion.
pub fn assess_window_with_motion(
    samples: &[PpgRawSample],
    config: PpgQualityConfig,
    motion: Option<MotionIndicator>,
) -> Result<PpgQualityReport, QualityError> {
    config.validate()?;
    if samples.len() > MAX_PPG_WINDOW_SAMPLES {
        return Err(QualityError::WindowTooLarge);
    }
    let first = match samples.first() {
        Some(sample) => *sample,
        None => return Err(QualityError::EmptyWindow),
    };
    let last = samples
        .last()
        .copied()
        .ok_or(QualityError::EmptyWindow)?;

    let mut report = PpgQualityReport {
        quality_config_id: config.quality_config_id,
        quality_config_version: config.quality_config_version,
        provenance: first.provenance,
        channel_id: first.channel_id,
        led_slot_id: first.led_slot_id,
        window_start: first.cursor,
        window_end: last.cursor,
        total_samples: samples.len() as u32,
        valid_samples: 0,
        invalid_samples: 0,
        saturated_samples: 0,
        missing_samples: 0,
        stale_samples: 0,
        fifo_overrun_samples: 0,
        transport_fault_samples: 0,
        device_fault_samples: 0,
        sequence_gaps: 0,
        timestamp_gaps: 0,
        minimum_raw_count: None,
        maximum_raw_count: None,
        peak_to_peak_raw_count: None,
        motion_score_q16: None,
        motion_source_revision: None,
        flags: PpgQualityFlags(0),
        state: PpgQualityState::InsufficientData,
    };

    let mut previous: Option<PpgRawSample> = None;
    for sample in samples.iter().copied() {
        if !provenance_complete(sample.provenance) {
            report.flags.insert(PpgQualityFlags::INCOMPLETE_PROVENANCE);
        }
        if !same_source(first, sample) {
            report.flags.insert(PpgQualityFlags::MIXED_PROVENANCE);
        }

        if let Some(previous_sample) = previous {
            if sample.cursor.timestamp.0 <= previous_sample.cursor.timestamp.0
                || sample.cursor.sequence.0 <= previous_sample.cursor.sequence.0
            {
                report.flags.insert(PpgQualityFlags::NON_MONOTONIC);
            } else {
                if sample.cursor.sequence.0 - previous_sample.cursor.sequence.0
                    > config.max_sequence_gap
                {
                    report.sequence_gaps += 1;
                    report.flags.insert(PpgQualityFlags::SEQUENCE_GAP);
                }
                if sample.cursor.timestamp.0 - previous_sample.cursor.timestamp.0
                    > config.max_timestamp_gap_us
                {
                    report.timestamp_gaps += 1;
                    report.flags.insert(PpgQualityFlags::TIMESTAMP_GAP);
                }
            }
        }
        previous = Some(sample);

        let saturated = sample.status == InputStatus::Saturated
            || (sample.status == InputStatus::Valid
                && is_saturated(sample.raw_count, config.saturation));
        if saturated {
            report.saturated_samples += 1;
            report.invalid_samples += 1;
            report.flags.insert(PpgQualityFlags::SATURATED);
            continue;
        }

        match sample.status {
            InputStatus::Valid => {
                report.valid_samples += 1;
                report.minimum_raw_count = Some(match report.minimum_raw_count {
                    Some(value) => core::cmp::min(value, sample.raw_count),
                    None => sample.raw_count,
                });
                report.maximum_raw_count = Some(match report.maximum_raw_count {
                    Some(value) => core::cmp::max(value, sample.raw_count),
                    None => sample.raw_count,
                });
            }
            InputStatus::Missing => {
                report.invalid_samples += 1;
                report.missing_samples += 1;
                report.flags.insert(PpgQualityFlags::MISSING);
            }
            InputStatus::Stale => {
                report.invalid_samples += 1;
                report.stale_samples += 1;
                report.flags.insert(PpgQualityFlags::STALE);
            }
            InputStatus::TransportFault => {
                report.invalid_samples += 1;
                report.transport_fault_samples += 1;
                report.flags.insert(PpgQualityFlags::TRANSPORT_FAULT);
            }
            InputStatus::DeviceFault => {
                report.invalid_samples += 1;
                report.device_fault_samples += 1;
                report.flags.insert(PpgQualityFlags::DEVICE_FAULT);
            }
            InputStatus::FifoOverrun => {
                report.invalid_samples += 1;
                report.fifo_overrun_samples += 1;
                report.flags.insert(PpgQualityFlags::FIFO_OVERRUN);
            }
            InputStatus::Fault | InputStatus::Invalid => {
                report.invalid_samples += 1;
                report.flags.insert(PpgQualityFlags::INVALID_SAMPLE);
            }
            InputStatus::Saturated => {
                report.saturated_samples += 1;
                report.invalid_samples += 1;
                report.flags.insert(PpgQualityFlags::SATURATED);
            }
        }
    }

    if let (Some(minimum), Some(maximum)) = (report.minimum_raw_count, report.maximum_raw_count) {
        report.peak_to_peak_raw_count = Some(maximum - minimum);
    }

    match motion {
        Some(indicator) => {
            report.motion_score_q16 = Some(indicator.score_q16);
            report.motion_source_revision = Some(indicator.source_revision);
            if indicator.device_instance_id != first.provenance.device_instance_id
                || indicator.source_clock_id != first.provenance.source_clock_id
                || indicator.window_start_us != first.cursor.timestamp.0
                || indicator.window_end_us != last.cursor.timestamp.0
                || indicator.source_revision == 0
                || indicator.window_end_us <= indicator.window_start_us
            {
                report.flags.insert(PpgQualityFlags::MIXED_PROVENANCE);
            } else if config
                .motion_threshold_q16
                .is_some_and(|threshold| indicator.score_q16 >= threshold)
            {
                report.flags.insert(PpgQualityFlags::MOTION_DEGRADED);
            }
        }
        None if config.motion_threshold_q16.is_some() => {
            report.flags.insert(PpgQualityFlags::MOTION_UNAVAILABLE);
        }
        None => {}
    }

    if let Some(rule) = config.flatline {
        if report.valid_samples >= rule.window_samples as u32
            && report
                .peak_to_peak_raw_count
                .is_some_and(|span| span <= rule.max_peak_to_peak)
        {
            report.flags.insert(PpgQualityFlags::FLATLINE);
        }
    }

    let invalid_permille = (report.invalid_samples as u64 * 1000) / report.total_samples as u64;
    if invalid_permille > config.max_invalid_permille as u64 {
        report.flags.insert(PpgQualityFlags::EXCESSIVE_INVALID);
    }

    if report.flags.contains(PpgQualityFlags::NON_MONOTONIC)
        || report.flags.contains(PpgQualityFlags::MIXED_PROVENANCE)
        || report
            .flags
            .contains(PpgQualityFlags::INCOMPLETE_PROVENANCE)
        || report.flags.contains(PpgQualityFlags::SATURATED)
        || report.flags.contains(PpgQualityFlags::INVALID_SAMPLE)
        || report.flags.contains(PpgQualityFlags::TRANSPORT_FAULT)
        || report.flags.contains(PpgQualityFlags::DEVICE_FAULT)
        || report.flags.contains(PpgQualityFlags::FIFO_OVERRUN)
        || report.flags.contains(PpgQualityFlags::SEQUENCE_GAP)
        || report.flags.contains(PpgQualityFlags::TIMESTAMP_GAP)
        || report.flags.contains(PpgQualityFlags::EXCESSIVE_INVALID)
    {
        report.state = PpgQualityState::Invalid;
    } else if report.valid_samples < config.minimum_valid_samples as u32 {
        report.state = PpgQualityState::InsufficientData;
    } else if report.flags.0 != 0 {
        report.state = PpgQualityState::Degraded;
    } else {
        report.state = PpgQualityState::Good;
    }

    Ok(report)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{SequenceNumber, TimestampMicros};

    fn provenance() -> PpgProvenance {
        PpgProvenance {
            device_instance_id: 7,
            profile_revision: 3,
            driver_revision: 2,
            configuration_id: 86141,
            source_clock_id: 1,
            calibration_id: Some(11),
        }
    }

    fn sample(sequence: u64, timestamp: u64, raw_count: u32, status: InputStatus) -> PpgRawSample {
        PpgRawSample {
            cursor: SampleCursor {
                timestamp: TimestampMicros(timestamp),
                sequence: SequenceNumber(sequence),
            },
            status,
            channel_id: 1,
            led_slot_id: 2,
            raw_count,
            provenance: provenance(),
        }
    }

    fn config() -> PpgQualityConfig {
        PpgQualityConfig {
            quality_config_id: 5,
            quality_config_version: 1,
            minimum_valid_samples: 2,
            max_sequence_gap: 1,
            max_timestamp_gap_us: 2_000,
            max_invalid_permille: 500,
            saturation: SaturationRule {
                exact_codes: [0x7_FFFF, 0, 0, 0],
                exact_code_count: 1,
                minimum: None,
            },
            flatline: None,
            motion_threshold_q16: None,
        }
    }

    #[test]
    fn saturated_raw_samples_are_reported_and_preserved() {
        let samples = [
            sample(1, 1_000, 100, InputStatus::Valid),
            sample(2, 2_000, 0x7_FFFF, InputStatus::Valid),
            sample(3, 3_000, 200, InputStatus::Valid),
        ];
        let report = assess_window(&samples, config()).unwrap();
        assert_eq!(report.state, PpgQualityState::Invalid);
        assert_eq!(report.saturated_samples, 1);
        assert_eq!(report.invalid_samples, 1);
        assert!(report.flags.contains(PpgQualityFlags::SATURATED));
        assert_eq!(samples[1].raw_count, 0x7_FFFF);
        assert_eq!(samples[1].provenance, provenance());
    }

    #[test]
    fn missing_status_is_not_misclassified_by_its_placeholder_raw_code() {
        let missing = sample(1, 1_000, 0x7_FFFF, InputStatus::Missing);
        let report = assess_window(
            &[missing, sample(2, 2_000, 100, InputStatus::Valid)],
            config(),
        )
        .unwrap();
        assert_eq!(report.missing_samples, 1);
        assert_eq!(report.saturated_samples, 0);
        assert!(report.flags.contains(PpgQualityFlags::MISSING));
        assert!(!report.flags.contains(PpgQualityFlags::SATURATED));
    }

    #[test]
    fn missing_stale_and_fifo_faults_remain_distinct() {
        let samples = [
            sample(1, 1_000, 100, InputStatus::Valid),
            sample(2, 2_000, 101, InputStatus::Missing),
            sample(3, 3_000, 102, InputStatus::Stale),
            sample(4, 4_000, 103, InputStatus::FifoOverrun),
        ];
        let report = assess_window(&samples, config()).unwrap();
        assert_eq!(report.missing_samples, 1);
        assert_eq!(report.stale_samples, 1);
        assert_eq!(report.fifo_overrun_samples, 1);
        assert!(report.flags.contains(PpgQualityFlags::MISSING));
        assert!(report.flags.contains(PpgQualityFlags::STALE));
        assert!(report.flags.contains(PpgQualityFlags::FIFO_OVERRUN));
        assert_eq!(report.state, PpgQualityState::Invalid);
    }

    #[test]
    fn sequence_and_timestamp_gaps_are_explicit() {
        let samples = [
            sample(1, 1_000, 100, InputStatus::Valid),
            sample(4, 8_000, 110, InputStatus::Valid),
        ];
        let report = assess_window(&samples, config()).unwrap();
        assert_eq!(report.sequence_gaps, 1);
        assert_eq!(report.timestamp_gaps, 1);
        assert!(report.flags.contains(PpgQualityFlags::SEQUENCE_GAP));
        assert!(report.flags.contains(PpgQualityFlags::TIMESTAMP_GAP));
        assert_eq!(report.state, PpgQualityState::Invalid);
    }

    #[test]
    fn mixed_profile_or_channel_provenance_invalidates_window() {
        let mut second = sample(2, 2_000, 200, InputStatus::Valid);
        second.provenance.profile_revision = 4;
        let samples = [sample(1, 1_000, 100, InputStatus::Valid), second];
        let report = assess_window(&samples, config()).unwrap();
        assert!(report.flags.contains(PpgQualityFlags::MIXED_PROVENANCE));
        assert_eq!(report.state, PpgQualityState::Invalid);
    }

    #[test]
    fn configured_invalid_fraction_limit_fails_window() {
        let samples = [
            sample(1, 1_000, 100, InputStatus::Valid),
            sample(2, 2_000, 200, InputStatus::Missing),
        ];
        let mut configured = config();
        configured.max_invalid_permille = 0;
        let report = assess_window(&samples, configured).unwrap();
        assert!(report.flags.contains(PpgQualityFlags::EXCESSIVE_INVALID));
        assert_eq!(report.state, PpgQualityState::Invalid);
    }

    #[test]
    fn incomplete_device_or_profile_provenance_invalidates_window() {
        let mut incomplete = sample(1, 1_000, 100, InputStatus::Valid);
        incomplete.provenance.source_clock_id = 0;
        let samples = [incomplete, sample(2, 2_000, 200, InputStatus::Valid)];
        let report = assess_window(&samples, config()).unwrap();
        assert!(report
            .flags
            .contains(PpgQualityFlags::INCOMPLETE_PROVENANCE));
        assert_eq!(report.quality_config_id, 5);
        assert_eq!(report.quality_config_version, 1);
        assert_eq!(report.state, PpgQualityState::Invalid);
    }

    #[test]
    fn aligned_motion_context_can_degrade_window_without_dropping_samples() {
        let samples = [
            sample(1, 1_000, 100, InputStatus::Valid),
            sample(2, 2_000, 200, InputStatus::Valid),
        ];
        let mut configured = config();
        configured.motion_threshold_q16 = Some(10_000);
        let motion = MotionIndicator {
            device_instance_id: 7,
            source_clock_id: 1,
            window_start_us: 1_000,
            window_end_us: 2_000,
            score_q16: 12_000,
            source_revision: 3,
        };
        let report = assess_window_with_motion(&samples, configured, Some(motion)).unwrap();
        assert!(report.flags.contains(PpgQualityFlags::MOTION_DEGRADED));
        assert_eq!(report.motion_score_q16, Some(12_000));
        assert_eq!(report.state, PpgQualityState::Degraded);
        assert_eq!(samples[0].raw_count, 100);
        assert_eq!(samples[1].raw_count, 200);
    }

    #[test]
    fn configured_motion_without_aligned_context_is_explicitly_unavailable() {
        let samples = [
            sample(1, 1_000, 100, InputStatus::Valid),
            sample(2, 2_000, 200, InputStatus::Valid),
        ];
        let mut configured = config();
        configured.motion_threshold_q16 = Some(10_000);
        let report = assess_window(&samples, configured).unwrap();
        assert!(report.flags.contains(PpgQualityFlags::MOTION_UNAVAILABLE));
        assert_eq!(report.state, PpgQualityState::Degraded);
    }

    #[test]
    fn motion_context_from_another_device_or_window_is_invalid() {
        let samples = [
            sample(1, 1_000, 100, InputStatus::Valid),
            sample(2, 2_000, 200, InputStatus::Valid),
        ];
        let motion = MotionIndicator {
            device_instance_id: 8,
            source_clock_id: 1,
            window_start_us: 1_000,
            window_end_us: 2_000,
            score_q16: 1,
            source_revision: 3,
        };
        let report = assess_window_with_motion(&samples, config(), Some(motion)).unwrap();
        assert!(report.flags.contains(PpgQualityFlags::MIXED_PROVENANCE));
        assert_eq!(report.state, PpgQualityState::Invalid);
    }

    #[test]
    fn configured_flatline_rule_is_degraded_not_a_diagnosis() {
        let samples = [
            sample(1, 1_000, 100, InputStatus::Valid),
            sample(2, 2_000, 101, InputStatus::Valid),
            sample(3, 3_000, 100, InputStatus::Valid),
        ];
        let mut configured = config();
        configured.flatline = Some(FlatlineRule {
            window_samples: 3,
            max_peak_to_peak: 1,
        });
        let report = assess_window(&samples, configured).unwrap();
        assert!(report.flags.contains(PpgQualityFlags::FLATLINE));
        assert_eq!(report.state, PpgQualityState::Degraded);
    }

    #[test]
    fn invalid_configuration_and_empty_windows_fail_closed() {
        let mut invalid = config();
        invalid.max_invalid_permille = 1001;
        assert_eq!(
            assess_window(&[sample(1, 1, 1, InputStatus::Valid)], invalid),
            Err(QualityError::InvalidInvalidFraction)
        );
        assert_eq!(assess_window(&[], config()), Err(QualityError::EmptyWindow));
        let mut no_saturation_rule = config();
        no_saturation_rule.saturation.exact_code_count = 0;
        no_saturation_rule.saturation.minimum = None;
        assert_eq!(
            assess_window(&[sample(1, 1, 1, InputStatus::Valid)], no_saturation_rule),
            Err(QualityError::InvalidSaturationRule)
        );
        let mut no_config_identity = config();
        no_config_identity.quality_config_id = 0;
        assert_eq!(
            assess_window(&[sample(1, 1, 1, InputStatus::Valid)], no_config_identity),
            Err(QualityError::InvalidConfigIdentity)
        );
    }
}
