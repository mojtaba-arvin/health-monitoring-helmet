//! Deterministic, bounded GNSS/IMU location fusion.
//!
//! IMU acceleration is supplied in a local east/north tangent frame. The module
//! owns no clock, radio, sensor, allocation, or random source. Every timestamp
//! is caller supplied; simulated provenance is sticky and can never be promoted
//! to physical evidence by fusion.

use crate::{
    sqrt_nonnegative, CoordinateReference, EvidenceClass, GeographicPosition, LocationEstimate,
    LocationFreshness, LocationPosition, LocationProvider, LocationSource, UnknownReason,
    UtcTimestampMicros,
};

const MICROS_PER_SECOND: f64 = 1_000_000.0;
const METERS_PER_DEGREE_LATITUDE: f64 = 111_320.0;
const DEGREES_TO_RADIANS: f64 = core::f64::consts::PI / 180.0;
const MIN_LONGITUDE_SCALE_M_PER_DEGREE: f64 = 1_000.0;
const MAX_LOCAL_DELTA_DEGREES: f64 = 0.5;
const MATRIX_EPSILON: f64 = 1.0e-12;

/// Caller-owned bounds and noise assumptions for the deterministic fusion stage.
///
/// The 30-second default dead-reckoning age is a software candidate bound only;
/// deployments must configure and validate their own limit. It is not a claim
/// about physical positioning performance or safety.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct FusionConfig {
    /// Maximum age of the last absolute location fix before output becomes unknown.
    pub max_dead_reckoning_age_micros: u64,
    /// Maximum interval between consecutive fusion updates.
    pub max_step_micros: u64,
    /// Maximum reported horizontal uncertainty before output becomes unknown.
    pub max_uncertainty_m: f64,
    /// Optional minimum decayed normalized confidence; absence disables this gate.
    pub min_confidence: Option<f64>,
    /// One-sigma horizontal acceleration process-noise assumption in m/s².
    pub acceleration_noise_mps2: f64,
    /// Measurement sigma used when an input fix omits accuracy.
    pub default_measurement_accuracy_m: f64,
    /// Initial horizontal velocity variance in (m/s)².
    pub initial_velocity_variance_m2ps2: f64,
    /// Minimum uncertainty applied when a new absolute fix reanchors an expired filter.
    pub reacquisition_accuracy_floor_m: f64,
    /// Maximum input confidence retained at reacquisition.
    pub reacquisition_confidence_cap: f64,
}

impl Default for FusionConfig {
    fn default() -> Self {
        Self {
            max_dead_reckoning_age_micros: 30_000_000,
            max_step_micros: 2_000_000,
            max_uncertainty_m: 25.0,
            min_confidence: Some(0.1),
            acceleration_noise_mps2: 1.5,
            default_measurement_accuracy_m: 8.0,
            initial_velocity_variance_m2ps2: 4.0,
            reacquisition_accuracy_floor_m: 8.0,
            reacquisition_confidence_cap: 0.5,
        }
    }
}

impl FusionConfig {
    /// Validate every caller-supplied bound and noise assumption.
    pub fn validate(self) -> Result<(), FusionError> {
        if self.max_dead_reckoning_age_micros == 0
            || self.max_step_micros == 0
            || !self.max_uncertainty_m.is_finite()
            || self.max_uncertainty_m <= 0.0
            || !self.acceleration_noise_mps2.is_finite()
            || self.acceleration_noise_mps2 <= 0.0
            || !self.default_measurement_accuracy_m.is_finite()
            || self.default_measurement_accuracy_m <= 0.0
            || !self.initial_velocity_variance_m2ps2.is_finite()
            || self.initial_velocity_variance_m2ps2 <= 0.0
            || !self.reacquisition_accuracy_floor_m.is_finite()
            || self.reacquisition_accuracy_floor_m <= 0.0
            || !self.reacquisition_confidence_cap.is_finite()
            || !(0.0..=1.0).contains(&self.reacquisition_confidence_cap)
            || self.reacquisition_accuracy_floor_m >= self.max_uncertainty_m
            || matches!(self.min_confidence, Some(value) if !value.is_finite() || !(0.0..=1.0).contains(&value) || value > self.reacquisition_confidence_cap)
        {
            return Err(FusionError::InvalidConfig);
        }
        Ok(())
    }
}

