//! Constrained dual-channel SpO2 candidate estimation.
//!
//! The estimator requires exact red/infrared channel and LED declarations,
//! a physically accepted sensor-calibration record, and a separately accepted
//! algorithm-tuning record with verified source/dataset provenance. It uses
//! fixed-point arithmetic and bounded windows only. Synthetic fixtures are
//! software tests, not evidence of physiological or clinical accuracy.

use super::quality::{
    PpgProvenance, PpgQualityReport, PpgQualityState, PpgRawSample, MAX_PPG_WINDOW_SAMPLES,
};
use crate::calibration::{
    validate_calibration_record, CalibrationBinding, CalibrationKind, CalibrationRecordRef,
    CalibrationState, UnixTimeSeconds,
};
use crate::{validate_observation, InputStatus, SampleCursor};

const RATIO_Q16_SCALE: u128 = 1 << 16;
const RATIO_Q32_SCALE: i128 = 1_i128 << 32;
const MAX_SPO2_MILLIPERCENT: u32 = 100_000;

/// Exact optical-channel and physical sensor-calibration binding.
///
/// Wavelengths, channel IDs and LED slots are supplied by the accepted profile;
/// the estimator never infers them from a driver or sensor model.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Spo2OpticalBinding<'a> {
    /// Exact profile identifier.
    pub profile_id: &'a str,
    /// Exact profile revision.
    pub profile_revision: u32,
    /// Stable device identifier from the calibration binding.
    pub device_id: &'a str,
    /// Runtime device-instance identifier carried by every raw sample.
    pub device_instance_id: u64,
    /// Exact inspected hardware revision.
    pub hardware_revision: &'a str,
    /// Exact driver catalog identifier.
    pub driver_id: &'a str,
    /// Exact driver version.
    pub driver_version: &'a str,
    /// Runtime driver revision carried by every raw sample.
    pub driver_revision: u32,
    /// Exact acquisition configuration identifier carried by every raw sample.
    pub configuration_id: u32,
    /// SHA-256 of the canonical device/driver configuration.
    pub configuration_sha256: &'a str,
    /// Source monotonic clock identity carried by every raw sample.
    pub source_clock_id: u32,
    /// Numeric calibration reference carried by every raw sample.
    pub calibration_id: u32,
    /// Canonical physical calibration record identifier.
    pub sensor_record_id: &'a str,
    /// Revision of the physical calibration record.
    pub sensor_record_revision: u32,
    /// Profile-declared red optical channel identifier.
    pub red_channel_id: u8,
    /// Profile-declared infrared optical channel identifier.
    pub infrared_channel_id: u8,
    /// Profile-declared red LED slot identifier.
    pub red_led_slot_id: u8,
    /// Profile-declared infrared LED slot identifier.
    pub infrared_led_slot_id: u8,
    /// Profile-declared red emitter wavelength in nanometres.
    pub red_wavelength_nm: u16,
    /// Profile-declared infrared emitter wavelength in nanometres.
    pub infrared_wavelength_nm: u16,
}

/// Resolved fixed-point parameters from one accepted algorithm-tuning record.
///
/// The caller may construct this value only after verifying the canonical
/// artifact digest and its algorithm/source/dataset provenance.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Spo2AlgorithmCalibration<'a> {
    /// Canonical algorithm-tuning record identifier.
    pub record_id: &'a str,
    /// Revision of the algorithm-tuning record.
    pub revision: u32,
    /// Stable algorithm identifier from the record.
    pub algorithm_id: &'a str,
    /// Exact algorithm version from the record.
    pub algorithm_version: &'a str,
    /// SHA-256 of the exact algorithm source.
    pub source_sha256: &'a str,
    /// Non-human reference dataset identifier.
    pub dataset_id: &'a str,
    /// Exact dataset revision.
    pub dataset_revision: &'a str,
    /// SHA-256 of the exact reference dataset.
    pub dataset_sha256: &'a str,
    /// Inclusive lower ratio-of-ratios bound in Q16.
    pub minimum_ratio_q16: u32,
    /// Inclusive upper ratio-of-ratios bound in Q16.
    pub maximum_ratio_q16: u32,
    /// Fixed-point slope in milli-percent per ratio, scaled by 2^16.
    pub slope_millipercent_per_ratio_q16: i32,
    /// Fixed-point calibration offset in milli-percent.
    pub offset_millipercent: i32,
    /// Calibration uncertainty in milli-percent.
    pub uncertainty_millipercent: u32,
}

/// Exact records and trusted time required for a fail-closed estimate.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Spo2CalibrationContext<'a> {
    /// Accepted profile/optical configuration and physical calibration binding.
    pub optical: Spo2OpticalBinding<'a>,
    /// Resolved coefficients and provenance from the algorithm-tuning artifact.
    pub algorithm: Spo2AlgorithmCalibration<'a>,
    /// Accepted physical sensor-calibration record, if resolved.
    pub sensor_record: Option<CalibrationRecordRef<'a>>,
    /// Accepted algorithm-tuning record, if resolved.
    pub algorithm_record: Option<CalibrationRecordRef<'a>>,
    /// Exact expected profile/device/driver/configuration identity.
    pub expected_binding: CalibrationBinding<'a>,
    /// Trusted UTC clock value; missing time fails closed.
    pub now: Option<UnixTimeSeconds>,
}

