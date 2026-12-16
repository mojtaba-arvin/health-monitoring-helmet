//! Candidate heart-rate estimation over exact, quality-qualified PPG windows.
//!
//! This module reports deterministic pulse-period candidates only. It does
//! not make diagnostic, clinical, worker-safety, or physiological-accuracy
//! claims. All thresholds and validity bounds are supplied by a versioned
//! caller configuration; no sensor or population defaults are embedded.

use super::quality::{
    PpgProvenance, PpgQualityReport, PpgQualityState, PpgRawSample, MAX_PPG_WINDOW_SAMPLES,
};
use crate::{validate_observation, InputStatus, SampleCursor};

/// Maximum number of pulse intervals retained for bounded robust estimation.
pub const MAX_HEART_RATE_INTERVALS: usize = 64;
const MICROBPM_NUMERATOR: u64 = 60_000_000_000;

/// Caller-owned, versioned limits for one exact estimator configuration.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct HeartRateConfig {
    /// Stable identifier for this algorithm/configuration record.
    pub algorithm_id: u32,
    /// Positive algorithm/configuration revision.
    pub algorithm_version: u32,
    /// Minimum number of raw observations in one analysis window.
    pub minimum_window_samples: u16,
    /// Maximum number of raw observations in one analysis window.
    pub maximum_window_samples: u16,
    /// Minimum raw-count rise above the lower adjacent sample for a peak.
    pub minimum_peak_prominence: u32,
    /// Minimum permitted interval between accepted pulse peaks, in microseconds.
    pub minimum_peak_distance_us: u64,
    /// Maximum permitted interval between accepted pulse peaks, in microseconds.
    pub maximum_peak_distance_us: u64,
    /// Minimum number of valid pulse intervals required for an estimate.
    pub minimum_intervals: u8,
    /// Maximum number of intervals retained in the estimate.
    pub maximum_intervals: u8,
    /// Minimum permitted rate in milli-beats per minute.
    pub minimum_rate_millibpm: u32,
    /// Maximum permitted rate in milli-beats per minute.
    pub maximum_rate_millibpm: u32,
    /// Maximum accepted interval spread as permille of the median interval.
    pub maximum_interval_spread_permille: u16,
    /// Maximum spread for a moderate confidence classification.
    pub moderate_confidence_max_spread_permille: u16,
    /// Maximum spread for a high confidence classification.
    pub high_confidence_max_spread_permille: u16,
    /// Minimum interval count for a moderate confidence classification.
    pub moderate_confidence_minimum_intervals: u8,
    /// Minimum interval count for a high confidence classification.
    pub high_confidence_minimum_intervals: u8,
}

impl HeartRateConfig {
    /// Validate every explicit bound before processing any samples.
    pub const fn validate(self) -> Result<(), HeartRateConfigError> {
        if self.algorithm_id == 0 || self.algorithm_version == 0 {
            return Err(HeartRateConfigError::InvalidIdentity);
        }
        if self.minimum_window_samples < 3
            || self.maximum_window_samples < self.minimum_window_samples
            || self.maximum_window_samples as usize > MAX_PPG_WINDOW_SAMPLES
        {
            return Err(HeartRateConfigError::InvalidWindowBounds);
        }
        if self.minimum_peak_prominence == 0
            || self.minimum_peak_distance_us == 0
            || self.maximum_peak_distance_us < self.minimum_peak_distance_us
        {
            return Err(HeartRateConfigError::InvalidPeakBounds);
        }
        if self.minimum_intervals < 2
            || self.maximum_intervals < self.minimum_intervals
            || self.maximum_intervals as usize > MAX_HEART_RATE_INTERVALS
            || self.moderate_confidence_minimum_intervals < self.minimum_intervals
            || self.high_confidence_minimum_intervals < self.moderate_confidence_minimum_intervals
            || self.high_confidence_minimum_intervals > self.maximum_intervals
        {
            return Err(HeartRateConfigError::InvalidIntervalBounds);
        }
        if self.minimum_rate_millibpm == 0
            || self.maximum_rate_millibpm <= self.minimum_rate_millibpm
        {
            return Err(HeartRateConfigError::InvalidRateBounds);
        }
        if self.maximum_interval_spread_permille > 1000
            || self.moderate_confidence_max_spread_permille > self.maximum_interval_spread_permille
            || self.high_confidence_max_spread_permille
                > self.moderate_confidence_max_spread_permille
        {
            return Err(HeartRateConfigError::InvalidVariabilityBounds);
        }
        Ok(())
    }
}

