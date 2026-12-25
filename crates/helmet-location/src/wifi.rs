//! Deterministic Wi-Fi AP fingerprint and RSSI trilateration provider.
//!
//! The provider consumes a bounded set of AP observations and either matches
//! a declared synthetic fingerprint map or solves path-loss distances against
//! AP geometry. It never turns an unknown indoor position into fake GPS data.

use crate::{
    pow10_bounded, solve_2d_trilateration, sqrt_nonnegative, EvidenceClass, IndoorPosition,
    LocationEstimate, LocationFreshness, LocationPosition, LocationProvider, LocationSource,
    UnknownReason, UtcTimestampMicros,
};

/// Minimum number of Wi-Fi access points required for a position.
pub const MIN_WIFI_ACCESS_POINTS: usize = 3;
/// Maximum number of Wi-Fi access points supported by the provider.
pub const MAX_WIFI_ACCESS_POINTS: usize = 5;
const GEOMETRY_EPSILON: f64 = 1.0e-9;
const MAX_FINGERPRINTS: usize = 64;

/// Positioning method used by a Wi-Fi provider.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum WifiMethod {
    /// Match observed RSSI vectors against a declared site fingerprint map.
    Fingerprint,
    /// Convert RSSI to bounded path-loss distances and solve AP geometry.
    Trilateration,
}

/// Fixed Wi-Fi AP geometry and its calibrated one-metre reference RSSI.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct WifiAccessPoint<'a> {
    /// Stable site-local access-point identifier.
    pub ap_id: &'a str,
    /// Local east/west coordinate in metres.
    pub x_m: f64,
    /// Local north/south coordinate in metres.
    pub y_m: f64,
    /// Site-local zone identifier; zero is reserved.
    pub zone_id: u32,
    /// Site-local floor identifier.
    pub floor: Option<i16>,
    /// Identifier for the local Cartesian coordinate frame.
    pub coordinate_frame_id: &'a str,
    /// Calibrated RSSI at one metre, in dBm.
    pub reference_rssi_dbm_at_1m: f64,
}

/// A site-local reference fingerprint with one expected RSSI per AP.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct WifiFingerprint<'a> {
    /// Stable reference-point identifier.
    pub reference_id: &'a str,
    /// Local east/west coordinate in metres.
    pub x_m: f64,
    /// Local north/south coordinate in metres.
    pub y_m: f64,
    /// Expected RSSI values in the same order as the configured AP slice.
    pub rssi_dbm: &'a [f64],
    /// Site-local zone identifier.
    pub zone_id: u32,
    /// Site-local floor identifier.
    pub floor: Option<i16>,
    /// Local coordinate-frame identifier.
    pub coordinate_frame_id: &'a str,
}

/// Availability/fault state for one Wi-Fi RSSI observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum WifiMeasurementStatus {
    /// RSSI is present and may be used.
    Valid,
    /// No observation was received for this AP.
    Missing,
    /// RSSI is present but outside the configured freshness window.
    Stale,
    /// RSSI failed numeric or protocol validation.
    Invalid,
    /// Transport failed before a usable observation was delivered.
    TransportFault,
}

/// One timestamped Wi-Fi RSSI observation.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct WifiRssiMeasurement<'a> {
    /// AP identifier matching one configured geometry entry.
    pub ap_id: &'a str,
    /// Received signal strength in dBm; absent for missing/fault states.
    pub rssi_dbm: Option<f64>,
    /// Explicit availability/fault state.
    pub status: WifiMeasurementStatus,
    /// UTC timestamp supplied by the source/fixture.
    pub timestamp_utc: UtcTimestampMicros,
}

/// One synchronized set of Wi-Fi observations from a single local frame.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct WifiFrame<'a> {
    /// Observations belonging to this frame.
    pub measurements: &'a [WifiRssiMeasurement<'a>],
    /// UTC timestamp for this frame.
    pub timestamp_utc: UtcTimestampMicros,
    /// Local zone identifier.
    pub zone_id: u32,
    /// Local floor identifier.
    pub floor: Option<i16>,
    /// Local Cartesian coordinate-frame identifier.
    pub coordinate_frame_id: &'a str,
    /// Provenance of the measurements; preserved unchanged.
    pub evidence_class: EvidenceClass,
}