/// Caller-owned validity limits for one estimator invocation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Spo2Config {
    /// Minimum number of observations required in each optical channel.
    pub minimum_window_samples: u16,
    /// Maximum number of observations accepted in each optical channel.
    pub maximum_window_samples: u16,
    /// Minimum peak-to-peak raw-count modulation required in each channel.
    pub minimum_ac_counts: u32,
    /// Minimum mean raw-count baseline required in each channel.
    pub minimum_dc_counts: u32,
    /// Maximum permitted red/infrared timestamp skew, in microseconds.
    pub maximum_interchannel_timestamp_skew_us: u64,
    /// Maximum permitted absolute red/infrared sequence-number skew.
    pub maximum_interchannel_sequence_skew: u64,
    /// Inclusive lower output bound in milli-percent; not a medical threshold.
    pub minimum_output_millipercent: u32,
    /// Inclusive upper output bound in milli-percent; not a medical threshold.
    pub maximum_output_millipercent: u32,
    /// Maximum accepted calibration uncertainty in milli-percent.
    pub maximum_uncertainty_millipercent: u32,
}

impl Spo2Config {
    /// Validate all explicit limits before processing samples.
    pub const fn validate(self) -> Result<(), Spo2ConfigError> {
        if self.minimum_window_samples < 2
            || self.maximum_window_samples < self.minimum_window_samples
            || self.maximum_window_samples as usize > MAX_PPG_WINDOW_SAMPLES
        {
            return Err(Spo2ConfigError::InvalidWindowBounds);
        }
        if self.minimum_ac_counts == 0 || self.minimum_dc_counts == 0 {
            return Err(Spo2ConfigError::InvalidOpticalSignalBounds);
        }
        if self.maximum_interchannel_timestamp_skew_us == 0 {
            return Err(Spo2ConfigError::InvalidAlignmentBounds);
        }
        if self.minimum_output_millipercent >= self.maximum_output_millipercent
            || self.maximum_output_millipercent > MAX_SPO2_MILLIPERCENT
        {
            return Err(Spo2ConfigError::InvalidOutputBounds);
        }
        if self.maximum_uncertainty_millipercent == 0 {
            return Err(Spo2ConfigError::InvalidUncertaintyBound);
        }
        Ok(())
    }
}

/// Invalid caller-supplied estimator limits.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Spo2ConfigError {
    /// Window bounds are inconsistent or exceed fixed capacity.
    InvalidWindowBounds,
    /// AC/DC minimums must be positive.
    InvalidOpticalSignalBounds,
    /// Inter-channel timestamp alignment must have a positive bound.
    InvalidAlignmentBounds,
    /// Output range must be ordered and remain within the representable 0..=100% domain.
    InvalidOutputBounds,
    /// Maximum uncertainty must be positive.
    InvalidUncertaintyBound,
}

/// Explicit reason why a candidate SpO2 estimate is unavailable.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Spo2Unavailable {
    /// Caller-supplied estimator limits are invalid.
    InvalidConfiguration,
    /// A complete optical and calibration context was not supplied.
    MissingCalibrationContext,
    /// No trusted UTC time was supplied.
    ClockUnavailable,
    /// The physical sensor-calibration record is missing.
    MissingSensorCalibrationRecord,
    /// The algorithm-tuning record is missing.
    MissingAlgorithmCalibrationRecord,
    /// The physical calibration is not accepted or does not match the exact binding.
    SensorCalibrationIneligible,
    /// The algorithm-tuning record is not accepted or does not match the exact binding.
    AlgorithmCalibrationIneligible,
    /// Calibration metadata, coefficients, wavelengths or channel declarations are malformed.
    InvalidCalibrationBinding,
    /// The source PPG windows are shorter than the configured minimum.
    WindowTooSmall,
    /// The source PPG windows exceed the configured or fixed maximum.
    WindowTooLarge,
    /// One or both upstream quality decisions are not Good.
    QualityNotGood,
    /// A quality report does not describe its exact input channel window.
    QualityReportMismatch,
    /// Red and infrared channel windows do not share the exact device/configuration source.
    MixedSourceProvenance,
    /// The observed channels or LED slots differ from the accepted optical profile.
    OpticalBindingMismatch,
    /// Red and infrared observations are not aligned within the declared time/sequence bounds.
    ChannelsNotAligned,
    /// A raw observation is invalid or its per-channel cursor is not monotonic.
    InvalidSample,
    /// A channel's mean raw-count baseline is below the configured minimum.
    InsufficientOpticalBaseline,
    /// A channel's raw-count modulation is below the configured minimum.
    InsufficientOpticalModulation,
    /// The fixed-point ratio-of-ratios is outside the exact calibration range.
    RatioOutsideCalibrationRange,
    /// The calibrated candidate is outside the configured output range.
    EstimateOutsideConfiguredRange,
    /// The algorithm calibration uncertainty exceeds the configured maximum.
    UncertaintyExceedsLimit,
    /// The uncertainty interval exceeds the representable 0..=100% output domain.
    UncertaintyOutsideRepresentableRange,
    /// A bounded integer operation could not be represented.
    ArithmeticOverflow,
}