/// One horizontal IMU observation in the anchor's local east/north frame.
///
/// Acceleration must already be gravity-compensated and rotated into the local
/// tangent frame by the caller. The fusion stage does not infer attitude or
/// read a physical sensor.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ImuSample {
    /// Caller-supplied UTC observation time.
    pub timestamp_utc: UtcTimestampMicros,
    /// Gravity-compensated east acceleration in metres per second squared.
    pub acceleration_east_mps2: f64,
    /// Gravity-compensated north acceleration in metres per second squared.
    pub acceleration_north_mps2: f64,
}

/// Failure returned when an input cannot safely update the fusion state.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FusionError {
    /// A time, confidence, uncertainty, or noise configuration is invalid.
    InvalidConfig,
    /// An input location estimate is invalid, stale, unknown, or recursively fused.
    InvalidLocationFix,
    /// Fusion currently supports geographic WGS84 fixes, not indoor zone-only positions.
    UnsupportedPosition,
    /// The filter has not received an absolute geographic anchor.
    NoAnchor,
    /// An IMU observation contains non-finite acceleration.
    InvalidImuSample,
    /// An input timestamp moves backwards or duplicates an already consumed IMU sample.
    TimestampRegression,
    /// An update interval exceeds the configured maximum step.
    StepTooLarge,
    /// The configured dead-reckoning age or uncertainty bound has expired.
    DeadReckoningExpired,
    /// A projection, covariance, or matrix operation became non-finite or singular.
    NumericalFailure,
}

/// Deterministic 2D constant-velocity Kalman fusion with bounded IMU propagation.
///
/// State is an east/north position and east/north velocity in a local tangent
/// frame anchored at the most recent absolute geographic fix. The covariance is
/// propagated with a constant-acceleration process model and updated with
/// absolute position measurements. Once the configured age, uncertainty, or
/// confidence bound is reached, output becomes explicitly unknown until a new
/// absolute fix reanchors the filter.
#[derive(Clone, Debug)]
pub struct LocationFusion {
    config: FusionConfig,
    anchor: Option<GeographicPosition>,
    state: [f64; 4],
    covariance: [[f64; 4]; 4],
    last_fix_timestamp: Option<UtcTimestampMicros>,
    last_update_timestamp: Option<UtcTimestampMicros>,
    last_confidence: Option<f64>,
    evidence_class: EvidenceClass,
    initialized: bool,
    expired: bool,
}

impl LocationFusion {
    /// Construct an empty fusion state after validating its configuration.
    pub fn new(config: FusionConfig) -> Result<Self, FusionError> {
        config.validate()?;
        Ok(Self {
            config,
            anchor: None,
            state: [0.0; 4],
            covariance: [[0.0; 4]; 4],
            last_fix_timestamp: None,
            last_update_timestamp: None,
            last_confidence: None,
            evidence_class: EvidenceClass::Simulated,
            initialized: false,
            expired: false,
        })
    }

    /// Apply a fresh absolute geographic estimate from GNSS, UWB, BLE, or Wi-Fi.
    ///
    /// Indoor-only and already-fused estimates are rejected to avoid inventing
    /// coordinates or recursively feeding this provider into itself. A fix
    /// arriving after expiry, a long gap, or a projection discontinuity
    /// reanchors the state with an explicit uncertainty floor and confidence cap.
    pub fn update_location_fix(&mut self, fix: LocationEstimate) -> Result<(), FusionError> {
        fix.validate()
            .map_err(|_| FusionError::InvalidLocationFix)?;
        if fix.freshness != LocationFreshness::Fresh
            || fix.source == LocationSource::Unknown
            || fix.source == LocationSource::Fused
        {
            return Err(FusionError::InvalidLocationFix);
        }
        let timestamp = fix.timestamp_utc.ok_or(FusionError::InvalidLocationFix)?;
        let position = match fix.position {
            LocationPosition::Geographic(position) => position,
            LocationPosition::Indoor(_) | LocationPosition::Unknown(_) => {
                return Err(FusionError::UnsupportedPosition);
            }
        };

        if !self.initialized {
            self.reset_from_fix(fix, position, timestamp, false);
            return Ok(());
        }

        let last_update = self.last_update_timestamp.ok_or(FusionError::NoAnchor)?;
        let last_fix = self.last_fix_timestamp.ok_or(FusionError::NoAnchor)?;
        if timestamp < last_update {
            return Err(FusionError::TimestampRegression);
        }
        let age_since_fix = timestamp.0.saturating_sub(last_fix.0);
        let step = timestamp.0.saturating_sub(last_update.0);
        if self.expired
            || age_since_fix >= self.config.max_dead_reckoning_age_micros
            || step > self.config.max_step_micros
        {
            self.reset_from_fix(fix, position, timestamp, true);
            return Ok(());
        }

        if step > 0 {
            if let Err(error) = self.predict(step, 0.0, 0.0) {
                self.expired = true;
                return Err(error);
            }
        }
        let anchor = self.anchor.ok_or(FusionError::NoAnchor)?;
        let Some((east_m, north_m)) = to_local(anchor, position) else {
            self.reset_from_fix(fix, position, timestamp, true);
            return Ok(());
        };
        let measurement_sigma = fix
            .accuracy_m
            .unwrap_or(self.config.default_measurement_accuracy_m);
        if let Err(error) = self.update_position_measurement(east_m, north_m, measurement_sigma) {
            self.expired = true;
            return Err(error);
        }
        self.last_fix_timestamp = Some(timestamp);
        self.last_update_timestamp = Some(timestamp);
        self.last_confidence = combine_confidence(self.last_confidence, fix.confidence);
        if self.evidence_class == EvidenceClass::Simulated
            || fix.evidence_class == EvidenceClass::Simulated
        {
            self.evidence_class = EvidenceClass::Simulated;
        } else {
            self.evidence_class = EvidenceClass::Physical;
        }
        self.expired = false;
        Ok(())
    }

