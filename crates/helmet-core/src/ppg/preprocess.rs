//! Bounded fixed-point PPG preprocessing with exact provenance binding.
//!
//! FIR coefficients are supplied by the caller and identified by a filter
//! ID/version. Raw samples are copied into every output, including rejected
//! observations; this module never silently drops or rewrites source data.

use super::quality::{
    is_saturated, PpgProvenance, PpgRawSample, SaturationRule, MAX_PPG_WINDOW_SAMPLES,
};
use crate::{validate_observation, InputStatus, SampleCursor};

/// Maximum fixed FIR tap count; no heap allocation is used.
pub const MAX_FIR_TAPS: usize = 16;

/// Explicit FIR configuration for one exact acquisition/calibration context.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FirConfig {
    /// Stable identifier for this coefficient set.
    pub filter_id: u32,
    /// Positive revision of the coefficient set.
    pub filter_version: u32,
    /// Controlled design/configuration record that justifies the coefficients.
    pub coefficient_source_id: u32,
    /// Revision of the controlled coefficient justification record.
    pub coefficient_source_revision: u32,
    /// Acquisition configuration expected by this filter.
    pub configuration_id: u32,
    /// Exact device instance expected by this filter.
    pub device_instance_id: u64,
    /// Exact hardware profile revision expected by this filter.
    pub profile_revision: u32,
    /// Exact driver revision expected by this filter.
    pub driver_revision: u32,
    /// Source monotonic clock identity expected by this filter.
    pub source_clock_id: u32,
    /// Exact channel expected by this filter.
    pub channel_id: u8,
    /// Exact LED slot expected by this filter.
    pub led_slot_id: u8,
    /// Exact calibration binding expected by this filter.
    pub calibration_id: Option<u32>,
    /// Exact sensor-specific saturation rule also used by quality assessment.
    pub saturation: SaturationRule,
    /// Q15 FIR coefficients; tap zero multiplies the newest sample.
    pub coefficients_q15: [i16; MAX_FIR_TAPS],
    /// Number of active coefficients.
    pub tap_count: u8,
}

/// FIR construction and bounded-processing errors.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PreprocessError {
    /// Filter ID/version/configuration/provenance is incomplete.
    InvalidIdentity,
    /// Tap count is outside the bounded supported range.
    InvalidTapCount,
    /// An all-zero coefficient set cannot produce a meaningful filter.
    ZeroCoefficientSet,
    /// At least one exact saturation code or threshold must be declared.
    InvalidSaturationRule,
    /// Output storage is smaller than the supplied raw input slice.
    OutputTooSmall,
    /// The caller supplied more than the fixed maximum window size.
    WindowTooLarge,
}

/// Result state for one preserved raw observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PreprocessStatus {
    /// A fixed-point FIR result is available.
    Filtered,
    /// More raw history is required before the configured FIR can run.
    Warmup,
    /// The original sample carried a non-valid acquisition status.
    RawInvalid,
    /// The sample belongs to a different profile/driver/configuration/calibration.
    ConfigurationMismatch,
    /// Timestamp or sequence ordering failed.
    OrderingFault,
}

/// One output retains the exact raw observation and filter provenance.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ProcessedPpgSample {
    /// Exact source sample; never normalized or overwritten.
    pub raw: PpgRawSample,
    /// FIR accumulator in raw-counts Q15; no floating-point conversion occurs.
    pub filtered_q15: Option<i64>,
    /// Processing result for this raw observation.
    pub status: PreprocessStatus,
    /// Filter identifier and revision used for the result.
    pub filter_id: u32,
    /// Exact filter revision.
    pub filter_version: u32,
    /// Controlled source record and revision for the coefficients.
    pub coefficient_source_id: u32,
    /// Exact revision of the controlled source record.
    pub coefficient_source_revision: u32,
}