/// Invalid caller configuration; no estimate is produced.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum HeartRateConfigError {
    /// Algorithm identity or revision is missing.
    InvalidIdentity,
    /// Window bounds are inconsistent or exceed fixed capacity.
    InvalidWindowBounds,
    /// Peak prominence or inter-peak timing bounds are invalid.
    InvalidPeakBounds,
    /// Interval count or confidence-count bounds are invalid.
    InvalidIntervalBounds,
    /// Permitted rate bounds are invalid.
    InvalidRateBounds,
    /// Variability/confidence spread bounds are inconsistent.
    InvalidVariabilityBounds,
}

/// Explicit reason why a candidate estimate is unavailable.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum HeartRateUnavailable {
    /// The caller supplied an invalid estimator configuration.
    InvalidConfiguration,
    /// The input window is shorter than the configured minimum.
    WindowTooSmall,
    /// The input window exceeds the configured or fixed maximum.
    WindowTooLarge,
    /// The upstream PPG quality decision is not Good.
    QualityNotGood,
    /// The quality report does not describe this exact input window.
    QualityReportMismatch,
    /// The window is not bound to a calibration record identifier.
    MissingCalibrationBinding,
    /// A sample status, source binding, or monotonic cursor is invalid.
    InvalidSample,
    /// No configured local maxima were detected.
    NoPeaks,
    /// Too few valid pulse intervals were detected.
    InsufficientIntervals,
    /// Pulse interval spread exceeds the configured limit.
    ExcessiveVariability,
    /// The estimated rate is outside the configured validity bounds.
    RateOutsideConfiguredRange,
    /// A bounded integer calculation could not be represented.
    ArithmeticOverflow,
}

/// Qualitative confidence class; it is not a probability.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum HeartRateConfidence {
    /// The estimate meets the strictest configured spread/count limits.
    High,
    /// The estimate meets the configured moderate spread/count limits.
    Moderate,
    /// The estimate is within validity bounds but has weaker repeatability.
    Low,
}

/// Candidate rate and its observed interval-derived uncertainty bounds.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct HeartRateEstimate {
    /// Algorithm identity used for this result.
    pub algorithm_id: u32,
    /// Algorithm revision used for this result.
    pub algorithm_version: u32,
    /// Median pulse rate in milli-beats per minute.
    pub rate_millibpm: u32,
    /// Lower rate bound derived from the longest accepted interval.
    pub minimum_rate_millibpm: u32,
    /// Upper rate bound derived from the shortest accepted interval.
    pub maximum_rate_millibpm: u32,
    /// Maximum absolute distance from the median rate to either bound.
    pub uncertainty_millibpm: u32,
    /// Qualitative repeatability class, not a probability.
    pub confidence: HeartRateConfidence,
    /// Number of pulse intervals used.
    pub interval_count: u8,
    /// Number of candidate intervals rejected by configured timing limits.
    pub rejected_interval_count: u16,
    /// Exact input sample count.
    pub sample_count: u16,
    /// Exact calibration identifier carried by the source provenance.
    pub calibration_id: u32,
    /// Exact PPG source provenance.
    pub provenance: PpgProvenance,
    /// PPG channel represented by this result.
    pub channel_id: u8,
    /// LED slot represented by this result.
    pub led_slot_id: u8,
    /// First source cursor in the assessed window.
    pub window_start: SampleCursor,
    /// Last source cursor in the assessed window.
    pub window_end: SampleCursor,
    /// Exact upstream quality configuration identity.
    pub quality_config_id: u32,
    /// Exact upstream quality configuration revision.
    pub quality_config_version: u32,
    /// Window duration in microseconds.
    pub window_duration_us: u64,
}