    /// Propagate the state with one monotonic, gravity-compensated IMU observation.
    ///
    /// The sample must be within the configured step and absolute-fix age bounds.
    /// Exceeding either bound expires the state instead of extrapolating without
    /// evidence.
    pub fn update_imu_sample(&mut self, sample: ImuSample) -> Result<(), FusionError> {
        if !sample.acceleration_east_mps2.is_finite() || !sample.acceleration_north_mps2.is_finite()
        {
            return Err(FusionError::InvalidImuSample);
        }
        if !self.initialized {
            return Err(FusionError::NoAnchor);
        }
        if self.expired {
            return Err(FusionError::DeadReckoningExpired);
        }
        let last_update = self.last_update_timestamp.ok_or(FusionError::NoAnchor)?;
        let last_fix = self.last_fix_timestamp.ok_or(FusionError::NoAnchor)?;
        if sample.timestamp_utc <= last_update {
            return Err(FusionError::TimestampRegression);
        }
        let age_since_fix = sample.timestamp_utc.0.saturating_sub(last_fix.0);
        if age_since_fix >= self.config.max_dead_reckoning_age_micros {
            self.expired = true;
            return Err(FusionError::DeadReckoningExpired);
        }
        let step = sample.timestamp_utc.0 - last_update.0;
        if step > self.config.max_step_micros {
            self.expired = true;
            return Err(FusionError::StepTooLarge);
        }
        if let Err(error) = self.predict(
            step,
            sample.acceleration_east_mps2,
            sample.acceleration_north_mps2,
        ) {
            self.expired = true;
            return Err(error);
        }
        self.last_update_timestamp = Some(sample.timestamp_utc);
        Ok(())
    }

    /// Return the current fused estimate at a caller-supplied UTC time.
    ///
    /// A missing anchor or expired bound produces an explicit unknown estimate
    /// with no coordinates, accuracy, or confidence. The method never reads a
    /// system clock and never changes simulated evidence into physical evidence.
    pub fn fused_estimate(&mut self, now_utc: UtcTimestampMicros) -> LocationEstimate {
        if !self.initialized {
            return LocationEstimate::missing(
                LocationSource::Fused,
                EvidenceClass::Simulated,
                UnknownReason::NoFix,
            );
        }
        if self.expired {
            return LocationEstimate::unknown(
                LocationSource::Fused,
                self.evidence_class,
                UnknownReason::ProviderUnavailable,
                now_utc,
            );
        }

        let Some(last_update) = self.last_update_timestamp else {
            return self.expire_unknown(now_utc, UnknownReason::ProviderUnavailable);
        };
        let Some(last_fix) = self.last_fix_timestamp else {
            return self.expire_unknown(now_utc, UnknownReason::ProviderUnavailable);
        };
        if now_utc < last_update {
            return self.expire_unknown(now_utc, UnknownReason::InsufficientEvidence);
        }

        let step = now_utc.0 - last_update.0;
        if step > self.config.max_step_micros {
            return self.expire_unknown(now_utc, UnknownReason::ProviderUnavailable);
        }
        if step > 0 && self.predict(step, 0.0, 0.0).is_err() {
            return self.expire_unknown(now_utc, UnknownReason::InsufficientEvidence);
        }
        self.last_update_timestamp = Some(now_utc);

        let age_since_fix = now_utc.0.saturating_sub(last_fix.0);
        if age_since_fix >= self.config.max_dead_reckoning_age_micros {
            return self.expire_unknown(now_utc, UnknownReason::ProviderUnavailable);
        }
        let Some(accuracy_m) = self.current_accuracy_m() else {
            return self.expire_unknown(now_utc, UnknownReason::InsufficientEvidence);
        };
        if accuracy_m >= self.config.max_uncertainty_m {
            return self.expire_unknown(now_utc, UnknownReason::InsufficientEvidence);
        }
        let confidence = self.decayed_confidence(accuracy_m);
        if matches!(self.config.min_confidence, Some(minimum) if confidence.unwrap_or(0.0) < minimum)
        {
            return self.expire_unknown(now_utc, UnknownReason::InsufficientEvidence);
        }

        let Some(anchor) = self.anchor else {
            return self.expire_unknown(now_utc, UnknownReason::ProviderUnavailable);
        };
        let Some(position) = from_local(anchor, self.state[0], self.state[1]) else {
            return self.expire_unknown(now_utc, UnknownReason::InsufficientEvidence);
        };
        LocationEstimate {
            position: LocationPosition::Geographic(position),
            source: LocationSource::Fused,
            evidence_class: self.evidence_class,
            accuracy_m: Some(accuracy_m),
            confidence,
            timestamp_utc: Some(now_utc),
            freshness: LocationFreshness::Fresh,
        }
    }