/// Candidate estimate and its exact source/calibration provenance.
///
/// The output is a calibrated software candidate, not a medical or clinical
/// interpretation. Its uncertainty is copied from the accepted algorithm
/// calibration artifact; it is not inferred from synthetic test accuracy.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Spo2Estimate<'a> {
    /// Candidate value in milli-percent (for example, 98_000 represents 98.000%).
    pub spo2_millipercent: u32,
    /// Lower bound from the accepted algorithm calibration uncertainty.
    pub minimum_spo2_millipercent: u32,
    /// Upper bound from the accepted algorithm calibration uncertainty.
    pub maximum_spo2_millipercent: u32,
    /// Calibration uncertainty in milli-percent.
    pub uncertainty_millipercent: u32,
    /// Measured ratio-of-ratios in Q16.
    pub ratio_q16: u32,
    /// Red channel peak-to-peak raw-count modulation.
    pub red_ac_counts: u32,
    /// Infrared channel peak-to-peak raw-count modulation.
    pub infrared_ac_counts: u32,
    /// Red channel mean raw ADC count.
    pub red_dc_counts: u32,
    /// Infrared channel mean raw ADC count.
    pub infrared_dc_counts: u32,
    /// Exact physical calibration record identifier.
    pub sensor_calibration_record_id: &'a str,
    /// Physical calibration record revision.
    pub sensor_calibration_revision: u32,
    /// Numeric calibration identifier carried by the raw observations.
    pub calibration_id: u32,
    /// Exact algorithm-tuning record identifier.
    pub algorithm_tuning_record_id: &'a str,
    /// Algorithm-tuning record revision.
    pub algorithm_tuning_revision: u32,
    /// Exact algorithm identifier.
    pub algorithm_id: &'a str,
    /// Exact algorithm version.
    pub algorithm_version: &'a str,
    /// SHA-256 of the exact algorithm source.
    pub algorithm_source_sha256: &'a str,
    /// Non-human reference dataset identifier.
    pub dataset_id: &'a str,
    /// Exact reference dataset revision.
    pub dataset_revision: &'a str,
    /// SHA-256 of the exact non-human reference dataset.
    pub dataset_sha256: &'a str,
    /// Exact profile identifier.
    pub profile_id: &'a str,
    /// Exact profile revision.
    pub profile_revision: u32,
    /// Stable device identifier from the calibration binding.
    pub device_id: &'a str,
    /// Exact inspected hardware revision.
    pub hardware_revision: &'a str,
    /// Exact driver catalog identifier.
    pub driver_id: &'a str,
    /// Exact driver version.
    pub driver_version: &'a str,
    /// SHA-256 of the exact device/driver configuration.
    pub configuration_sha256: &'a str,
    /// Exact red wavelength declared by the profile.
    pub red_wavelength_nm: u16,
    /// Exact infrared wavelength declared by the profile.
    pub infrared_wavelength_nm: u16,
    /// Exact red channel identifier.
    pub red_channel_id: u8,
    /// Exact infrared channel identifier.
    pub infrared_channel_id: u8,
    /// Exact red LED slot identifier.
    pub red_led_slot_id: u8,
    /// Exact infrared LED slot identifier.
    pub infrared_led_slot_id: u8,
    /// Device-instance provenance.
    pub provenance: PpgProvenance,
    /// Exact PPG quality configuration identity.
    pub quality_config_id: u32,
    /// Exact PPG quality configuration revision.
    pub quality_config_version: u32,
    /// Number of observations in each optical channel window.
    pub sample_count_per_channel: u16,
    /// Earliest source cursor across both channel windows.
    pub window_start: SampleCursor,
    /// Latest source cursor across both channel windows.
    pub window_end: SampleCursor,
    /// Duration across the paired channel window in microseconds.
    pub window_duration_us: u64,
}

