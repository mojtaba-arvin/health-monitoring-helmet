//! Deterministic BLE beacon RSSI positioning in a declared site-local frame.
//!
//! RSSI is converted to a bounded path-loss distance and solved against
//! configured beacon geometry. The provider never invents WGS84 coordinates
//! and returns an explicit unknown result when evidence is sparse or conflicts.

use crate::{
    pow10_bounded, solve_2d_trilateration, EvidenceClass, IndoorPosition, LocationEstimate,
    LocationFreshness, LocationPosition, LocationProvider, LocationSource, UnknownReason,
    UtcTimestampMicros,
};

/// Minimum number of BLE beacons required for a two-dimensional fix.
pub const MIN_BLE_BEACONS: usize = 3;
/// Maximum number of BLE beacons supported by the allocation-free provider.
pub const MAX_BLE_BEACONS: usize = 6;
const GEOMETRY_EPSILON: f64 = 1.0e-9;

/// Fixed beacon geometry and its calibrated one-metre reference RSSI.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BleBeacon<'a> {
    /// Stable site-local beacon identifier.
    pub beacon_id: &'a str,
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

/// Availability/fault state for one BLE RSSI observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BleMeasurementStatus {
    /// RSSI is present and may be used.
    Valid,
    /// No observation was received for this beacon.
    Missing,
    /// RSSI is present but outside the configured freshness window.
    Stale,
    /// RSSI failed numeric or protocol validation.
    Invalid,
    /// Transport failed before a usable observation was delivered.
    TransportFault,
}

/// One timestamped BLE RSSI observation.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BleRssiMeasurement<'a> {
    /// Beacon identifier matching one configured geometry entry.
    pub beacon_id: &'a str,
    /// Received signal strength in dBm; absent for missing/fault states.
    pub rssi_dbm: Option<f64>,
    /// Explicit availability/fault state.
    pub status: BleMeasurementStatus,
    /// UTC timestamp supplied by the source/fixture.
    pub timestamp_utc: UtcTimestampMicros,
}

/// One synchronized set of BLE measurements from a single local frame.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BleFrame<'a> {
    /// Observations belonging to this frame.
    pub measurements: &'a [BleRssiMeasurement<'a>],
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

/// Bounded RSSI path-loss and freshness policy for a BLE provider.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BleProviderConfig {
    /// Minimum number of valid beacon observations required for a fix.
    pub min_beacons: usize,
    /// Maximum age before a known result is marked stale.
    pub max_age_micros: u64,
    /// Path-loss exponent; 2.0 is a free-space-like synthetic default.
    pub path_loss_exponent: f64,
    /// Maximum distance accepted after RSSI conversion, in metres.
    pub max_range_m: f64,
    /// Positive uncertainty floor added to the geometric residual.
    pub noise_floor_m: f64,
    /// Residual above this bound is treated as conflicting evidence.
    pub max_residual_m: f64,
    /// Scale used for a normalized, non-probabilistic quality indicator.
    pub confidence_scale_m: f64,
    /// Expected provenance; a frame with different provenance is rejected.
    pub evidence_class: EvidenceClass,
}

impl BleProviderConfig {
    /// Conservative defaults for a synthetic, four-beacon software fixture.
    pub const fn synthetic_default() -> Self {
        Self {
            min_beacons: MIN_BLE_BEACONS,
            max_age_micros: 500_000,
            path_loss_exponent: 2.0,
            max_range_m: 50.0,
            noise_floor_m: 0.20,
            max_residual_m: 2.0,
            confidence_scale_m: 1.0,
            evidence_class: EvidenceClass::Simulated,
        }
    }

    fn validate(self) -> Result<(), BleError> {
        if !(MIN_BLE_BEACONS..=MAX_BLE_BEACONS).contains(&self.min_beacons)
            || self.max_age_micros == 0
            || !self.path_loss_exponent.is_finite()
            || !(1.0..=5.0).contains(&self.path_loss_exponent)
            || !self.max_range_m.is_finite()
            || self.max_range_m <= 0.1
            || !self.noise_floor_m.is_finite()
            || self.noise_floor_m <= 0.0
            || !self.max_residual_m.is_finite()
            || self.max_residual_m <= 0.0
            || !self.confidence_scale_m.is_finite()
            || self.confidence_scale_m <= 0.0
        {
            return Err(BleError::InvalidConfig);
        }
        Ok(())
    }
}