    /// Report whether a previous time, confidence, or uncertainty bound expired.
    pub fn is_expired(&self) -> bool {
        self.expired
    }

    fn expire_unknown(
        &mut self,
        now_utc: UtcTimestampMicros,
        reason: UnknownReason,
    ) -> LocationEstimate {
        self.expired = true;
        LocationEstimate::unknown(LocationSource::Fused, self.evidence_class, reason, now_utc)
    }

    fn reset_from_fix(
        &mut self,
        fix: LocationEstimate,
        position: GeographicPosition,
        timestamp: UtcTimestampMicros,
        reacquisition: bool,
    ) {
        let previously_simulated =
            self.initialized && self.evidence_class == EvidenceClass::Simulated;
        self.evidence_class =
            if previously_simulated || fix.evidence_class == EvidenceClass::Simulated {
                EvidenceClass::Simulated
            } else {
                EvidenceClass::Physical
            };

        let mut sigma = fix
            .accuracy_m
            .unwrap_or(self.config.default_measurement_accuracy_m);
        if reacquisition && sigma < self.config.reacquisition_accuracy_floor_m {
            sigma = self.config.reacquisition_accuracy_floor_m;
        }
        self.anchor = Some(position);
        self.state = [0.0; 4];
        self.covariance = [[0.0; 4]; 4];
        self.covariance[0][0] = sigma * sigma;
        self.covariance[1][1] = sigma * sigma;
        self.covariance[2][2] = self.config.initial_velocity_variance_m2ps2;
        self.covariance[3][3] = self.config.initial_velocity_variance_m2ps2;
        self.last_fix_timestamp = Some(timestamp);
        self.last_update_timestamp = Some(timestamp);
        self.last_confidence = if reacquisition {
            fix.confidence.map(|value| {
                if value < self.config.reacquisition_confidence_cap {
                    value
                } else {
                    self.config.reacquisition_confidence_cap
                }
            })
        } else {
            fix.confidence
        };
        self.initialized = true;
        self.expired = false;
    }