/// Bounded Wi-Fi positioning and fingerprint confidence policy.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct WifiProviderConfig {
    /// Fingerprint or trilateration method.
    pub method: WifiMethod,
    /// Minimum number of valid AP observations required for a position.
    pub min_access_points: usize,
    /// Maximum age before a known result is marked stale.
    pub max_age_micros: u64,
    /// Path-loss exponent used by the trilateration method.
    pub path_loss_exponent: f64,
    /// Maximum distance accepted after RSSI conversion, in metres.
    pub max_range_m: f64,
    /// Positive uncertainty floor added to the estimated error.
    pub noise_floor_m: f64,
    /// Residual above this bound is conflicting for trilateration.
    pub max_residual_m: f64,
    /// Maximum RMS RSSI error accepted by fingerprint matching, in dB.
    pub max_fingerprint_error_db: f64,
    /// Metres added to the reported uncertainty per dB of fingerprint error.
    pub accuracy_per_db_m: f64,
    /// Scale used for a normalized, non-probabilistic quality indicator.
    pub confidence_scale_db: f64,
    /// Expected provenance; a frame with different provenance is rejected.
    pub evidence_class: EvidenceClass,
}

impl WifiProviderConfig {
    /// Conservative defaults for a synthetic, four-AP fingerprint fixture.
    pub const fn synthetic_default() -> Self {
        Self {
            method: WifiMethod::Fingerprint,
            min_access_points: MIN_WIFI_ACCESS_POINTS,
            max_age_micros: 500_000,
            path_loss_exponent: 2.0,
            max_range_m: 100.0,
            noise_floor_m: 0.30,
            max_residual_m: 3.0,
            max_fingerprint_error_db: 12.0,
            accuracy_per_db_m: 0.50,
            confidence_scale_db: 5.0,
            evidence_class: EvidenceClass::Simulated,
        }
    }

    fn validate(self) -> Result<(), WifiError> {
        if !(MIN_WIFI_ACCESS_POINTS..=MAX_WIFI_ACCESS_POINTS)
            .contains(&self.min_access_points)
            || self.max_age_micros == 0
            || !self.path_loss_exponent.is_finite()
            || !(1.0..=5.0).contains(&self.path_loss_exponent)
            || !self.max_range_m.is_finite()
            || self.max_range_m <= 0.1
            || !self.noise_floor_m.is_finite()
            || self.noise_floor_m <= 0.0
            || !self.max_residual_m.is_finite()
            || self.max_residual_m <= 0.0
            || !self.max_fingerprint_error_db.is_finite()
            || self.max_fingerprint_error_db <= 0.0
            || !self.accuracy_per_db_m.is_finite()
            || self.accuracy_per_db_m <= 0.0
            || !self.confidence_scale_db.is_finite()
            || self.confidence_scale_db <= 0.0
        {
            return Err(WifiError::InvalidConfig);
        }
        Ok(())
    }
}

/// Site-local Wi-Fi result, never interpreted as geographic GPS coordinates.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct WifiLocalPosition<'a> {
    /// Local east/west coordinate in metres.
    pub x_m: f64,
    /// Local north/south coordinate in metres.
    pub y_m: f64,
    /// Zone containing this local coordinate.
    pub zone_id: u32,
    /// Floor containing this local coordinate.
    pub floor: Option<i16>,
    /// Coordinate-frame identifier.
    pub coordinate_frame_id: &'a str,
}

/// Detailed Wi-Fi result with method-specific uncertainty diagnostics.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct WifiPositionEstimate<'a> {
    /// Provider-neutral estimate and provenance.
    pub location: LocationEstimate,
    /// Local Cartesian result; absent when evidence is insufficient.
    pub local_position: Option<WifiLocalPosition<'a>>,
    /// Root-mean-square range residual for trilateration.
    pub rms_residual_m: Option<f64>,
    /// RMS RSSI mismatch for fingerprint matching.
    pub fingerprint_error_db: Option<f64>,
    /// Number of AP observations used.
    pub used_ap_count: u8,
    /// Number of configured APs not used.
    pub rejected_ap_count: u8,
}