/// Site-local BLE result, never interpreted as geographic GPS coordinates.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BleLocalPosition<'a> {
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

/// Detailed BLE result with residual and rejected-beacon diagnostics.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BlePositionEstimate<'a> {
    /// Provider-neutral estimate and provenance.
    pub location: LocationEstimate,
    /// Local Cartesian result; absent when evidence is insufficient.
    pub local_position: Option<BleLocalPosition<'a>>,
    /// Root-mean-square range residual in metres.
    pub rms_residual_m: Option<f64>,
    /// Number of beacon observations used in the solve.
    pub used_beacon_count: u8,
    /// Number of configured beacons not used in the solve.
    pub rejected_beacon_count: u8,
}

/// Fail-closed validation/solve error for the BLE provider.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BleError {
    /// Beacon count is outside the supported three-to-six range.
    InvalidBeaconCount,
    /// Beacon identifier or coordinate-frame identifier is empty.
    InvalidBeaconIdentity,
    /// Two beacons use the same identifier.
    DuplicateBeaconId,
    /// Beacon coordinates or reference RSSI are invalid.
    InvalidBeaconCalibration,
    /// Beacons do not share one coordinate frame.
    MixedCoordinateFrames,
    /// Beacons do not share one site zone.
    MixedZones,
    /// Beacons do not share one floor.
    MixedFloors,
    /// Two beacons occupy the same local coordinate.
    DuplicateBeaconPosition,
    /// Beacon geometry cannot support a two-dimensional solve.
    DegenerateGeometry,
    /// Provider thresholds are invalid.
    InvalidConfig,
    /// Frame metadata or RSSI observations are inconsistent.
    InvalidFrame,
    /// Frame provenance differs from configured provider provenance.
    EvidenceClassMismatch,
    /// A frame refers to a beacon not present in the declared geometry.
    UnknownBeacon,
    /// A frame contains more than one observation for the same beacon.
    DuplicateMeasurement,
    /// RSSI presence/value does not match its status.
    InvalidRssi,
    /// A measurement timestamp is later than its containing frame.
    FutureMeasurement,
}

/// Allocation-free BLE provider using three-to-six configured beacons.
#[derive(Clone, Copy, Debug)]
pub struct BleProvider<'a> {
    beacons: &'a [BleBeacon<'a>],
    frame: Option<&'a BleFrame<'a>>,
    config: BleProviderConfig,
}