    fn predict(
        &mut self,
        step_micros: u64,
        acceleration_east_mps2: f64,
        acceleration_north_mps2: f64,
    ) -> Result<(), FusionError> {
        if step_micros == 0
            || step_micros > self.config.max_step_micros
            || !acceleration_east_mps2.is_finite()
            || !acceleration_north_mps2.is_finite()
        {
            return Err(FusionError::StepTooLarge);
        }
        let dt = step_micros as f64 / MICROS_PER_SECOND;
        let dt2 = dt * dt;
        self.state[0] += self.state[2] * dt + 0.5 * acceleration_east_mps2 * dt2;
        self.state[1] += self.state[3] * dt + 0.5 * acceleration_north_mps2 * dt2;
        self.state[2] += acceleration_east_mps2 * dt;
        self.state[3] += acceleration_north_mps2 * dt;

        let mut transition = [[0.0_f64; 4]; 4];
        transition[0][0] = 1.0;
        transition[0][2] = dt;
        transition[1][1] = 1.0;
        transition[1][3] = dt;
        transition[2][2] = 1.0;
        transition[3][3] = 1.0;

        let mut intermediate = [[0.0_f64; 4]; 4];
        for (transition_row, intermediate_row) in
            transition.iter().zip(intermediate.iter_mut())
        {
            for (column, intermediate_cell) in intermediate_row.iter_mut().enumerate() {
                for (index, transition_value) in transition_row.iter().enumerate() {
                    *intermediate_cell += *transition_value * self.covariance[index][column];
                }
            }
        }
        let mut predicted = [[0.0_f64; 4]; 4];
        for (intermediate_row, predicted_row) in intermediate.iter().zip(predicted.iter_mut()) {
            for (predicted_cell, transition_row) in predicted_row.iter_mut().zip(transition.iter()) {
                for (intermediate_value, transition_value) in
                    intermediate_row.iter().zip(transition_row.iter())
                {
                    *predicted_cell += *intermediate_value * *transition_value;
                }
            }
        }

        let noise_variance =
            self.config.acceleration_noise_mps2 * self.config.acceleration_noise_mps2;
        let dt3 = dt2 * dt;
        let dt4 = dt2 * dt2;
        let position_noise = noise_variance * dt4 * 0.25;
        let cross_noise = noise_variance * dt3 * 0.5;
        let velocity_noise = noise_variance * dt2;
        predicted[0][0] += position_noise;
        predicted[0][2] += cross_noise;
        predicted[2][0] += cross_noise;
        predicted[2][2] += velocity_noise;
        predicted[1][1] += position_noise;
        predicted[1][3] += cross_noise;
        predicted[3][1] += cross_noise;
        predicted[3][3] += velocity_noise;

        self.covariance = symmetrize(predicted);
        if !self.state.iter().all(|value| value.is_finite()) || !matrix_is_finite(&self.covariance)
        {
            return Err(FusionError::NumericalFailure);
        }
        Ok(())
    }

    fn update_position_measurement(
        &mut self,
        measured_east_m: f64,
        measured_north_m: f64,
        measurement_sigma_m: f64,
    ) -> Result<(), FusionError> {
        if !measured_east_m.is_finite()
            || !measured_north_m.is_finite()
            || !measurement_sigma_m.is_finite()
            || measurement_sigma_m <= 0.0
        {
            return Err(FusionError::NumericalFailure);
        }
        let measurement_variance = measurement_sigma_m * measurement_sigma_m;
        let s00 = self.covariance[0][0] + measurement_variance;
        let s01 = self.covariance[0][1];
        let s11 = self.covariance[1][1] + measurement_variance;
        let determinant = s00 * s11 - s01 * s01;
        if !determinant.is_finite() || determinant <= MATRIX_EPSILON {
            return Err(FusionError::NumericalFailure);
        }
        let inverse00 = s11 / determinant;
        let inverse01 = -s01 / determinant;
        let inverse10 = -s01 / determinant;
        let inverse11 = s00 / determinant;

        let mut gain = [[0.0_f64; 2]; 4];
        for (row, gain_row) in gain.iter_mut().enumerate() {
            gain_row[0] =
                self.covariance[row][0] * inverse00 + self.covariance[row][1] * inverse10;
            gain_row[1] =
                self.covariance[row][0] * inverse01 + self.covariance[row][1] * inverse11;
        }
        let innovation_east = measured_east_m - self.state[0];
        let innovation_north = measured_north_m - self.state[1];
        for (state, gain_row) in self.state.iter_mut().zip(gain.iter()) {
            *state += gain_row[0] * innovation_east + gain_row[1] * innovation_north;
        }

        // Joseph covariance update keeps the symmetric positive-semidefinite
        // form under finite precision: (I-KH)P(I-KH)' + KRK'.
        let mut residual = [[0.0_f64; 4]; 4];
        for index in 0..4 {
            residual[index][index] = 1.0;
            residual[index][0] -= gain[index][0];
            residual[index][1] -= gain[index][1];
        }
        let mut intermediate = [[0.0_f64; 4]; 4];
        for row in 0..4 {
            for column in 0..4 {
                for index in 0..4 {
                    intermediate[row][column] +=
                        residual[row][index] * self.covariance[index][column];
                }
            }
        }
        let mut updated = [[0.0_f64; 4]; 4];
        for row in 0..4 {
            for column in 0..4 {
                for index in 0..4 {
                    updated[row][column] += intermediate[row][index] * residual[column][index];
                }
                updated[row][column] += measurement_variance
                    * (gain[row][0] * gain[column][0] + gain[row][1] * gain[column][1]);
            }
        }
        self.covariance = symmetrize(updated);
        if !self.state.iter().all(|value| value.is_finite()) || !matrix_is_finite(&self.covariance)
        {
            return Err(FusionError::NumericalFailure);
        }
        Ok(())
    }