/// Fail-closed validation/solve error for the Wi-Fi provider.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum WifiError {
    /// AP count is outside the supported three-to-five range.
    InvalidAccessPointCount,
    /// AP identifier or coordinate-frame identifier is empty.
    InvalidAccessPointIdentity,
    /// Two APs use the same identifier.
    DuplicateAccessPointId,
    /// AP coordinates or reference RSSI are invalid.
    InvalidAccessPointCalibration,
    /// APs do not share one coordinate frame.
    MixedCoordinateFrames,
    /// APs do not share one site zone.
    MixedZones,
    /// APs do not share one floor.
    MixedFloors,
    /// Two APs occupy the same local coordinate.
    DuplicateAccessPointPosition,
    /// AP geometry cannot support a two-dimensional solve.
    DegenerateGeometry,
    /// Provider thresholds are invalid.
    InvalidConfig,
    /// Frame metadata or RSSI observations are inconsistent.
    InvalidFrame,
    /// Frame provenance differs from configured provider provenance.
    EvidenceClassMismatch,
    /// A frame refers to an AP not present in the declared geometry.
    UnknownAccessPoint,
    /// A frame contains more than one observation for the same AP.
    DuplicateMeasurement,
    /// RSSI presence/value does not match its status.
    InvalidRssi,
    /// A measurement timestamp is later than its containing frame.
    FutureMeasurement,
    /// Fingerprint map is missing, malformed, or ambiguous.
    InvalidFingerprint,
}

/// Allocation-free Wi-Fi provider with fingerprint and trilateration modes.
#[derive(Clone, Copy, Debug)]
pub struct WifiProvider<'a> {
    access_points: &'a [WifiAccessPoint<'a>],
    fingerprints: &'a [WifiFingerprint<'a>],
    frame: Option<&'a WifiFrame<'a>>,
    config: WifiProviderConfig,
}