/// Stateful, fixed-capacity FIR processor for one exact profile binding.
pub struct PpgPreprocessor {
    config: FirConfig,
    history: [u32; MAX_FIR_TAPS],
    history_head: usize,
    history_len: usize,
    last_cursor: Option<SampleCursor>,
}

impl FirConfig {
    /// Validate the complete filter identity and coefficient set.
    pub const fn validate(self) -> Result<(), PreprocessError> {
        if self.filter_id == 0
            || self.filter_version == 0
            || self.coefficient_source_id == 0
            || self.coefficient_source_revision == 0
            || self.configuration_id == 0
            || self.device_instance_id == 0
            || self.profile_revision == 0
            || self.driver_revision == 0
            || self.source_clock_id == 0
        {
            return Err(PreprocessError::InvalidIdentity);
        }
        if self.saturation.exact_code_count as usize > super::quality::MAX_SATURATION_CODES {
            return Err(PreprocessError::InvalidSaturationRule);
        }
        if self.saturation.exact_code_count == 0 && self.saturation.minimum.is_none() {
            return Err(PreprocessError::InvalidSaturationRule);
        }
        if self.tap_count == 0 || self.tap_count as usize > MAX_FIR_TAPS {
            return Err(PreprocessError::InvalidTapCount);
        }
        let mut index = 0;
        let mut nonzero = false;
        while index < self.tap_count as usize {
            if self.coefficients_q15[index] != 0 {
                nonzero = true;
            }
            index += 1;
        }
        if !nonzero {
            return Err(PreprocessError::ZeroCoefficientSet);
        }
        Ok(())
    }
}

impl PpgPreprocessor {
    /// Construct a filter only from an explicit caller-supplied configuration.
    pub fn new(config: FirConfig) -> Result<Self, PreprocessError> {
        config.validate()?;
        Ok(Self {
            config,
            history: [0; MAX_FIR_TAPS],
            history_head: 0,
            history_len: 0,
            last_cursor: None,
        })
    }

    /// Clear all FIR history and cursor state after a session/configuration break.
    pub fn reset(&mut self) {
        self.history = [0; MAX_FIR_TAPS];
        self.history_head = 0;
        self.history_len = 0;
        self.last_cursor = None;
    }

    fn provenance_matches(&self, provenance: PpgProvenance) -> bool {
        provenance.device_instance_id == self.config.device_instance_id
            && provenance.configuration_id == self.config.configuration_id
            && provenance.profile_revision == self.config.profile_revision
            && provenance.driver_revision == self.config.driver_revision
            && provenance.source_clock_id == self.config.source_clock_id
            && provenance.calibration_id == self.config.calibration_id
    }

    fn output(
        &self,
        raw: PpgRawSample,
        filtered_q15: Option<i64>,
        status: PreprocessStatus,
    ) -> ProcessedPpgSample {
        ProcessedPpgSample {
            raw,
            filtered_q15,
            status,
            filter_id: self.config.filter_id,
            filter_version: self.config.filter_version,
            coefficient_source_id: self.config.coefficient_source_id,
            coefficient_source_revision: self.config.coefficient_source_revision,
        }
    }

    /// Process one raw sample, preserving it even when processing is rejected.
    pub fn process_sample(&mut self, raw: PpgRawSample) -> ProcessedPpgSample {
        if !raw.status.is_usable() || is_saturated(raw.raw_count, self.config.saturation) {
            self.reset();
            return self.output(raw, None, PreprocessStatus::RawInvalid);
        }
        if !self.provenance_matches(raw.provenance)
            || raw.channel_id != self.config.channel_id
            || raw.led_slot_id != self.config.led_slot_id
        {
            self.reset();
            return self.output(raw, None, PreprocessStatus::ConfigurationMismatch);
        }

        if validate_observation(self.last_cursor, raw.cursor, InputStatus::Valid).is_err() {
            self.reset();
            return self.output(raw, None, PreprocessStatus::OrderingFault);
        }

        self.history[self.history_head] = raw.raw_count;
        self.history_head = (self.history_head + 1) % self.config.tap_count as usize;
        self.history_len = core::cmp::min(self.history_len + 1, self.config.tap_count as usize);
        self.last_cursor = Some(raw.cursor);

        if self.history_len < self.config.tap_count as usize {
            return self.output(raw, None, PreprocessStatus::Warmup);
        }

        let mut accumulator = 0_i64;
        let mut tap = 0;
        while tap < self.config.tap_count as usize {
            let history_index = (self.history_head + self.config.tap_count as usize - 1 - tap)
                % self.config.tap_count as usize;
            accumulator +=
                self.history[history_index] as i64 * self.config.coefficients_q15[tap] as i64;
            tap += 1;
        }
        self.output(raw, Some(accumulator), PreprocessStatus::Filtered)
    }