    fn current_accuracy_m(&self) -> Option<f64> {
        let east_variance = self.covariance[0][0];
        let north_variance = self.covariance[1][1];
        if !east_variance.is_finite()
            || !north_variance.is_finite()
            || east_variance < 0.0
            || north_variance < 0.0
        {
            return None;
        }
        let variance = if east_variance > north_variance {
            east_variance
        } else {
            north_variance
        };
        let accuracy = sqrt_nonnegative(variance);
        if accuracy.is_finite() && accuracy > 0.0 {
            Some(accuracy)
        } else {
            None
        }
    }

    fn decayed_confidence(&self, accuracy_m: f64) -> Option<f64> {
        let base = self.last_confidence?;
        let ratio = accuracy_m / self.config.max_uncertainty_m;
        let bounded_ratio = ratio.clamp(0.0, 1.0);
        let confidence = base * (1.0 - bounded_ratio);
        if confidence.is_finite() && (0.0..=1.0).contains(&confidence) {
            Some(confidence)
        } else {
            None
        }
    }
}

impl LocationProvider for LocationFusion {
    fn source(&self) -> LocationSource {
        LocationSource::Fused
    }

    fn estimate(&mut self, now_utc: UtcTimestampMicros) -> LocationEstimate {
        self.fused_estimate(now_utc)
    }
}

fn combine_confidence(previous: Option<f64>, next: Option<f64>) -> Option<f64> {
    match (previous, next) {
        (Some(left), Some(right)) => Some(if left < right { left } else { right }),
        _ => None,
    }
}

fn symmetrize(matrix: [[f64; 4]; 4]) -> [[f64; 4]; 4] {
    let mut result = matrix;
    for row in 0..4 {
        for column in (row + 1)..4 {
            let average = 0.5 * (matrix[row][column] + matrix[column][row]);
            result[row][column] = average;
            result[column][row] = average;
        }
    }
    result
}

fn matrix_is_finite(matrix: &[[f64; 4]; 4]) -> bool {
    matrix
        .iter()
        .all(|row| row.iter().all(|value| value.is_finite()))
}

fn cosine_approximation(angle_radians: f64) -> f64 {
    let square = angle_radians * angle_radians;
    let fourth = square * square;
    let sixth = fourth * square;
    let eighth = fourth * fourth;
    1.0 - square * 0.5 + fourth / 24.0 - sixth / 720.0 + eighth / 40_320.0
}

fn longitude_scale(anchor_latitude_deg: f64) -> Option<f64> {
    if !anchor_latitude_deg.is_finite() || !(-90.0..=90.0).contains(&anchor_latitude_deg) {
        return None;
    }
    let cosine = cosine_approximation(anchor_latitude_deg * DEGREES_TO_RADIANS);
    let scale = METERS_PER_DEGREE_LATITUDE * cosine;
    if scale.is_finite() && scale >= MIN_LONGITUDE_SCALE_M_PER_DEGREE {
        Some(scale)
    } else {
        None
    }
}

fn to_local(anchor: GeographicPosition, position: GeographicPosition) -> Option<(f64, f64)> {
    let latitude_delta = position.latitude_deg - anchor.latitude_deg;
    let mut longitude_delta = position.longitude_deg - anchor.longitude_deg;
    if longitude_delta > 180.0 {
        longitude_delta -= 360.0;
    } else if longitude_delta < -180.0 {
        longitude_delta += 360.0;
    }
    if latitude_delta.abs() > MAX_LOCAL_DELTA_DEGREES
        || longitude_delta.abs() > MAX_LOCAL_DELTA_DEGREES
    {
        return None;
    }
    let east_scale = longitude_scale(anchor.latitude_deg)?;
    let east_m = longitude_delta * east_scale;
    let north_m = latitude_delta * METERS_PER_DEGREE_LATITUDE;
    if east_m.is_finite() && north_m.is_finite() {
        Some((east_m, north_m))
    } else {
        None
    }
}