impl<'a> WifiProvider<'a> {
    /// Validate AP geometry, fingerprints, provider thresholds, and an optional frame.
    pub fn new(
        access_points: &'a [WifiAccessPoint<'a>],
        fingerprints: &'a [WifiFingerprint<'a>],
        frame: Option<&'a WifiFrame<'a>>,
        config: WifiProviderConfig,
    ) -> Result<Self, WifiError> {
        validate_access_point_geometry(access_points)?;
        config.validate()?;
        if config.method == WifiMethod::Fingerprint {
            validate_fingerprints(access_points, fingerprints)?;
        }
        if let Some(frame) = frame {
            validate_frame(access_points, frame)?;
            if frame.evidence_class != config.evidence_class {
                return Err(WifiError::EvidenceClassMismatch);
            }
        }
        Ok(Self {
            access_points,
            fingerprints,
            frame,
            config,
        })
    }

    /// Return the detailed result and explicit diagnostics for the latest frame.
    pub fn estimate_with_details(&self, now_utc: UtcTimestampMicros) -> WifiPositionEstimate<'a> {
        let Some(frame) = self.frame else {
            return WifiPositionEstimate {
                location: LocationEstimate::missing(
                    LocationSource::Wifi,
                    self.config.evidence_class,
                    UnknownReason::NoAccessPoints,
                ),
                local_position: None,
                rms_residual_m: None,
                fingerprint_error_db: None,
                used_ap_count: 0,
                rejected_ap_count: self.access_points.len() as u8,
            };
        };

        if now_utc.0 < frame.timestamp_utc.0 {
            return unknown_result(
                frame,
                now_utc,
                UnknownReason::ProviderUnavailable,
                0,
                self.access_points.len(),
            );
        }

        let mut points = [(0.0_f64, 0.0_f64); MAX_WIFI_ACCESS_POINTS];
        let mut ranges = [None; MAX_WIFI_ACCESS_POINTS];
        let mut observed = [None; MAX_WIFI_ACCESS_POINTS];
        let mut used_count = 0_usize;
        let mut rejected_count = 0_usize;

        for (index, access_point) in self.access_points.iter().enumerate() {
            points[index] = (access_point.x_m, access_point.y_m);
            let measurement = frame
                .measurements
                .iter()
                .find(|item| item.ap_id == access_point.ap_id);
            match measurement {
                Some(item)
                    if item.status == WifiMeasurementStatus::Valid
                        && item.timestamp_utc == frame.timestamp_utc =>
                {
                    if let Some(rssi) = item.rssi_dbm {
                        observed[index] = Some(rssi);
                        let exponent = (access_point.reference_rssi_dbm_at_1m - rssi)
                            / (10.0 * self.config.path_loss_exponent);
                        if let Some(distance) = pow10_bounded(exponent) {
                            if distance >= 0.1 && distance <= self.config.max_range_m {
                                ranges[index] = Some(distance);
                            }
                        }
                        used_count += 1;
                    } else {
                        rejected_count += 1;
                    }
                }
                _ => rejected_count += 1,
            }
        }

        if used_count < self.config.min_access_points {
            let reason = if used_count == 0 {
                UnknownReason::NoAccessPoints
            } else {
                UnknownReason::InsufficientEvidence
            };
            return unknown_result(frame, frame.timestamp_utc, reason, used_count, rejected_count);
        }

        let (x_m, y_m, rms_residual_m, fingerprint_error_db, accuracy_m, confidence) =
            match self.config.method {
                WifiMethod::Trilateration => {
                    let Some((x, y, residual)) = solve_2d_trilateration(
                        &points[..self.access_points.len()],
                        &ranges[..self.access_points.len()],
                    ) else {
                        return unknown_result(
                            frame,
                            frame.timestamp_utc,
                            UnknownReason::InsufficientEvidence,
                            used_count,
                            rejected_count,
                        );
                    };
                    if residual > self.config.max_residual_m {
                        return unknown_result(
                            frame,
                            frame.timestamp_utc,
                            UnknownReason::ConflictingSources,
                            used_count,
                            rejected_count,
                        );
                    }
                    (
                        x,
                        y,
                        Some(residual),
                        None,
                        residual + self.config.noise_floor_m,
                        1.0 / (1.0 + residual / self.config.max_residual_m),
                    )
                }
                WifiMethod::Fingerprint => {
                    let Some((x, y, error_db, spread_m)) = estimate_fingerprint(
                        self.fingerprints,
                        &observed[..self.access_points.len()],
                        used_count,
                    ) else {
                        return unknown_result(
                            frame,
                            frame.timestamp_utc,
                            UnknownReason::InsufficientEvidence,
                            used_count,
                            rejected_count,
                        );
                    };
                    if error_db > self.config.max_fingerprint_error_db {
                        return unknown_result(
                            frame,
                            frame.timestamp_utc,
                            UnknownReason::ConflictingSources,
                            used_count,
                            rejected_count,
                        );
                    }
                    (
                        x,
                        y,
                        None,
                        Some(error_db),
                        self.config.noise_floor_m
                            + error_db * self.config.accuracy_per_db_m
                            + spread_m,
                        1.0 / (1.0 + error_db / self.config.confidence_scale_db),
                    )
                }
            };

        let age_micros = now_utc.0 - frame.timestamp_utc.0;
        let freshness = if age_micros > self.config.max_age_micros {
            LocationFreshness::Stale
        } else {
            LocationFreshness::Fresh
        };
        let location = LocationEstimate {
            position: LocationPosition::Indoor(IndoorPosition {
                zone_id: frame.zone_id,
                floor: frame.floor,
            }),
            source: LocationSource::Wifi,
            evidence_class: frame.evidence_class,
            accuracy_m: Some(accuracy_m),
            confidence: Some(confidence),
            timestamp_utc: Some(frame.timestamp_utc),
            freshness,
        };

        WifiPositionEstimate {
            location,
            local_position: Some(WifiLocalPosition {
                x_m,
                y_m,
                zone_id: frame.zone_id,
                floor: frame.floor,
                coordinate_frame_id: frame.coordinate_frame_id,
            }),
            rms_residual_m,
            fingerprint_error_db,
            used_ap_count: used_count as u8,
            rejected_ap_count: rejected_count as u8,
        }
    }
}

impl LocationProvider for WifiProvider<'_> {
    fn source(&self) -> LocationSource {
        LocationSource::Wifi
    }

    fn estimate(&mut self, now_utc: UtcTimestampMicros) -> LocationEstimate {
        self.estimate_with_details(now_utc).location
    }
}