/// Estimate a candidate pulse rate from one Good, provenance-bound PPG window.
///
/// Only local maxima meeting the caller's prominence and timing limits are
/// considered. The median accepted interval determines the candidate rate;
/// the shortest/longest accepted intervals define the reported range. The
/// quality report must describe the exact supplied samples, and the source
/// must carry a calibration identifier. The identifier is provenance only:
/// this function does not assert that physical calibration is accepted or
/// that the resulting rate is clinically accurate.
pub fn estimate_heart_rate(
    samples: &[PpgRawSample],
    quality: PpgQualityReport,
    config: HeartRateConfig,
) -> Result<HeartRateEstimate, HeartRateUnavailable> {
    if config.validate().is_err() {
        return Err(HeartRateUnavailable::InvalidConfiguration);
    }
    if samples.len() < config.minimum_window_samples as usize {
        return Err(HeartRateUnavailable::WindowTooSmall);
    }
    if samples.len() > config.maximum_window_samples as usize
        || samples.len() > MAX_PPG_WINDOW_SAMPLES
    {
        return Err(HeartRateUnavailable::WindowTooLarge);
    }
    if quality.state != PpgQualityState::Good || quality.flags.0 != 0 {
        return Err(HeartRateUnavailable::QualityNotGood);
    }

    let first = samples[0];
    let last = samples[samples.len() - 1];
    if quality.total_samples as usize != samples.len()
        || quality.valid_samples as usize != samples.len()
        || quality.invalid_samples != 0
        || quality.window_start != first.cursor
        || quality.window_end != last.cursor
        || quality.provenance != first.provenance
        || quality.channel_id != first.channel_id
        || quality.led_slot_id != first.led_slot_id
        || quality.quality_config_id == 0
        || quality.quality_config_version == 0
    {
        return Err(HeartRateUnavailable::QualityReportMismatch);
    }

    let calibration_id = match first.provenance.calibration_id {
        Some(id) if id != 0 => id,
        _ => return Err(HeartRateUnavailable::MissingCalibrationBinding),
    };

    let mut previous_cursor = None;
    for sample in samples {
        if !sample.status.is_usable()
            || sample.provenance != first.provenance
            || sample.channel_id != first.channel_id
            || sample.led_slot_id != first.led_slot_id
            || validate_observation(previous_cursor, sample.cursor, InputStatus::Valid).is_err()
        {
            return Err(HeartRateUnavailable::InvalidSample);
        }
        previous_cursor = Some(sample.cursor);
    }

    let mut intervals = [0_u64; MAX_HEART_RATE_INTERVALS];
    let mut interval_count = 0_usize;
    let mut rejected_interval_count = 0_u16;
    let mut previous_peak_time = None;

    for index in 1..(samples.len() - 1) {
        let previous = samples[index - 1].raw_count;
        let current = samples[index].raw_count;
        let next = samples[index + 1].raw_count;
        if current <= previous || current < next {
            continue;
        }
        let baseline = if previous < next { previous } else { next };
        if current - baseline < config.minimum_peak_prominence {
            continue;
        }

        let peak_time = samples[index].cursor.timestamp.0;
        if let Some(previous_time) = previous_peak_time {
            let interval = peak_time - previous_time;
            if interval < config.minimum_peak_distance_us {
                continue;
            }
            previous_peak_time = Some(peak_time);
            if interval > config.maximum_peak_distance_us {
                rejected_interval_count = rejected_interval_count.saturating_add(1);
                continue;
            }
            if interval_count < config.maximum_intervals as usize {
                intervals[interval_count] = interval;
                interval_count += 1;
            }
        } else {
            previous_peak_time = Some(peak_time);
        }
    }

    if previous_peak_time.is_none() {
        return Err(HeartRateUnavailable::NoPeaks);
    }
    if interval_count < config.minimum_intervals as usize {
        return Err(HeartRateUnavailable::InsufficientIntervals);
    }

    // Bounded insertion sort keeps the median deterministic without allocation.
    let mut index = 1;
    while index < interval_count {
        let value = intervals[index];
        let mut position = index;
        while position > 0 && intervals[position - 1] > value {
            intervals[position] = intervals[position - 1];
            position -= 1;
        }
        intervals[position] = value;
        index += 1;
    }

    let minimum_interval = intervals[0];
    let maximum_interval = intervals[interval_count - 1];
    let median_interval = if interval_count % 2 == 0 {
        let lower = intervals[interval_count / 2 - 1];
        let upper = intervals[interval_count / 2];
        lower + (upper - lower) / 2
    } else {
        intervals[interval_count / 2]
    };
    if median_interval == 0 {
        return Err(HeartRateUnavailable::ArithmeticOverflow);
    }

    let spread_permille =
        ((maximum_interval - minimum_interval) as u128 * 1000) / median_interval as u128;
    if spread_permille > config.maximum_interval_spread_permille as u128 {
        return Err(HeartRateUnavailable::ExcessiveVariability);
    }
    let spread_permille = spread_permille as u16;

    let rate = MICROBPM_NUMERATOR / median_interval;
    let minimum_rate = MICROBPM_NUMERATOR / maximum_interval;
    let maximum_rate = MICROBPM_NUMERATOR / minimum_interval;
    if rate > u32::MAX as u64 || minimum_rate > u32::MAX as u64 || maximum_rate > u32::MAX as u64 {
        return Err(HeartRateUnavailable::ArithmeticOverflow);
    }
    if rate < config.minimum_rate_millibpm as u64
        || rate > config.maximum_rate_millibpm as u64
        || minimum_rate < config.minimum_rate_millibpm as u64
        || maximum_rate > config.maximum_rate_millibpm as u64
    {
        return Err(HeartRateUnavailable::RateOutsideConfiguredRange);
    }

    let rate = rate as u32;
    let minimum_rate = minimum_rate as u32;
    let maximum_rate = maximum_rate as u32;
    let uncertainty = core::cmp::max(rate - minimum_rate, maximum_rate - rate);
    let confidence = if interval_count >= config.high_confidence_minimum_intervals as usize
        && spread_permille <= config.high_confidence_max_spread_permille
    {
        HeartRateConfidence::High
    } else if interval_count >= config.moderate_confidence_minimum_intervals as usize
        && spread_permille <= config.moderate_confidence_max_spread_permille
    {
        HeartRateConfidence::Moderate
    } else {
        HeartRateConfidence::Low
    };

    Ok(HeartRateEstimate {
        algorithm_id: config.algorithm_id,
        algorithm_version: config.algorithm_version,
        rate_millibpm: rate,
        minimum_rate_millibpm: minimum_rate,
        maximum_rate_millibpm: maximum_rate,
        uncertainty_millibpm: uncertainty,
        confidence,
        interval_count: interval_count as u8,
        rejected_interval_count,
        sample_count: samples.len() as u16,
        calibration_id,
        provenance: first.provenance,
        channel_id: first.channel_id,
        led_slot_id: first.led_slot_id,
        window_start: first.cursor,
        window_end: last.cursor,
        quality_config_id: quality.quality_config_id,
        quality_config_version: quality.quality_config_version,
        window_duration_us: last.cursor.timestamp.0 - first.cursor.timestamp.0,
    })
}