impl<'a> BleProvider<'a> {
    /// Validate beacon geometry, provider thresholds, and an optional frame.
    pub fn new(
        beacons: &'a [BleBeacon<'a>],
        frame: Option<&'a BleFrame<'a>>,
        config: BleProviderConfig,
    ) -> Result<Self, BleError> {
        validate_beacon_geometry(beacons)?;
        config.validate()?;
        if let Some(frame) = frame {
            validate_frame(beacons, frame)?;
            if frame.evidence_class != config.evidence_class {
                return Err(BleError::EvidenceClassMismatch);
            }
        }
        Ok(Self {
            beacons,
            frame,
            config,
        })
    }

    /// Return the detailed result and explicit diagnostics for the latest frame.
    pub fn estimate_with_details(&self, now_utc: UtcTimestampMicros) -> BlePositionEstimate<'a> {
        let Some(frame) = self.frame else {
            return BlePositionEstimate {
                location: LocationEstimate::missing(
                    LocationSource::Ble,
                    self.config.evidence_class,
                    UnknownReason::NoBeacons,
                ),
                local_position: None,
                rms_residual_m: None,
                used_beacon_count: 0,
                rejected_beacon_count: self.beacons.len() as u8,
            };
        };

        if now_utc.0 < frame.timestamp_utc.0 {
            return unknown_result(
                frame,
                now_utc,
                UnknownReason::ProviderUnavailable,
                0,
                self.beacons.len(),
            );
        }

        let mut points = [(0.0_f64, 0.0_f64); MAX_BLE_BEACONS];
        let mut ranges = [None; MAX_BLE_BEACONS];
        let mut used_count = 0_usize;
        let mut rejected_count = 0_usize;

        for (index, beacon) in self.beacons.iter().enumerate() {
            points[index] = (beacon.x_m, beacon.y_m);
            let measurement = frame
                .measurements
                .iter()
                .find(|item| item.beacon_id == beacon.beacon_id);
            match measurement {
                Some(item)
                    if item.status == BleMeasurementStatus::Valid
                        && item.timestamp_utc == frame.timestamp_utc =>
                {
                    if let Some(rssi) = item.rssi_dbm {
                        let exponent = (beacon.reference_rssi_dbm_at_1m - rssi)
                            / (10.0 * self.config.path_loss_exponent);
                        let distance = pow10_bounded(exponent);
                        match distance {
                            Some(value) if value >= 0.1 && value <= self.config.max_range_m => {
                                ranges[index] = Some(value);
                                used_count += 1;
                            }
                            _ => rejected_count += 1,
                        }
                    } else {
                        rejected_count += 1;
                    }
                }
                _ => rejected_count += 1,
            }
        }

        if used_count < self.config.min_beacons {
            let reason = if used_count == 0 {
                UnknownReason::NoBeacons
            } else {
                UnknownReason::InsufficientEvidence
            };
            return unknown_result(
                frame,
                frame.timestamp_utc,
                reason,
                used_count,
                rejected_count,
            );
        }

        let Some((x_m, y_m, rms_residual_m)) =
            solve_2d_trilateration(&points[..self.beacons.len()], &ranges[..self.beacons.len()])
        else {
            return unknown_result(
                frame,
                frame.timestamp_utc,
                UnknownReason::InsufficientEvidence,
                used_count,
                rejected_count,
            );
        };

        if rms_residual_m > self.config.max_residual_m {
            return unknown_result(
                frame,
                frame.timestamp_utc,
                UnknownReason::ConflictingSources,
                used_count,
                rejected_count,
            );
        }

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
            source: LocationSource::Ble,
            evidence_class: frame.evidence_class,
            accuracy_m: Some(rms_residual_m + self.config.noise_floor_m),
            confidence: Some(1.0 / (1.0 + rms_residual_m / self.config.confidence_scale_m)),
            timestamp_utc: Some(frame.timestamp_utc),
            freshness,
        };

        BlePositionEstimate {
            location,
            local_position: Some(BleLocalPosition {
                x_m,
                y_m,
                zone_id: frame.zone_id,
                floor: frame.floor,
                coordinate_frame_id: frame.coordinate_frame_id,
            }),
            rms_residual_m: Some(rms_residual_m),
            used_beacon_count: used_count as u8,
            rejected_beacon_count: rejected_count as u8,
        }
    }
}

impl LocationProvider for BleProvider<'_> {
    fn source(&self) -> LocationSource {
        LocationSource::Ble
    }

    fn estimate(&mut self, now_utc: UtcTimestampMicros) -> LocationEstimate {
        self.estimate_with_details(now_utc).location
    }
}

fn unknown_result<'a>(
    frame: &BleFrame<'a>,
    timestamp: UtcTimestampMicros,
    reason: UnknownReason,
    used_count: usize,
    rejected_count: usize,
) -> BlePositionEstimate<'a> {
    BlePositionEstimate {
        location: LocationEstimate::unknown(
            LocationSource::Ble,
            frame.evidence_class,
            reason,
            timestamp,
        ),
        local_position: None,
        rms_residual_m: None,
        used_beacon_count: used_count as u8,
        rejected_beacon_count: rejected_count as u8,
    }
}