fn unknown_result<'a>(
    frame: &WifiFrame<'a>,
    timestamp: UtcTimestampMicros,
    reason: UnknownReason,
    used_count: usize,
    rejected_count: usize,
) -> WifiPositionEstimate<'a> {
    WifiPositionEstimate {
        location: LocationEstimate::unknown(
            LocationSource::Wifi,
            frame.evidence_class,
            reason,
            timestamp,
        ),
        local_position: None,
        rms_residual_m: None,
        fingerprint_error_db: None,
        used_ap_count: used_count as u8,
        rejected_ap_count: rejected_count as u8,
    }
}

fn validate_access_point_geometry(
    access_points: &[WifiAccessPoint<'_>],
) -> Result<(), WifiError> {
    if !(MIN_WIFI_ACCESS_POINTS..=MAX_WIFI_ACCESS_POINTS).contains(&access_points.len()) {
        return Err(WifiError::InvalidAccessPointCount);
    }
    let first = access_points[0];
    if first.ap_id.is_empty() || first.coordinate_frame_id.is_empty() || first.zone_id == 0 {
        return Err(WifiError::InvalidAccessPointIdentity);
    }
    for (index, access_point) in access_points.iter().enumerate() {
        if access_point.ap_id.is_empty() || access_point.coordinate_frame_id.is_empty() {
            return Err(WifiError::InvalidAccessPointIdentity);
        }
        if !access_point.x_m.is_finite()
            || !access_point.y_m.is_finite()
            || !access_point.reference_rssi_dbm_at_1m.is_finite()
            || !(-100.0..=-20.0).contains(&access_point.reference_rssi_dbm_at_1m)
        {
            return Err(WifiError::InvalidAccessPointCalibration);
        }
        if access_point.coordinate_frame_id != first.coordinate_frame_id {
            return Err(WifiError::MixedCoordinateFrames);
        }
        if access_point.zone_id != first.zone_id {
            return Err(WifiError::MixedZones);
        }
        if access_point.floor != first.floor {
            return Err(WifiError::MixedFloors);
        }
        for previous in &access_points[..index] {
            if previous.ap_id == access_point.ap_id {
                return Err(WifiError::DuplicateAccessPointId);
            }
            let dx = previous.x_m - access_point.x_m;
            let dy = previous.y_m - access_point.y_m;
            if dx * dx + dy * dy <= GEOMETRY_EPSILON {
                return Err(WifiError::DuplicateAccessPointPosition);
            }
        }
    }

    let mut non_collinear = false;
    for first_index in 0..access_points.len() {
        for second_index in first_index + 1..access_points.len() {
            for third_index in second_index + 1..access_points.len() {
                let first = access_points[first_index];
                let second = access_points[second_index];
                let third = access_points[third_index];
                let area_twice = (second.x_m - first.x_m) * (third.y_m - first.y_m)
                    - (second.y_m - first.y_m) * (third.x_m - first.x_m);
                if area_twice.abs() > GEOMETRY_EPSILON {
                    non_collinear = true;
                }
            }
        }
    }
    if !non_collinear {
        return Err(WifiError::DegenerateGeometry);
    }
    Ok(())
}

fn validate_fingerprints(
    access_points: &[WifiAccessPoint<'_>],
    fingerprints: &[WifiFingerprint<'_>],
) -> Result<(), WifiError> {
    if fingerprints.len() < 3 || fingerprints.len() > MAX_FINGERPRINTS {
        return Err(WifiError::InvalidFingerprint);
    }
    let first = access_points[0];
    for (index, fingerprint) in fingerprints.iter().enumerate() {
        if fingerprint.reference_id.is_empty()
            || !fingerprint.x_m.is_finite()
            || !fingerprint.y_m.is_finite()
            || fingerprint.rssi_dbm.len() != access_points.len()
            || fingerprint.zone_id != first.zone_id
            || fingerprint.floor != first.floor
            || fingerprint.coordinate_frame_id != first.coordinate_frame_id
            || fingerprints[..index]
                .iter()
                .any(|previous| previous.reference_id == fingerprint.reference_id)
        {
            return Err(WifiError::InvalidFingerprint);
        }
        if fingerprint
            .rssi_dbm
            .iter()
            .any(|value| !value.is_finite() || !(-127.0..=-1.0).contains(value))
        {
            return Err(WifiError::InvalidFingerprint);
        }
    }
    Ok(())
}

fn validate_frame(
    access_points: &[WifiAccessPoint<'_>],
    frame: &WifiFrame<'_>,
) -> Result<(), WifiError> {
    let first = access_points[0];
    if frame.coordinate_frame_id.is_empty()
        || frame.coordinate_frame_id != first.coordinate_frame_id
        || frame.zone_id != first.zone_id
        || frame.floor != first.floor
    {
        return Err(WifiError::InvalidFrame);
    }
    for (index, measurement) in frame.measurements.iter().enumerate() {
        if !access_points
            .iter()
            .any(|access_point| access_point.ap_id == measurement.ap_id)
        {
            return Err(WifiError::UnknownAccessPoint);
        }
        if frame.measurements[..index]
            .iter()
            .any(|previous| previous.ap_id == measurement.ap_id)
        {
            return Err(WifiError::DuplicateMeasurement);
        }
        if measurement.timestamp_utc.0 > frame.timestamp_utc.0 {
            return Err(WifiError::FutureMeasurement);
        }
        let rssi_is_valid = matches!(
            measurement.rssi_dbm,
            Some(value) if value.is_finite() && (-127.0..=-1.0).contains(&value)
        );
        match measurement.status {
            WifiMeasurementStatus::Valid => {
                if !rssi_is_valid || measurement.timestamp_utc != frame.timestamp_utc {
                    return Err(WifiError::InvalidRssi);
                }
            }
            WifiMeasurementStatus::Stale => {
                if !rssi_is_valid {
                    return Err(WifiError::InvalidRssi);
                }
            }
            WifiMeasurementStatus::Missing
            | WifiMeasurementStatus::Invalid
            | WifiMeasurementStatus::TransportFault => {
                if measurement.rssi_dbm.is_some() {
                    return Err(WifiError::InvalidRssi);
                }
            }
        }
    }
    Ok(())
}

fn estimate_fingerprint(
    fingerprints: &[WifiFingerprint<'_>],
    observed: &[Option<f64>],
    used_count: usize,
) -> Option<(f64, f64, f64, f64)> {
    let mut best = [(f64::INFINITY, usize::MAX); 3];
    for (fingerprint_index, fingerprint) in fingerprints.iter().enumerate() {
        if fingerprint.rssi_dbm.len() != observed.len() {
            return None;
        }
        let mut squared_error = 0.0_f64;
        for (index, observed_rssi) in observed.iter().enumerate() {
            if let Some(value) = observed_rssi {
                let difference = value - fingerprint.rssi_dbm[index];
                squared_error += difference * difference;
            }
        }
        let error = sqrt_nonnegative(squared_error / used_count as f64);
        if !error.is_finite() {
            continue;
        }
        for slot in 0..best.len() {
            if error < best[slot].0 {
                for shift in (slot + 1..best.len()).rev() {
                    best[shift] = best[shift - 1];
                }
                best[slot] = (error, fingerprint_index);
                break;
            }
        }
    }

    if best[0].1 == usize::MAX {
        return None;
    }
    let mut weight_sum = 0.0_f64;
    let mut weighted_x = 0.0_f64;
    let mut weighted_y = 0.0_f64;
    let mut weighted_error = 0.0_f64;
    for (error, index) in best {
        if index == usize::MAX {
            continue;
        }
        let fingerprint = fingerprints[index];
        let weight = 1.0 / (0.25 + error);
        weight_sum += weight;
        weighted_x += fingerprint.x_m * weight;
        weighted_y += fingerprint.y_m * weight;
        weighted_error += error * weight;
    }
    if !weight_sum.is_finite() || weight_sum <= 0.0 {
        return None;
    }
    let x_m = weighted_x / weight_sum;
    let y_m = weighted_y / weight_sum;
    let mean_error_db = weighted_error / weight_sum;
    let mut spread_squared = 0.0_f64;
    for (error, index) in best {
        if index == usize::MAX {
            continue;
        }
        let fingerprint = fingerprints[index];
        let dx = fingerprint.x_m - x_m;
        let dy = fingerprint.y_m - y_m;
        let distance_squared = dx * dx + dy * dy;
        let weight = 1.0 / (0.25 + error);
        spread_squared += distance_squared * weight;
    }
    let spread_m = sqrt_nonnegative(spread_squared / weight_sum);
    if x_m.is_finite() && y_m.is_finite() && mean_error_db.is_finite() && spread_m.is_finite() {
        Some((x_m, y_m, mean_error_db, spread_m))
    } else {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const FRAME_ID: &str = "lab-floor-1";
    const TIMESTAMP: UtcTimestampMicros = UtcTimestampMicros(1_750_000_000_000_000);
    const ACCESS_POINTS: &[WifiAccessPoint<'static>] = &[
        WifiAccessPoint {
            ap_id: "ap0",
            x_m: 0.0,
            y_m: 0.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
            reference_rssi_dbm_at_1m: -45.0,
        },
        WifiAccessPoint {
            ap_id: "ap1",
            x_m: 10.0,
            y_m: 0.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
            reference_rssi_dbm_at_1m: -45.0,
        },
        WifiAccessPoint {
            ap_id: "ap2",
            x_m: 0.0,
            y_m: 10.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
            reference_rssi_dbm_at_1m: -45.0,
        },
        WifiAccessPoint {
            ap_id: "ap3",
            x_m: 10.0,
            y_m: 10.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
            reference_rssi_dbm_at_1m: -45.0,
        },
    ];

    const FP0: &[f64] = &[-58.9794, -61.5349, -63.1308, -64.2957];
    const FP1: &[f64] = &[-61.5349, -58.9794, -64.2957, -63.1308];
    const FP2: &[f64] = &[-61.1261, -62.8530, -58.9794, -62.8530];
    const FINGERPRINTS: &[WifiFingerprint<'static>] = &[
        WifiFingerprint {
            reference_id: "ref-4-3",
            x_m: 4.0,
            y_m: 3.0,
            rssi_dbm: FP0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
        },
        WifiFingerprint {
            reference_id: "ref-6-3",
            x_m: 6.0,
            y_m: 3.0,
            rssi_dbm: FP1,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
        },
        WifiFingerprint {
            reference_id: "ref-4-5",
            x_m: 4.0,
            y_m: 5.0,
            rssi_dbm: FP2,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
        },
    ];

    fn config(method: WifiMethod) -> WifiProviderConfig {
        WifiProviderConfig {
            method,
            min_access_points: 3,
            max_age_micros: 500_000,
            path_loss_exponent: 2.0,
            max_range_m: 100.0,
            noise_floor_m: 0.3,
            max_residual_m: 0.5,
            max_fingerprint_error_db: 8.0,
            accuracy_per_db_m: 0.5,
            confidence_scale_db: 5.0,
            evidence_class: EvidenceClass::Simulated,
        }
    }

    fn measurement(ap_id: &'static str, rssi_dbm: f64) -> WifiRssiMeasurement<'static> {
        WifiRssiMeasurement {
            ap_id,
            rssi_dbm: Some(rssi_dbm),
            status: WifiMeasurementStatus::Valid,
            timestamp_utc: TIMESTAMP,
        }
    }

    fn frame(measurements: &[WifiRssiMeasurement<'static>]) -> WifiFrame<'_> {
        WifiFrame {
            measurements,
            timestamp_utc: TIMESTAMP,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
            evidence_class: EvidenceClass::Simulated,
        }
    }

    #[test]
    fn test_wifi_fingerprint_matches_known_reference() {
        let measurements = [
            measurement("ap0", -58.9794),
            measurement("ap1", -61.5349),
            measurement("ap2", -63.1308),
            measurement("ap3", -64.2957),
        ];
        let frame = frame(&measurements);
        let provider =
            WifiProvider::new(ACCESS_POINTS, FINGERPRINTS, Some(&frame), config(WifiMethod::Fingerprint))
                .unwrap();
        let result = provider.estimate_with_details(TIMESTAMP);
        let local = result.local_position.unwrap();
        assert!((local.x_m - 4.0).abs() < 0.3);
        assert!((local.y_m - 3.0).abs() < 0.3);
        assert_eq!(result.location.source, LocationSource::Wifi);
        assert_eq!(result.location.evidence_class, EvidenceClass::Simulated);
        assert!(result.fingerprint_error_db.unwrap() < 0.5);
    }

    #[test]
    fn test_wifi_trilateration_matches_known_synthetic_position() {
        let measurements = [
            measurement("ap0", -58.9794),
            measurement("ap1", -61.5349),
            measurement("ap2", -63.1308),
            measurement("ap3", -64.2957),
        ];
        let frame = frame(&measurements);
        let provider = WifiProvider::new(
            ACCESS_POINTS,
            &[],
            Some(&frame),
            config(WifiMethod::Trilateration),
        )
        .unwrap();
        let result = provider.estimate_with_details(TIMESTAMP);
        let local = result.local_position.unwrap();
        assert!((local.x_m - 4.0).abs() < 0.05);
        assert!((local.y_m - 3.0).abs() < 0.05);
        assert!(result.rms_residual_m.unwrap() < 0.05);
    }

    #[test]
    fn test_wifi_sparse_or_conflicting_measurements_return_unavailable() {
        let sparse = [measurement("ap0", -58.9794), measurement("ap1", -61.5349)];
        let sparse_frame = frame(&sparse);
        let sparse_provider = WifiProvider::new(
            ACCESS_POINTS,
            FINGERPRINTS,
            Some(&sparse_frame),
            config(WifiMethod::Fingerprint),
        )
        .unwrap();
        assert!(matches!(
            sparse_provider.estimate_with_details(TIMESTAMP).location.position,
            LocationPosition::Unknown(_)
        ));

        let conflicting = [
            measurement("ap0", -58.9794),
            measurement("ap1", -61.5349),
            measurement("ap2", -63.1308),
            measurement("ap3", -95.0),
        ];
        let conflicting_frame = frame(&conflicting);
        let conflicting_provider = WifiProvider::new(
            ACCESS_POINTS,
            FINGERPRINTS,
            Some(&conflicting_frame),
            config(WifiMethod::Fingerprint),
        )
        .unwrap();
        assert!(matches!(
            conflicting_provider.estimate_with_details(TIMESTAMP).location.position,
            LocationPosition::Unknown(_)
        ));
    }

    #[test]
    fn test_wifi_accuracy_estimate_is_calibrated_against_synthetic_ground_truth() {
        let measurements = [
            measurement("ap0", -58.9794),
            measurement("ap1", -61.5349),
            measurement("ap2", -63.1308),
            measurement("ap3", -64.2957),
        ];
        let frame = frame(&measurements);
        let provider = WifiProvider::new(
            ACCESS_POINTS,
            FINGERPRINTS,
            Some(&frame),
            config(WifiMethod::Fingerprint),
        )
        .unwrap();
        let result = provider.estimate_with_details(TIMESTAMP);
        let local = result.local_position.unwrap();
        let dx = local.x_m - 4.0;
        let dy = local.y_m - 3.0;
        let error = sqrt_nonnegative(dx * dx + dy * dy);
        assert!(result.location.accuracy_m.unwrap() >= error);
    }

    #[test]
    fn test_wifi_source_and_provenance_are_explicit() {
        let measurements = [
            measurement("ap0", -58.9794),
            measurement("ap1", -61.5349),
            measurement("ap2", -63.1308),
            measurement("ap3", -64.2957),
        ];
        let frame = frame(&measurements);
        let provider = WifiProvider::new(
            ACCESS_POINTS,
            FINGERPRINTS,
            Some(&frame),
            config(WifiMethod::Fingerprint),
        )
        .unwrap();
        let result = provider.estimate_with_details(TIMESTAMP);
        assert_eq!(result.location.source, LocationSource::Wifi);
        assert_eq!(result.location.evidence_class, EvidenceClass::Simulated);
        assert!(matches!(result.location.position, LocationPosition::Indoor(_)));
    }

    #[test]
    fn test_wifi_invalid_fingerprint_configuration_fails_closed() {
        let invalid = [WifiFingerprint {
            reference_id: "bad",
            x_m: 1.0,
            y_m: 1.0,
            rssi_dbm: &[],
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
        }];
        assert_eq!(
            WifiProvider::new(
                ACCESS_POINTS,
                &invalid,
                None,
                config(WifiMethod::Fingerprint),
            )
            .unwrap_err(),
            WifiError::InvalidFingerprint
        );
    }
}