/// Estimate a constrained SpO2 candidate from paired red/infrared PPG windows.
///
/// Both channel windows must be Good, exact-provenance, monotonic and aligned.
/// The profile supplies wavelengths, channel/LED mappings and configuration
/// identity. The physical calibration record is checked by the core lifecycle
/// validator; a separate accepted ALGORITHM_TUNING record supplies coefficients
/// and a non-human dataset digest. No coefficient or optical mapping is inferred.
pub fn estimate_spo2<'a>(
    red_samples: &[PpgRawSample],
    infrared_samples: &[PpgRawSample],
    red_quality: PpgQualityReport,
    infrared_quality: PpgQualityReport,
    context: Option<Spo2CalibrationContext<'a>>,
    config: Spo2Config,
) -> Result<Spo2Estimate<'a>, Spo2Unavailable> {
    if config.validate().is_err() {
        return Err(Spo2Unavailable::InvalidConfiguration);
    }
    let context = context.ok_or(Spo2Unavailable::MissingCalibrationContext)?;
    let now = context.now.ok_or(Spo2Unavailable::ClockUnavailable)?;
    let optical = context.optical;
    let algorithm = context.algorithm;

    if !valid_identifier(optical.profile_id)
        || !valid_identifier(optical.device_id)
        || !valid_identifier(optical.hardware_revision)
        || !valid_identifier(optical.driver_id)
        || !valid_identifier(optical.driver_version)
        || !valid_identifier(optical.sensor_record_id)
        || !valid_sha256(optical.configuration_sha256)
        || optical.profile_revision == 0
        || optical.device_instance_id == 0
        || optical.driver_revision == 0
        || optical.configuration_id == 0
        || optical.source_clock_id == 0
        || optical.calibration_id == 0
        || optical.sensor_record_revision == 0
        || optical.red_channel_id == 0
        || optical.infrared_channel_id == 0
        || optical.red_channel_id == optical.infrared_channel_id
        || optical.red_led_slot_id == 0
        || optical.infrared_led_slot_id == 0
        || optical.red_led_slot_id == optical.infrared_led_slot_id
        || optical.red_wavelength_nm == 0
        || optical.infrared_wavelength_nm == 0
        || optical.red_wavelength_nm == optical.infrared_wavelength_nm
        || optical.profile_id != context.expected_binding.profile_id
        || optical.profile_revision != context.expected_binding.profile_revision
        || optical.device_id != context.expected_binding.device_id
        || optical.hardware_revision != context.expected_binding.hardware_revision
        || optical.driver_id != context.expected_binding.driver_id
        || optical.driver_version != context.expected_binding.driver_version
        || optical.configuration_sha256 != context.expected_binding.configuration_sha256
    {
        return Err(Spo2Unavailable::InvalidCalibrationBinding);
    }

    if !valid_identifier(algorithm.record_id)
        || algorithm.revision == 0
        || !valid_identifier(algorithm.algorithm_id)
        || !valid_identifier(algorithm.algorithm_version)
        || !valid_sha256(algorithm.source_sha256)
        || !valid_identifier(algorithm.dataset_id)
        || !valid_identifier(algorithm.dataset_revision)
        || !valid_sha256(algorithm.dataset_sha256)
        || algorithm.minimum_ratio_q16 == 0
        || algorithm.maximum_ratio_q16 <= algorithm.minimum_ratio_q16
        || algorithm.slope_millipercent_per_ratio_q16 == 0
        || algorithm.uncertainty_millipercent == 0
    {
        return Err(Spo2Unavailable::InvalidCalibrationBinding);
    }

    let sensor_record = context
        .sensor_record
        .ok_or(Spo2Unavailable::MissingSensorCalibrationRecord)?;
    if sensor_record.record_id != optical.sensor_record_id
        || sensor_record.revision != optical.sensor_record_revision
        || validate_calibration_record(Some(sensor_record), context.expected_binding, Some(now))
            .is_err()
    {
        return Err(Spo2Unavailable::SensorCalibrationIneligible);
    }

    let algorithm_record = context
        .algorithm_record
        .ok_or(Spo2Unavailable::MissingAlgorithmCalibrationRecord)?;
    if algorithm_record.record_id != algorithm.record_id
        || algorithm_record.revision != algorithm.revision
        || algorithm_record.kind != CalibrationKind::AlgorithmTuning
        || algorithm_record.state != CalibrationState::Accepted
        || algorithm_record.binding != context.expected_binding
        || !algorithm_record.provenance_verified
        || algorithm_record.performed_at.0 > now.0
        || algorithm_record.valid_from.0 < algorithm_record.performed_at.0
        || algorithm_record.valid_until.0 <= algorithm_record.valid_from.0
        || now.0 < algorithm_record.valid_from.0
        || now.0 >= algorithm_record.valid_until.0
    {
        return Err(Spo2Unavailable::AlgorithmCalibrationIneligible);
    }

    if red_samples.len() < config.minimum_window_samples as usize
        || infrared_samples.len() < config.minimum_window_samples as usize
    {
        return Err(Spo2Unavailable::WindowTooSmall);
    }
    if red_samples.len() > config.maximum_window_samples as usize
        || infrared_samples.len() > config.maximum_window_samples as usize
        || red_samples.len() > MAX_PPG_WINDOW_SAMPLES
        || infrared_samples.len() > MAX_PPG_WINDOW_SAMPLES
    {
        return Err(Spo2Unavailable::WindowTooLarge);
    }
    if red_samples.len() != infrared_samples.len() {
        return Err(Spo2Unavailable::ChannelsNotAligned);
    }

    let provenance = red_samples[0].provenance;
    if infrared_samples[0].provenance != provenance
        || provenance.device_instance_id != optical.device_instance_id
        || provenance.profile_revision != optical.profile_revision
        || provenance.driver_revision != optical.driver_revision
        || provenance.configuration_id != optical.configuration_id
        || provenance.source_clock_id != optical.source_clock_id
        || provenance.calibration_id != Some(optical.calibration_id)
    {
        return Err(Spo2Unavailable::MixedSourceProvenance);
    }

    validate_channel_window(
        red_samples,
        red_quality,
        optical.red_channel_id,
        optical.red_led_slot_id,
        provenance,
    )?;
    validate_channel_window(
        infrared_samples,
        infrared_quality,
        optical.infrared_channel_id,
        optical.infrared_led_slot_id,
        provenance,
    )?;

    if red_quality.quality_config_id != infrared_quality.quality_config_id
        || red_quality.quality_config_version != infrared_quality.quality_config_version
    {
        return Err(Spo2Unavailable::QualityReportMismatch);
    }

    for (red, infrared) in red_samples.iter().zip(infrared_samples.iter()) {
        if red.cursor.timestamp.0.abs_diff(infrared.cursor.timestamp.0)
            > config.maximum_interchannel_timestamp_skew_us
            || red.cursor.sequence.0.abs_diff(infrared.cursor.sequence.0)
                > config.maximum_interchannel_sequence_skew
        {
            return Err(Spo2Unavailable::ChannelsNotAligned);
        }
    }

    let (red_dc, red_ac) = channel_mean_and_span(red_samples)?;
    let (infrared_dc, infrared_ac) = channel_mean_and_span(infrared_samples)?;
    if red_dc < config.minimum_dc_counts || infrared_dc < config.minimum_dc_counts {
        return Err(Spo2Unavailable::InsufficientOpticalBaseline);
    }
    if red_ac < config.minimum_ac_counts || infrared_ac < config.minimum_ac_counts {
        return Err(Spo2Unavailable::InsufficientOpticalModulation);
    }

    let denominator = (red_dc as u128) * (infrared_ac as u128);
    if denominator == 0 {
        return Err(Spo2Unavailable::InsufficientOpticalModulation);
    }
    let numerator = (red_ac as u128) * (infrared_dc as u128) * RATIO_Q16_SCALE;
    let ratio = numerator / denominator;
    if ratio > u32::MAX as u128 {
        return Err(Spo2Unavailable::ArithmeticOverflow);
    }
    let ratio_q16 = ratio as u32;
    if ratio_q16 < algorithm.minimum_ratio_q16 || ratio_q16 > algorithm.maximum_ratio_q16 {
        return Err(Spo2Unavailable::RatioOutsideCalibrationRange);
    }

    let calibrated_delta =
        (algorithm.slope_millipercent_per_ratio_q16 as i128 * ratio_q16 as i128) / RATIO_Q32_SCALE;
    let estimate = algorithm.offset_millipercent as i128 + calibrated_delta;
    if estimate < 0
        || estimate > MAX_SPO2_MILLIPERCENT as i128
        || estimate < config.minimum_output_millipercent as i128
        || estimate > config.maximum_output_millipercent as i128
    {
        return Err(Spo2Unavailable::EstimateOutsideConfiguredRange);
    }
    if algorithm.uncertainty_millipercent > config.maximum_uncertainty_millipercent {
        return Err(Spo2Unavailable::UncertaintyExceedsLimit);
    }

    let minimum = estimate - algorithm.uncertainty_millipercent as i128;
    let maximum = estimate + algorithm.uncertainty_millipercent as i128;
    if minimum < 0 || maximum > MAX_SPO2_MILLIPERCENT as i128 {
        return Err(Spo2Unavailable::UncertaintyOutsideRepresentableRange);
    }

    let first_red = red_samples[0].cursor;
    let first_infrared = infrared_samples[0].cursor;
    let last_red = red_samples[red_samples.len() - 1].cursor;
    let last_infrared = infrared_samples[infrared_samples.len() - 1].cursor;
    let window_start = if first_red.timestamp.0 <= first_infrared.timestamp.0 {
        first_red
    } else {
        first_infrared
    };
    let window_end = if last_red.timestamp.0 >= last_infrared.timestamp.0 {
        last_red
    } else {
        last_infrared
    };

    Ok(Spo2Estimate {
        spo2_millipercent: estimate as u32,
        minimum_spo2_millipercent: minimum as u32,
        maximum_spo2_millipercent: maximum as u32,
        uncertainty_millipercent: algorithm.uncertainty_millipercent,
        ratio_q16,
        red_ac_counts: red_ac,
        infrared_ac_counts: infrared_ac,
        red_dc_counts: red_dc,
        infrared_dc_counts: infrared_dc,
        sensor_calibration_record_id: sensor_record.record_id,
        sensor_calibration_revision: sensor_record.revision,
        calibration_id: optical.calibration_id,
        algorithm_tuning_record_id: algorithm_record.record_id,
        algorithm_tuning_revision: algorithm_record.revision,
        algorithm_id: algorithm.algorithm_id,
        algorithm_version: algorithm.algorithm_version,
        algorithm_source_sha256: algorithm.source_sha256,
        dataset_id: algorithm.dataset_id,
        dataset_revision: algorithm.dataset_revision,
        dataset_sha256: algorithm.dataset_sha256,
        profile_id: optical.profile_id,
        profile_revision: optical.profile_revision,
        device_id: optical.device_id,
        hardware_revision: optical.hardware_revision,
        driver_id: optical.driver_id,
        driver_version: optical.driver_version,
        configuration_sha256: optical.configuration_sha256,
        red_wavelength_nm: optical.red_wavelength_nm,
        infrared_wavelength_nm: optical.infrared_wavelength_nm,
        red_channel_id: optical.red_channel_id,
        infrared_channel_id: optical.infrared_channel_id,
        red_led_slot_id: optical.red_led_slot_id,
        infrared_led_slot_id: optical.infrared_led_slot_id,
        provenance,
        quality_config_id: red_quality.quality_config_id,
        quality_config_version: red_quality.quality_config_version,
        sample_count_per_channel: red_samples.len() as u16,
        window_start,
        window_end,
        window_duration_us: window_end.timestamp.0 - window_start.timestamp.0,
    })
}