fn validate_beacon_geometry(beacons: &[BleBeacon<'_>]) -> Result<(), BleError> {
    if !(MIN_BLE_BEACONS..=MAX_BLE_BEACONS).contains(&beacons.len()) {
        return Err(BleError::InvalidBeaconCount);
    }
    let first = beacons[0];
    if first.beacon_id.is_empty() || first.coordinate_frame_id.is_empty() || first.zone_id == 0 {
        return Err(BleError::InvalidBeaconIdentity);
    }
    for (index, beacon) in beacons.iter().enumerate() {
        if beacon.beacon_id.is_empty() || beacon.coordinate_frame_id.is_empty() {
            return Err(BleError::InvalidBeaconIdentity);
        }
        if !beacon.x_m.is_finite()
            || !beacon.y_m.is_finite()
            || !beacon.reference_rssi_dbm_at_1m.is_finite()
            || !(-100.0..=-20.0).contains(&beacon.reference_rssi_dbm_at_1m)
        {
            return Err(BleError::InvalidBeaconCalibration);
        }
        if beacon.coordinate_frame_id != first.coordinate_frame_id {
            return Err(BleError::MixedCoordinateFrames);
        }
        if beacon.zone_id != first.zone_id {
            return Err(BleError::MixedZones);
        }
        if beacon.floor != first.floor {
            return Err(BleError::MixedFloors);
        }
        for previous in &beacons[..index] {
            if previous.beacon_id == beacon.beacon_id {
                return Err(BleError::DuplicateBeaconId);
            }
            let dx = previous.x_m - beacon.x_m;
            let dy = previous.y_m - beacon.y_m;
            if dx * dx + dy * dy <= GEOMETRY_EPSILON {
                return Err(BleError::DuplicateBeaconPosition);
            }
        }
    }

    let mut non_collinear = false;
    for first_index in 0..beacons.len() {
        for second_index in first_index + 1..beacons.len() {
            for third_index in second_index + 1..beacons.len() {
                let first = beacons[first_index];
                let second = beacons[second_index];
                let third = beacons[third_index];
                let area_twice = (second.x_m - first.x_m) * (third.y_m - first.y_m)
                    - (second.y_m - first.y_m) * (third.x_m - first.x_m);
                if area_twice.abs() > GEOMETRY_EPSILON {
                    non_collinear = true;
                }
            }
        }
    }
    if !non_collinear {
        return Err(BleError::DegenerateGeometry);
    }
    Ok(())
}

fn validate_frame(beacons: &[BleBeacon<'_>], frame: &BleFrame<'_>) -> Result<(), BleError> {
    let first = beacons[0];
    if frame.coordinate_frame_id.is_empty()
        || frame.coordinate_frame_id != first.coordinate_frame_id
        || frame.zone_id != first.zone_id
        || frame.floor != first.floor
    {
        return Err(BleError::InvalidFrame);
    }
    for (index, measurement) in frame.measurements.iter().enumerate() {
        if !beacons
            .iter()
            .any(|beacon| beacon.beacon_id == measurement.beacon_id)
        {
            return Err(BleError::UnknownBeacon);
        }
        if frame.measurements[..index]
            .iter()
            .any(|previous| previous.beacon_id == measurement.beacon_id)
        {
            return Err(BleError::DuplicateMeasurement);
        }
        if measurement.timestamp_utc.0 > frame.timestamp_utc.0 {
            return Err(BleError::FutureMeasurement);
        }
        let rssi_is_valid = matches!(
            measurement.rssi_dbm,
            Some(value) if value.is_finite() && (-127.0..=-1.0).contains(&value)
        );
        match measurement.status {
            BleMeasurementStatus::Valid => {
                if !rssi_is_valid || measurement.timestamp_utc != frame.timestamp_utc {
                    return Err(BleError::InvalidRssi);
                }
            }
            BleMeasurementStatus::Stale => {
                if !rssi_is_valid {
                    return Err(BleError::InvalidRssi);
                }
            }
            BleMeasurementStatus::Missing
            | BleMeasurementStatus::Invalid
            | BleMeasurementStatus::TransportFault => {
                if measurement.rssi_dbm.is_some() {
                    return Err(BleError::InvalidRssi);
                }
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const FRAME_ID: &str = "lab-floor-1";
    const TIMESTAMP: UtcTimestampMicros = UtcTimestampMicros(1_750_000_000_000_000);
    const BEACONS: &[BleBeacon<'static>] = &[
        BleBeacon {
            beacon_id: "b0",
            x_m: 0.0,
            y_m: 0.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
            reference_rssi_dbm_at_1m: -59.0,
        },
        BleBeacon {
            beacon_id: "b1",
            x_m: 10.0,
            y_m: 0.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
            reference_rssi_dbm_at_1m: -59.0,
        },
        BleBeacon {
            beacon_id: "b2",
            x_m: 0.0,
            y_m: 10.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
            reference_rssi_dbm_at_1m: -59.0,
        },
        BleBeacon {
            beacon_id: "b3",
            x_m: 10.0,
            y_m: 10.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
            reference_rssi_dbm_at_1m: -59.0,
        },
    ];

    fn config() -> BleProviderConfig {
        BleProviderConfig {
            min_beacons: 3,
            max_age_micros: 500_000,
            path_loss_exponent: 2.0,
            max_range_m: 50.0,
            noise_floor_m: 0.2,
            max_residual_m: 0.5,
            confidence_scale_m: 1.0,
            evidence_class: EvidenceClass::Simulated,
        }
    }

    fn frame<'a>(measurements: &'a [BleRssiMeasurement<'static>]) -> BleFrame<'a> {
        BleFrame {
            measurements,
            timestamp_utc: TIMESTAMP,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
            evidence_class: EvidenceClass::Simulated,
        }
    }

    fn measurement(beacon_id: &'static str, rssi_dbm: f64) -> BleRssiMeasurement<'static> {
        BleRssiMeasurement {
            beacon_id,
            rssi_dbm: Some(rssi_dbm),
            status: BleMeasurementStatus::Valid,
            timestamp_utc: TIMESTAMP,
        }
    }

    #[test]
    fn test_ble_beacon_rssi_path_loss_matches_known_position() {
        let measurements = [
            measurement("b0", -72.9794),
            measurement("b1", -75.5349),
            measurement("b2", -77.1308),
            measurement("b3", -78.2957),
        ];
        let frame = frame(&measurements);
        let provider = BleProvider::new(BEACONS, Some(&frame), config()).unwrap();
        let result = provider.estimate_with_details(TIMESTAMP);
        let local = result.local_position.unwrap();
        assert!((local.x_m - 4.0).abs() < 0.05);
        assert!((local.y_m - 3.0).abs() < 0.05);
        assert_eq!(result.location.source, LocationSource::Ble);
        assert_eq!(result.location.evidence_class, EvidenceClass::Simulated);
        assert_eq!(result.location.freshness, LocationFreshness::Fresh);
        assert!(result.location.accuracy_m.unwrap() >= result.rms_residual_m.unwrap());
        assert_eq!(result.used_beacon_count, 4);
    }

    #[test]
    fn test_sparse_or_conflicting_beacons_return_low_confidence_or_unavailable() {
        let sparse = [measurement("b0", -72.9794), measurement("b1", -75.5349)];
        let sparse_frame = frame(&sparse);
        let sparse_provider = BleProvider::new(BEACONS, Some(&sparse_frame), config()).unwrap();
        let sparse_result = sparse_provider.estimate_with_details(TIMESTAMP);
        assert!(matches!(
            sparse_result.location.position,
            LocationPosition::Unknown(_)
        ));

        let conflicting = [
            measurement("b0", -72.9794),
            measurement("b1", -75.5349),
            measurement("b2", -77.1308),
            measurement("b3", -90.0),
        ];
        let conflicting_frame = frame(&conflicting);
        let conflicting_provider =
            BleProvider::new(BEACONS, Some(&conflicting_frame), config()).unwrap();
        let conflicting_result = conflicting_provider.estimate_with_details(TIMESTAMP);
        assert!(matches!(
            conflicting_result.location.position,
            LocationPosition::Unknown(_)
        ));
    }

    #[test]
    fn test_accuracy_estimate_is_calibrated_against_synthetic_ground_truth() {
        let measurements = [
            measurement("b0", -72.9794),
            measurement("b1", -75.5349),
            measurement("b2", -77.1308),
            measurement("b3", -78.2957),
        ];
        let frame = frame(&measurements);
        let provider = BleProvider::new(BEACONS, Some(&frame), config()).unwrap();
        let result = provider.estimate_with_details(TIMESTAMP);
        let local = result.local_position.unwrap();
        let actual_error = crate::sqrt_nonnegative(
            (local.x_m - 4.0) * (local.x_m - 4.0) + (local.y_m - 3.0) * (local.y_m - 3.0),
        );
        assert!(result.location.accuracy_m.unwrap() >= actual_error);
    }

    #[test]
    fn test_location_source_and_simulation_provenance_are_visible() {
        let measurements = [
            measurement("b0", -72.9794),
            measurement("b1", -75.5349),
            measurement("b2", -77.1308),
            measurement("b3", -78.2957),
        ];
        let frame = frame(&measurements);
        let provider = BleProvider::new(BEACONS, Some(&frame), config()).unwrap();
        let result = provider.estimate_with_details(TIMESTAMP);
        assert_eq!(result.location.source, LocationSource::Ble);
        assert_eq!(result.location.evidence_class, EvidenceClass::Simulated);
        assert!(matches!(
            result.location.position,
            LocationPosition::Indoor(_)
        ));
    }

    #[test]
    fn test_ble_config_and_geometry_fail_closed() {
        let mut invalid = config();
        invalid.path_loss_exponent = 0.0;
        assert_eq!(
            BleProvider::new(BEACONS, None, invalid).unwrap_err(),
            BleError::InvalidConfig
        );
        let duplicate = [BEACONS[0], BEACONS[0], BEACONS[2]];
        assert_eq!(
            validate_beacon_geometry(&duplicate).unwrap_err(),
            BleError::DuplicateBeaconId
        );
    }
}