#[cfg(test)]
mod tests {
    use super::super::quality::{assess_window, PpgQualityConfig, SaturationRule};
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

    fn sample(index: usize, raw_count: u32) -> PpgRawSample {
        PpgRawSample {
            cursor: SampleCursor {
                timestamp: TimestampMicros(index as u64 * 100_000),
                sequence: SequenceNumber(index as u64 + 1),
            },
            status: InputStatus::Valid,
            channel_id: 1,
            led_slot_id: 2,
            raw_count,
            provenance: provenance(),
        }
    }

    fn samples() -> [PpgRawSample; 45] {
        let mut values = [sample(0, 10); 45];
        let mut index = 0;
        while index < values.len() {
            values[index] = sample(index, if index % 10 == 2 { 60 } else { 10 });
            index += 1;
        }
        values
    }

    fn quality_config() -> PpgQualityConfig {
        PpgQualityConfig {
            quality_config_id: 5,
            quality_config_version: 1,
            minimum_valid_samples: 2,
            max_sequence_gap: 1,
            max_timestamp_gap_us: 200_000,
            max_invalid_permille: 0,
            saturation: SaturationRule {
                exact_codes: [u32::MAX, 0, 0, 0],
                exact_code_count: 1,
                minimum: None,
            },
            motion_threshold_q16: None,
            flatline: None,
        }
    }