fn from_local(anchor: GeographicPosition, east_m: f64, north_m: f64) -> Option<GeographicPosition> {
    if !east_m.is_finite() || !north_m.is_finite() {
        return None;
    }
    let east_scale = longitude_scale(anchor.latitude_deg)?;
    let latitude_deg = anchor.latitude_deg + north_m / METERS_PER_DEGREE_LATITUDE;
    let mut longitude_deg = anchor.longitude_deg + east_m / east_scale;
    if longitude_deg > 180.0 {
        longitude_deg -= 360.0;
    } else if longitude_deg < -180.0 {
        longitude_deg += 360.0;
    }
    let position = GeographicPosition {
        latitude_deg,
        longitude_deg,
        altitude_m: None,
        reference: CoordinateReference::Wgs84,
    };
    position.validate().ok()?;
    Some(position)
}

#[cfg(test)]
mod tests {
    use super::*;

    const START: u64 = 1_750_000_000_000_000;

    fn timestamp(offset_micros: u64) -> UtcTimestampMicros {
        UtcTimestampMicros(START + offset_micros)
    }

    fn config() -> FusionConfig {
        FusionConfig {
            min_confidence: None,
            ..FusionConfig::default()
        }
    }

    fn fix(
        latitude_deg: f64,
        longitude_deg: f64,
        accuracy_m: f64,
        confidence: f64,
        evidence_class: EvidenceClass,
        at: UtcTimestampMicros,
    ) -> LocationEstimate {
        LocationEstimate {
            position: LocationPosition::Geographic(GeographicPosition {
                latitude_deg,
                longitude_deg,
                altitude_m: None,
                reference: CoordinateReference::Wgs84,
            }),
            source: LocationSource::Gnss,
            evidence_class,
            accuracy_m: Some(accuracy_m),
            confidence: Some(confidence),
            timestamp_utc: Some(at),
            freshness: LocationFreshness::Fresh,
        }
    }

    fn replay() -> [LocationEstimate; 3] {
        let mut fusion = LocationFusion::new(config()).unwrap();
        fusion
            .update_location_fix(fix(
                51.0,
                7.0,
                2.0,
                0.95,
                EvidenceClass::Physical,
                timestamp(0),
            ))
            .unwrap();
        fusion
            .update_imu_sample(ImuSample {
                timestamp_utc: timestamp(1_000_000),
                acceleration_east_mps2: 0.8,
                acceleration_north_mps2: 0.2,
            })
            .unwrap();
        let first = fusion.fused_estimate(timestamp(1_000_000));
        fusion
            .update_imu_sample(ImuSample {
                timestamp_utc: timestamp(2_000_000),
                acceleration_east_mps2: 0.4,
                acceleration_north_mps2: 0.1,
            })
            .unwrap();
        let second = fusion.fused_estimate(timestamp(2_000_000));
        fusion
            .update_location_fix(fix(
                51.00002,
                7.00004,
                1.5,
                0.9,
                EvidenceClass::Physical,
                timestamp(3_000_000),
            ))
            .unwrap();
        let third = fusion.fused_estimate(timestamp(3_000_000));
        [first, second, third]
    }

    #[test]
    fn test_fusion_replays_for_same_inputs_and_seed() {
        assert_eq!(replay(), replay());
    }

    #[test]
    fn test_gnss_imu_fusion_reports_combined_uncertainty() {
        let mut fusion = LocationFusion::new(config()).unwrap();
        fusion
            .update_location_fix(fix(
                51.0,
                7.0,
                2.0,
                0.95,
                EvidenceClass::Physical,
                timestamp(0),
            ))
            .unwrap();
        let initial = fusion.fused_estimate(timestamp(0));
        fusion
            .update_imu_sample(ImuSample {
                timestamp_utc: timestamp(1_000_000),
                acceleration_east_mps2: 1.0,
                acceleration_north_mps2: 0.0,
            })
            .unwrap();
        let dead_reckoned = fusion.fused_estimate(timestamp(1_000_000));
        assert_eq!(initial.source, LocationSource::Fused);
        assert!(dead_reckoned.accuracy_m.unwrap() > initial.accuracy_m.unwrap());
        assert!(dead_reckoned.confidence.unwrap() < initial.confidence.unwrap());
        match dead_reckoned.position {
            LocationPosition::Geographic(position) => {
                assert!(position.longitude_deg > 7.0);
            }
            _ => panic!("a bounded fresh estimate should retain a geographic position"),
        }
    }