fn validate_channel_window(
    samples: &[PpgRawSample],
    quality: PpgQualityReport,
    expected_channel_id: u8,
    expected_led_slot_id: u8,
    provenance: PpgProvenance,
) -> Result<(), Spo2Unavailable> {
    if samples[0].channel_id != expected_channel_id
        || samples[0].led_slot_id != expected_led_slot_id
    {
        return Err(Spo2Unavailable::OpticalBindingMismatch);
    }
    if quality.state != PpgQualityState::Good || quality.flags.0 != 0 {
        return Err(Spo2Unavailable::QualityNotGood);
    }
    let first = samples[0];
    let last = samples[samples.len() - 1];
    if quality.total_samples as usize != samples.len()
        || quality.valid_samples as usize != samples.len()
        || quality.invalid_samples != 0
        || quality.window_start != first.cursor
        || quality.window_end != last.cursor
        || quality.provenance != provenance
        || quality.channel_id != expected_channel_id
        || quality.led_slot_id != expected_led_slot_id
        || quality.quality_config_id == 0
        || quality.quality_config_version == 0
    {
        return Err(Spo2Unavailable::QualityReportMismatch);
    }

    let mut previous_cursor = None;
    for sample in samples {
        if sample.status != InputStatus::Valid
            || sample.provenance != provenance
            || sample.channel_id != expected_channel_id
            || sample.led_slot_id != expected_led_slot_id
            || validate_observation(previous_cursor, sample.cursor, InputStatus::Valid).is_err()
        {
            return Err(Spo2Unavailable::InvalidSample);
        }
        previous_cursor = Some(sample.cursor);
    }
    Ok(())
}