    /// Process a complete caller-bounded window into caller-owned output storage.
    ///
    /// The output has exactly one entry per input sample. A short output slice
    /// is rejected before any filter state is changed.
    pub fn process_window(
        &mut self,
        raw_samples: &[PpgRawSample],
        output: &mut [ProcessedPpgSample],
    ) -> Result<usize, PreprocessError> {
        if raw_samples.len() > MAX_PPG_WINDOW_SAMPLES {
            return Err(PreprocessError::WindowTooLarge);
        }
        if output.len() < raw_samples.len() {
            return Err(PreprocessError::OutputTooSmall);
        }
        for (index, sample) in raw_samples.iter().copied().enumerate() {
            output[index] = self.process_sample(sample);
        }
        Ok(raw_samples.len())
    }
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

    fn config() -> FirConfig {
        FirConfig {
            filter_id: 9,
            filter_version: 2,
            coefficient_source_id: 17,
            coefficient_source_revision: 1,
            configuration_id: 86141,
            device_instance_id: 7,
            profile_revision: 3,
            driver_revision: 2,
            source_clock_id: 1,
            channel_id: 1,
            led_slot_id: 2,
            calibration_id: Some(11),
            saturation: SaturationRule {
                exact_codes: [0x7_FFFF, 0, 0, 0],
                exact_code_count: 1,
                minimum: None,
            },
            coefficients_q15: [16_384, 16_384, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
            tap_count: 2,
        }
    }

    #[test]
    fn fir_is_versioned_fixed_point_and_preserves_raw_provenance() {
        let mut processor = PpgPreprocessor::new(config()).unwrap();
        let first = sample(1, 1_000, 100, InputStatus::Valid);
        let second = sample(2, 2_000, 200, InputStatus::Valid);
        let warmup = processor.process_sample(first);
        let filtered = processor.process_sample(second);
        assert_eq!(warmup.status, PreprocessStatus::Warmup);
        assert_eq!(filtered.status, PreprocessStatus::Filtered);
        assert_eq!(filtered.filtered_q15, Some(4_915_200));
        assert_eq!(filtered.raw, second);
        assert_eq!(filtered.raw.provenance, provenance());
        assert_eq!(filtered.filter_id, 9);
        assert_eq!(filtered.filter_version, 2);
        assert_eq!(filtered.coefficient_source_id, 17);
        assert_eq!(filtered.coefficient_source_revision, 1);
    }

    #[test]
    fn invalid_sample_is_preserved_and_resets_filter_history() {
        let mut processor = PpgPreprocessor::new(config()).unwrap();
        let _ = processor.process_sample(sample(1, 1_000, 100, InputStatus::Valid));
        let invalid = sample(2, 2_000, 0x7_FFFF, InputStatus::Saturated);
        let rejected = processor.process_sample(invalid);
        assert_eq!(rejected.status, PreprocessStatus::RawInvalid);
        assert_eq!(rejected.raw, invalid);
        assert_eq!(rejected.filtered_q15, None);

        let after_gap = processor.process_sample(sample(3, 3_000, 200, InputStatus::Valid));
        assert_eq!(after_gap.status, PreprocessStatus::Warmup);
        assert_eq!(after_gap.filtered_q15, None);
    }

    #[test]
    fn configured_saturation_code_is_not_filtered_when_driver_status_is_valid() {
        let mut processor = PpgPreprocessor::new(config()).unwrap();
        let _ = processor.process_sample(sample(1, 1_000, 100, InputStatus::Valid));
        let saturated = sample(2, 2_000, 0x7_FFFF, InputStatus::Valid);
        let rejected = processor.process_sample(saturated);
        assert_eq!(rejected.status, PreprocessStatus::RawInvalid);
        assert_eq!(rejected.raw, saturated);
        assert_eq!(rejected.filtered_q15, None);
        let next = processor.process_sample(sample(3, 3_000, 200, InputStatus::Valid));
        assert_eq!(next.status, PreprocessStatus::Warmup);
    }

    #[test]
    fn profile_driver_configuration_or_calibration_change_resets_history() {
        let mut processor = PpgPreprocessor::new(config()).unwrap();
        let _ = processor.process_sample(sample(1, 1_000, 100, InputStatus::Valid));
        let mut changed = sample(2, 2_000, 200, InputStatus::Valid);
        changed.provenance.profile_revision = 4;
        let rejected = processor.process_sample(changed);
        assert_eq!(rejected.status, PreprocessStatus::ConfigurationMismatch);
        assert_eq!(rejected.raw, changed);
        let next = processor.process_sample(sample(3, 3_000, 300, InputStatus::Valid));
        assert_eq!(next.status, PreprocessStatus::Warmup);
    }

    #[test]
    fn non_monotonic_input_is_preserved_and_resets_history() {
        let mut processor = PpgPreprocessor::new(config()).unwrap();
        let _ = processor.process_sample(sample(2, 2_000, 100, InputStatus::Valid));
        let reordered = sample(1, 1_000, 200, InputStatus::Valid);
        let rejected = processor.process_sample(reordered);
        assert_eq!(rejected.status, PreprocessStatus::OrderingFault);
        assert_eq!(rejected.raw, reordered);
    }

    #[test]
    fn window_output_is_bounded_and_one_to_one() {
        let mut processor = PpgPreprocessor::new(config()).unwrap();
        let samples = [
            sample(1, 1_000, 100, InputStatus::Valid),
            sample(2, 2_000, 200, InputStatus::Valid),
        ];
        let before = ProcessedPpgSample {
            raw: samples[0],
            filtered_q15: None,
            status: PreprocessStatus::Warmup,
            filter_id: 99,
            filter_version: 99,
            coefficient_source_id: 99,
            coefficient_source_revision: 99,
        };
        let mut too_small = [before];
        assert_eq!(
            processor.process_window(&samples, &mut too_small),
            Err(PreprocessError::OutputTooSmall)
        );
        assert_eq!(too_small[0], before);

        let mut output = [before; 2];
        assert_eq!(processor.process_window(&samples, &mut output), Ok(2));
        assert_eq!(output[0].raw, samples[0]);
        assert_eq!(output[1].raw, samples[1]);
        assert_eq!(output[0].status, PreprocessStatus::Warmup);
        assert_eq!(output[1].status, PreprocessStatus::Filtered);
    }

    #[test]
    fn invalid_filter_configuration_has_no_default_fallback() {
        let mut invalid = config();
        invalid.coefficients_q15 = [0; MAX_FIR_TAPS];
        assert_eq!(
            PpgPreprocessor::new(invalid).err(),
            Some(PreprocessError::ZeroCoefficientSet)
        );
        let mut no_saturation = config();
        no_saturation.saturation.exact_code_count = 0;
        no_saturation.saturation.minimum = None;
        assert_eq!(
            PpgPreprocessor::new(no_saturation).err(),
            Some(PreprocessError::InvalidSaturationRule)
        );
    }
}