    #[test]
    fn test_dead_reckoning_expires_when_configured_bound_is_reached() {
        let mut configured = config();
        configured.max_dead_reckoning_age_micros = 2_000_000;
        configured.max_uncertainty_m = 100.0;
        let mut fusion = LocationFusion::new(configured).unwrap();
        fusion
            .update_location_fix(fix(
                51.0,
                7.0,
                2.0,
                0.95,
                EvidenceClass::Physical,
                timestamp(0),
            ))
            .unwrap();
        fusion
            .update_imu_sample(ImuSample {
                timestamp_utc: timestamp(1_000_000),
                acceleration_east_mps2: 0.0,
                acceleration_north_mps2: 0.0,
            })
            .unwrap();
        let expired = fusion.fused_estimate(timestamp(2_000_000));
        assert!(matches!(expired.position, LocationPosition::Unknown(_)));
        assert_eq!(expired.accuracy_m, None);
        assert_eq!(expired.confidence, None);
        assert_eq!(expired.source, LocationSource::Fused);
        assert!(fusion.is_expired());
    }

    #[test]
    fn test_reacquisition_reanchors_without_discontinuous_false_precision() {
        let mut configured = config();
        configured.max_dead_reckoning_age_micros = 2_000_000;
        configured.max_uncertainty_m = 100.0;
        configured.reacquisition_accuracy_floor_m = 12.0;
        configured.reacquisition_confidence_cap = 0.4;
        let mut fusion = LocationFusion::new(configured).unwrap();
        fusion
            .update_location_fix(fix(
                51.0,
                7.0,
                1.0,
                0.98,
                EvidenceClass::Physical,
                timestamp(0),
            ))
            .unwrap();
        let _expired = fusion.fused_estimate(timestamp(2_000_000));
        fusion
            .update_location_fix(fix(
                51.0,
                7.01,
                1.0,
                0.98,
                EvidenceClass::Physical,
                timestamp(3_000_000),
            ))
            .unwrap();
        let reacquired = fusion.fused_estimate(timestamp(3_000_000));
        match reacquired.position {
            LocationPosition::Geographic(position) => {
                assert!((position.longitude_deg - 7.01).abs() < 1.0e-9);
            }
            _ => panic!("a new absolute fix must reanchor the filter"),
        }
        assert!(reacquired.accuracy_m.unwrap() >= 12.0);
        assert!(reacquired.confidence.unwrap() <= 0.4);
    }

    #[test]
    fn test_fusion_never_promotes_simulated_location_to_real() {
        let mut fusion = LocationFusion::new(config()).unwrap();
        fusion
            .update_location_fix(fix(
                51.0,
                7.0,
                2.0,
                0.9,
                EvidenceClass::Simulated,
                timestamp(0),
            ))
            .unwrap();
        fusion
            .update_imu_sample(ImuSample {
                timestamp_utc: timestamp(1_000_000),
                acceleration_east_mps2: 0.1,
                acceleration_north_mps2: 0.1,
            })
            .unwrap();
        fusion
            .update_location_fix(fix(
                51.00001,
                7.00001,
                1.0,
                0.95,
                EvidenceClass::Physical,
                timestamp(2_000_000),
            ))
            .unwrap();
        let estimate = fusion.fused_estimate(timestamp(2_000_000));
        assert_eq!(estimate.evidence_class, EvidenceClass::Simulated);
        assert_eq!(estimate.source, LocationSource::Fused);
    }

    #[test]
    fn test_invalid_config_and_non_monotonic_inputs_fail_closed() {
        let mut invalid = config();
        invalid.max_step_micros = 0;
        assert_eq!(
            LocationFusion::new(invalid).unwrap_err(),
            FusionError::InvalidConfig
        );

        let mut fusion = LocationFusion::new(config()).unwrap();
        fusion
            .update_location_fix(fix(
                51.0,
                7.0,
                2.0,
                0.9,
                EvidenceClass::Physical,
                timestamp(0),
            ))
            .unwrap();
        assert_eq!(
            fusion.update_imu_sample(ImuSample {
                timestamp_utc: timestamp(1_000_000),
                acceleration_east_mps2: f64::NAN,
                acceleration_north_mps2: 0.0,
            }),
            Err(FusionError::InvalidImuSample)
        );
        fusion
            .update_imu_sample(ImuSample {
                timestamp_utc: timestamp(1_000_000),
                acceleration_east_mps2: 0.0,
                acceleration_north_mps2: 0.0,
            })
            .unwrap();
        assert_eq!(
            fusion.update_imu_sample(ImuSample {
                timestamp_utc: timestamp(500_000),
                acceleration_east_mps2: 0.0,
                acceleration_north_mps2: 0.0,
            }),
            Err(FusionError::TimestampRegression)
        );
    }
}