fn channel_mean_and_span(samples: &[PpgRawSample]) -> Result<(u32, u32), Spo2Unavailable> {
    let mut sum = 0_u128;
    let mut minimum = u32::MAX;
    let mut maximum = 0_u32;
    for sample in samples {
        sum += sample.raw_count as u128;
        minimum = core::cmp::min(minimum, sample.raw_count);
        maximum = core::cmp::max(maximum, sample.raw_count);
    }
    let mean = sum / samples.len() as u128;
    if mean > u32::MAX as u128 {
        return Err(Spo2Unavailable::ArithmeticOverflow);
    }
    Ok((mean as u32, maximum - minimum))
}

fn valid_identifier(value: &str) -> bool {
    !value.trim().is_empty() && value.trim() == value && value != "UNSET" && value != "UNKNOWN"
}

fn valid_sha256(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
}

#[cfg(test)]
mod tests {
    use super::super::quality::{assess_window, PpgQualityConfig, SaturationRule};
    use super::*;
    use crate::calibration::{
        CalibrationBinding, CalibrationKind, CalibrationRecordRef, CalibrationState,
        UnixTimeSeconds,
    };
    use crate::{SequenceNumber, TimestampMicros};

    const PROFILE_SHA: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const CONFIG_SHA: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
    const SOURCE_SHA: &str = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc";
    const DATASET_SHA: &str = "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd";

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

    fn sample(
        _index: usize,
        channel: u8,
        led: u8,
        raw: u32,
        sequence: u64,
        timestamp: u64,
    ) -> PpgRawSample {
        PpgRawSample {
            cursor: SampleCursor {
                timestamp: TimestampMicros(timestamp),
                sequence: SequenceNumber(sequence),
            },
            status: InputStatus::Valid,
            channel_id: channel,
            led_slot_id: led,
            raw_count: raw,
            provenance: provenance(),
        }
    }