    fn estimator_config() -> HeartRateConfig {
        HeartRateConfig {
            algorithm_id: 31,
            algorithm_version: 1,
            minimum_window_samples: 20,
            maximum_window_samples: 64,
            minimum_peak_prominence: 20,
            minimum_peak_distance_us: 400_000,
            maximum_peak_distance_us: 1_500_000,
            minimum_intervals: 2,
            maximum_intervals: 8,
            minimum_rate_millibpm: 40_000,
            maximum_rate_millibpm: 200_000,
            maximum_interval_spread_permille: 100,
            moderate_confidence_max_spread_permille: 80,
            high_confidence_max_spread_permille: 20,
            moderate_confidence_minimum_intervals: 2,
            high_confidence_minimum_intervals: 4,
        }
    }

    #[test]
    fn test_heart_rate_estimator_synthetic_reference_vectors() {
        let input = samples();
        let quality = assess_window(&input, quality_config()).unwrap();
        let estimate = estimate_heart_rate(&input, quality, estimator_config()).unwrap();
        assert_eq!(estimate.rate_millibpm, 60_000);
        assert_eq!(estimate.minimum_rate_millibpm, 60_000);
        assert_eq!(estimate.maximum_rate_millibpm, 60_000);
        assert_eq!(estimate.uncertainty_millibpm, 0);
        assert_eq!(estimate.confidence, HeartRateConfidence::High);
        assert_eq!(estimate.interval_count, 4);
        assert_eq!(estimate.calibration_id, 11);
        assert_eq!(estimate.window_duration_us, 4_400_000);
        assert_eq!(estimate.quality_config_id, 5);
    }

    #[test]
    fn test_heart_rate_estimator_returns_uncertainty_or_unavailable() {
        let input = samples();
        let quality = assess_window(&input, quality_config()).unwrap();
        let mut config = estimator_config();
        config.maximum_interval_spread_permille = 0;
        config.moderate_confidence_max_spread_permille = 0;
        config.high_confidence_max_spread_permille = 0;
        let mut variable = input;
        variable[12].cursor.timestamp = TimestampMicros(1_250_000);
        let variable_quality = assess_window(&variable, quality_config()).unwrap();
        assert_eq!(
            estimate_heart_rate(&variable, variable_quality, config),
            Err(HeartRateUnavailable::ExcessiveVariability)
        );
        let mut degraded = quality;
        degraded.state = PpgQualityState::Degraded;
        assert_eq!(
            estimate_heart_rate(&input, degraded, estimator_config()),
            Err(HeartRateUnavailable::QualityNotGood)
        );
    }

    #[test]
    fn missing_calibration_and_mixed_provenance_fail_closed() {
        let mut input = samples();
        input[0].provenance.calibration_id = None;
        for sample in input.iter_mut().skip(1) {
            sample.provenance.calibration_id = None;
        }
        let quality = assess_window(&input, quality_config()).unwrap();
        assert_eq!(
            estimate_heart_rate(&input, quality, estimator_config()),
            Err(HeartRateUnavailable::MissingCalibrationBinding)
        );

        let mut mixed = samples();
        mixed[8].provenance.device_instance_id = 8;
        let quality = assess_window(&mixed, quality_config()).unwrap();
        assert_eq!(
            estimate_heart_rate(&mixed, quality, estimator_config()),
            Err(HeartRateUnavailable::QualityNotGood)
        );
    }
    #[test]
    fn invalid_configuration_and_mismatched_quality_report_fail_closed() {
        let input = samples();
        let quality = assess_window(&input, quality_config()).unwrap();
        let mut invalid_config = estimator_config();
        invalid_config.algorithm_id = 0;
        assert_eq!(
            estimate_heart_rate(&input, quality, invalid_config),
            Err(HeartRateUnavailable::InvalidConfiguration)
        );

        let mut mismatched_quality = quality;
        mismatched_quality.window_end.sequence = SequenceNumber(999);
        assert_eq!(
            estimate_heart_rate(&input, mismatched_quality, estimator_config()),
            Err(HeartRateUnavailable::QualityReportMismatch)
        );
    }
}