    fn red_samples() -> [PpgRawSample; 32] {
        let mut values = [sample(0, 1, 1, 1_000, 1, 0); 32];
        for (index, value) in values.iter_mut().enumerate() {
            *value = sample(
                index,
                1,
                1,
                if index % 4 == 1 { 1_100 } else { 1_000 },
                (index * 2 + 1) as u64,
                index as u64 * 100_000,
            );
        }
        values
    }

    fn infrared_samples() -> [PpgRawSample; 32] {
        let mut values = [sample(0, 2, 2, 2_000, 2, 1_000); 32];
        for (index, value) in values.iter_mut().enumerate() {
            *value = sample(
                index,
                2,
                2,
                if index % 4 == 1 { 2_100 } else { 2_000 },
                (index * 2 + 2) as u64,
                index as u64 * 100_000 + 1_000,
            );
        }
        values
    }

    fn quality_config() -> PpgQualityConfig {
        PpgQualityConfig {
            quality_config_id: 5,
            quality_config_version: 1,
            minimum_valid_samples: 2,
            max_sequence_gap: 2,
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

    fn config() -> Spo2Config {
        Spo2Config {
            minimum_window_samples: 16,
            maximum_window_samples: 64,
            minimum_ac_counts: 50,
            minimum_dc_counts: 100,
            maximum_interchannel_timestamp_skew_us: 5_000,
            maximum_interchannel_sequence_skew: 1,
            minimum_output_millipercent: 0,
            maximum_output_millipercent: 100_000,
            maximum_uncertainty_millipercent: 1_000,
        }
    }

    fn binding() -> CalibrationBinding<'static> {
        CalibrationBinding {
            profile_id: "helmet.reference",
            profile_revision: 3,
            profile_sha256: PROFILE_SHA,
            device_id: "ppg-primary",
            hardware_revision: "REV-A",
            driver_id: "max86141",
            driver_version: "0.1.0",
            configuration_sha256: CONFIG_SHA,
        }
    }

    fn optical() -> Spo2OpticalBinding<'static> {
        Spo2OpticalBinding {
            profile_id: "helmet.reference",
            profile_revision: 3,
            device_id: "ppg-primary",
            device_instance_id: 7,
            hardware_revision: "REV-A",
            driver_id: "max86141",
            driver_version: "0.1.0",
            driver_revision: 2,
            configuration_id: 86141,
            configuration_sha256: CONFIG_SHA,
            source_clock_id: 1,
            calibration_id: 11,
            sensor_record_id: "calibration.ppg-primary.1",
            sensor_record_revision: 1,
            red_channel_id: 1,
            infrared_channel_id: 2,
            red_led_slot_id: 1,
            infrared_led_slot_id: 2,
            red_wavelength_nm: 660,
            infrared_wavelength_nm: 940,
        }
    }

    fn algorithm() -> Spo2AlgorithmCalibration<'static> {
        Spo2AlgorithmCalibration {
            record_id: "algorithm.spo2.max86141.synthetic",
            revision: 1,
            algorithm_id: "spo2-ratio-candidate",
            algorithm_version: "1.0.0",
            source_sha256: SOURCE_SHA,
            dataset_id: "synthetic-red-ir-reference",
            dataset_revision: "1",
            dataset_sha256: DATASET_SHA,
            minimum_ratio_q16: 65_536,
            maximum_ratio_q16: 196_608,
            slope_millipercent_per_ratio_q16: -655_360_000,
            offset_millipercent: 100_000,
            uncertainty_millipercent: 500,
        }
    }

    fn sensor_record() -> CalibrationRecordRef<'static> {
        CalibrationRecordRef {
            record_id: "calibration.ppg-primary.1",
            revision: 1,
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

    fn algorithm_record() -> CalibrationRecordRef<'static> {
        CalibrationRecordRef {
            record_id: "algorithm.spo2.max86141.synthetic",
            revision: 1,
            kind: CalibrationKind::AlgorithmTuning,
            state: CalibrationState::Accepted,
            binding: binding(),
            performed_at: UnixTimeSeconds(850_000),
            valid_from: UnixTimeSeconds(900_000),
            valid_until: UnixTimeSeconds(1_100_000),
            instrument_valid_until: None,
            instrument_calibration_verified: false,
            provenance_verified: true,
        }
    }

    fn context() -> Spo2CalibrationContext<'static> {
        Spo2CalibrationContext {
            optical: optical(),
            algorithm: algorithm(),
            sensor_record: Some(sensor_record()),
            algorithm_record: Some(algorithm_record()),
            expected_binding: binding(),
            now: Some(UnixTimeSeconds(1_000_000)),
        }
    }

    fn qualities(
        red: &[PpgRawSample],
        infrared: &[PpgRawSample],
    ) -> (PpgQualityReport, PpgQualityReport) {
        (
            assess_window(red, quality_config()).unwrap(),
            assess_window(infrared, quality_config()).unwrap(),
        )
    }

    #[test]
    fn test_spo2_requires_declared_channels_and_calibration() {
        let red = red_samples();
        let infrared = infrared_samples();
        let (red_quality, infrared_quality) = qualities(&red, &infrared);
        assert_eq!(
            estimate_spo2(
                &red,
                &infrared,
                red_quality,
                infrared_quality,
                None,
                config()
            ),
            Err(Spo2Unavailable::MissingCalibrationContext)
        );

        let mut missing_sensor = context();
        missing_sensor.sensor_record = None;
        assert_eq!(
            estimate_spo2(
                &red,
                &infrared,
                red_quality,
                infrared_quality,
                Some(missing_sensor),
                config()
            ),
            Err(Spo2Unavailable::MissingSensorCalibrationRecord)
        );

        let mut missing_algorithm = context();
        missing_algorithm.algorithm_record = None;
        assert_eq!(
            estimate_spo2(
                &red,
                &infrared,
                red_quality,
                infrared_quality,
                Some(missing_algorithm),
                config()
            ),
            Err(Spo2Unavailable::MissingAlgorithmCalibrationRecord)
        );

        let mut undeclared = context();
        undeclared.optical.red_channel_id = 9;
        assert_eq!(
            estimate_spo2(
                &red,
                &infrared,
                red_quality,
                infrared_quality,
                Some(undeclared),
                config()
            ),
            Err(Spo2Unavailable::OpticalBindingMismatch)
        );

        let mut revoked_sensor = context();
        let mut sensor_record = sensor_record();
        sensor_record.state = CalibrationState::Revoked;
        revoked_sensor.sensor_record = Some(sensor_record);
        assert_eq!(
            estimate_spo2(
                &red,
                &infrared,
                red_quality,
                infrared_quality,
                Some(revoked_sensor),
                config()
            ),
            Err(Spo2Unavailable::SensorCalibrationIneligible)
        );

        let mut revoked_algorithm = context();
        let mut algorithm_record = algorithm_record();
        algorithm_record.state = CalibrationState::Revoked;
        revoked_algorithm.algorithm_record = Some(algorithm_record);
        assert_eq!(
            estimate_spo2(
                &red,
                &infrared,
                red_quality,
                infrared_quality,
                Some(revoked_algorithm),
                config()
            ),
            Err(Spo2Unavailable::AlgorithmCalibrationIneligible)
        );
    }

    #[test]
    fn test_spo2_synthetic_reference_and_invalidity_cases() {
        let red = red_samples();
        let infrared = infrared_samples();
        let (red_quality, infrared_quality) = qualities(&red, &infrared);
        let estimate = estimate_spo2(
            &red,
            &infrared,
            red_quality,
            infrared_quality,
            Some(context()),
            config(),
        )
        .unwrap();
        assert_eq!(estimate.ratio_q16, 129_473);
        assert_eq!(estimate.spo2_millipercent, 80_244);
        assert_eq!(estimate.minimum_spo2_millipercent, 79_744);
        assert_eq!(estimate.maximum_spo2_millipercent, 80_744);
        assert_eq!(estimate.uncertainty_millipercent, 500);
        assert_eq!(estimate.red_wavelength_nm, 660);
        assert_eq!(estimate.infrared_wavelength_nm, 940);
        assert_eq!(estimate.sample_count_per_channel, 32);
        assert_eq!(estimate.calibration_id, 11);
        assert_eq!(estimate.algorithm_source_sha256, SOURCE_SHA);
        assert_eq!(estimate.dataset_sha256, DATASET_SHA);
        assert_eq!(estimate.profile_id, "helmet.reference");
        assert_eq!(estimate.configuration_sha256, CONFIG_SHA);

        let mut degraded = red_quality;
        degraded.state = PpgQualityState::Degraded;
        assert_eq!(
            estimate_spo2(
                &red,
                &infrared,
                degraded,
                infrared_quality,
                Some(context()),
                config()
            ),
            Err(Spo2Unavailable::QualityNotGood)
        );

        let mut misaligned = infrared_samples();
        misaligned[10].cursor.timestamp = TimestampMicros(1_050_000);
        let (red_quality, misaligned_quality) = qualities(&red, &misaligned);
        assert_eq!(
            estimate_spo2(
                &red,
                &misaligned,
                red_quality,
                misaligned_quality,
                Some(context()),
                config()
            ),
            Err(Spo2Unavailable::ChannelsNotAligned)
        );

        let mut out_of_range = context();
        out_of_range.algorithm.maximum_ratio_q16 = 100_000;
        assert_eq!(
            estimate_spo2(
                &red,
                &infrared,
                qualities(&red, &infrared).0,
                qualities(&red, &infrared).1,
                Some(out_of_range),
                config()
            ),
            Err(Spo2Unavailable::RatioOutsideCalibrationRange)
        );
    }
}
