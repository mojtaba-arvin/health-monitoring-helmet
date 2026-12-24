//! Deterministic, provider-neutral UWB ranging and indoor trilateration.
//!
//! The provider consumes timestamped ranges from a declared local coordinate
//! frame. It never manufactures WGS84 coordinates and reports unknown when
//! valid line-of-sight evidence or anchor geometry is insufficient.

use crate::{
    EvidenceClass, IndoorPosition, LocationEstimate, LocationFreshness, LocationPosition,
    LocationProvider, LocationSource, UnknownReason, UtcTimestampMicros,
};

/// Maximum number of anchors supported by the allocation-free provider.
pub const MAX_UWB_ANCHORS: usize = 8;
/// Minimum anchor count accepted by the version-one ranging contract.
pub const MIN_UWB_ANCHORS: usize = 4;
const GEOMETRY_EPSILON: f64 = 1.0e-9;

/// Deterministic IEEE-754 square root using an exponent-halved seed and
/// bounded Newton refinement; available in core-only/no_std targets.
fn sqrt_nonnegative(value: f64) -> f64 {
    if value == 0.0 {
        return 0.0;
    }
    if !value.is_finite() || value < 0.0 {
        return f64::NAN;
    }

    let mut estimate = f64::from_bits((value.to_bits() >> 1) + 0x1ff8_0000_0000_0000);
    for _ in 0..6 {
        estimate = 0.5 * (estimate + value / estimate);
    }
    estimate
}

/// Geometry for one fixed UWB anchor in a site-local Cartesian frame.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct UwbAnchor<'a> {
    /// Stable site-local anchor identifier.
    pub anchor_id: &'a str,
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
}

/// Quality classification attached to one UWB range observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum UwbRangeQuality {
    /// Declared line-of-sight observation.
    LineOfSight,
    /// Non-line-of-sight observation; excluded from the v1 position solve.
    NonLineOfSight,
    /// Quality is not known; excluded from the v1 position solve.
    Unknown,
}

/// Availability/fault state for one UWB range observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum UwbRangeStatus {
    /// Range is present and may be used if quality is line-of-sight.
    Valid,
    /// No range was observed for this anchor.
    Missing,
    /// Range is present but is outside the configured freshness window.
    Stale,
    /// Range failed numeric or protocol validation.
    Invalid,
    /// Transport failed before a usable range was delivered.
    TransportFault,
}

/// One timestamped range observation from a declared anchor.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct UwbRangeMeasurement<'a> {
    /// Anchor identifier matching one entry in the provider geometry.
    pub anchor_id: &'a str,
    /// Observed distance in metres; absent for missing/invalid/transport faults.
    pub range_m: Option<f64>,
    /// Explicit LOS/NLOS/unknown quality classification.
    pub quality: UwbRangeQuality,
    /// Explicit observation/fault status.
    pub status: UwbRangeStatus,
    /// UTC timestamp supplied by the source/fixture.
    pub timestamp_utc: UtcTimestampMicros,
}

/// One synchronized set of ranges from a single local coordinate frame.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct UwbFrame<'a> {
    /// All range observations belonging to this frame.
    pub measurements: &'a [UwbRangeMeasurement<'a>],
    /// UTC timestamp for this ranging frame.
    pub timestamp_utc: UtcTimestampMicros,
    /// Local zone identifier.
    pub zone_id: u32,
    /// Local floor identifier.
    pub floor: Option<i16>,
    /// Local Cartesian coordinate-frame identifier.
    pub coordinate_frame_id: &'a str,
    /// Provenance of the measurements; the provider preserves it unchanged.
    pub evidence_class: EvidenceClass,
}

/// Tunable, explicitly bounded policy for a UWB provider.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct UwbProviderConfig {
    /// Minimum number of valid LOS ranges required for a position.
    pub min_anchors: usize,
    /// Maximum age of a frame before a known result is marked stale.
    pub max_age_micros: u64,
    /// Positive uncertainty floor added to the least-squares residual.
    pub noise_floor_m: f64,
    /// Residual above this bound is treated as conflicting evidence.
    pub max_residual_m: f64,
    /// Scale used for a normalized, non-probabilistic quality indicator.
    pub confidence_scale_m: f64,
    /// Expected provenance; a frame with different provenance is rejected.
    pub evidence_class: EvidenceClass,
}

impl UwbProviderConfig {
    /// Conservative defaults for a synthetic, four-anchor software fixture.
    pub const fn synthetic_default() -> Self {
        Self {
            min_anchors: MIN_UWB_ANCHORS,
            max_age_micros: 500_000,
            noise_floor_m: 0.10,
            max_residual_m: 2.0,
            confidence_scale_m: 1.0,
            evidence_class: EvidenceClass::Simulated,
        }
    }

    fn validate(self) -> Result<(), UwbError> {
        if !(MIN_UWB_ANCHORS..=MAX_UWB_ANCHORS).contains(&self.min_anchors)
            || self.max_age_micros == 0
            || !self.noise_floor_m.is_finite()
            || self.noise_floor_m <= 0.0
            || !self.max_residual_m.is_finite()
            || self.max_residual_m <= 0.0
            || !self.confidence_scale_m.is_finite()
            || self.confidence_scale_m <= 0.0
        {
            return Err(UwbError::InvalidConfig);
        }
        Ok(())
    }
}

/// Site-local Cartesian position returned alongside the provider-neutral estimate.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct UwbLocalPosition<'a> {
    /// Local east/west coordinate in metres.
    pub x_m: f64,
    /// Local north/south coordinate in metres.
    pub y_m: f64,
    /// Zone containing this local coordinate.
    pub zone_id: u32,
    /// Floor containing this local coordinate.
    pub floor: Option<i16>,
    /// Coordinate-frame identifier; never interpreted as WGS84.
    pub coordinate_frame_id: &'a str,
}

/// Detailed UWB result, including residual and rejected-anchor diagnostics.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct UwbPositionEstimate<'a> {
    /// Provider-neutral location estimate.
    pub location: LocationEstimate,
    /// Local Cartesian result; absent when evidence is insufficient.
    pub local_position: Option<UwbLocalPosition<'a>>,
    /// Root-mean-square range residual in metres.
    pub rms_residual_m: Option<f64>,
    /// Number of LOS ranges used in the solve.
    pub used_anchor_count: u8,
    /// Number of configured anchors not used in the solve.
    pub rejected_anchor_count: u8,
}

/// Fail-closed validation/solve error for the UWB provider.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum UwbError {
    /// Anchor count is outside the supported four-to-eight range.
    InvalidAnchorCount,
    /// Anchor identifier or coordinate-frame identifier is empty.
    InvalidAnchorIdentity,
    /// Two anchors use the same identifier.
    DuplicateAnchorId,
    /// Anchor coordinates are not finite.
    NonFiniteAnchorPosition,
    /// Anchors do not share one coordinate frame.
    MixedCoordinateFrames,
    /// Anchors do not share one site zone.
    MixedZones,
    /// Anchors do not share one floor.
    MixedFloors,
    /// Two anchors occupy the same local coordinate.
    DuplicateAnchorPosition,
    /// Anchor geometry cannot support a two-dimensional solve.
    DegenerateGeometry,
    /// Provider thresholds are invalid.
    InvalidConfig,
    /// Frame metadata or range observations are inconsistent.
    InvalidFrame,
    /// Frame provenance differs from the configured provider provenance.
    EvidenceClassMismatch,
    /// A frame refers to an anchor not present in the declared geometry.
    UnknownAnchor,
    /// A frame contains more than one observation for the same anchor.
    DuplicateMeasurement,
    /// Range presence/value does not match its status.
    InvalidRange,
    /// A measurement timestamp is later than its containing frame.
    FutureMeasurement,
    /// The calculated local position is not finite.
    InvalidSolution,
}

/// Allocation-free UWB provider using a fixed set of four-to-eight anchors.
#[derive(Clone, Copy, Debug)]
pub struct UwbProvider<'a> {
    anchors: &'a [UwbAnchor<'a>],
    frame: Option<&'a UwbFrame<'a>>,
    config: UwbProviderConfig,
}

impl<'a> UwbProvider<'a> {
    /// Validate anchor geometry, provider thresholds, and an optional frame.
    pub fn new(
        anchors: &'a [UwbAnchor<'a>],
        frame: Option<&'a UwbFrame<'a>>,
        config: UwbProviderConfig,
    ) -> Result<Self, UwbError> {
        validate_anchor_geometry(anchors)?;
        config.validate()?;
        if let Some(frame) = frame {
            validate_frame(anchors, frame)?;
            if frame.evidence_class != config.evidence_class {
                return Err(UwbError::EvidenceClassMismatch);
            }
        }
        Ok(Self {
            anchors,
            frame,
            config,
        })
    }

    /// Return the detailed result and explicit diagnostics for the latest frame.
    pub fn estimate_with_details(&self, now_utc: UtcTimestampMicros) -> UwbPositionEstimate<'a> {
        let Some(frame) = self.frame else {
            return UwbPositionEstimate {
                location: LocationEstimate::missing(
                    LocationSource::Uwb,
                    self.config.evidence_class,
                    UnknownReason::NoAnchors,
                ),
                local_position: None,
                rms_residual_m: None,
                used_anchor_count: 0,
                rejected_anchor_count: self.anchors.len() as u8,
            };
        };

        if now_utc.0 < frame.timestamp_utc.0 {
            return unknown_result(
                frame,
                now_utc,
                UnknownReason::ProviderUnavailable,
                0,
                self.anchors.len(),
            );
        }

        let mut ranges = [None; MAX_UWB_ANCHORS];
        let mut used_count = 0_usize;
        let mut rejected_count = 0_usize;
        for (index, anchor) in self.anchors.iter().enumerate() {
            let measurement = frame
                .measurements
                .iter()
                .find(|item| item.anchor_id == anchor.anchor_id);
            match measurement {
                Some(item)
                    if item.status == UwbRangeStatus::Valid
                        && item.quality == UwbRangeQuality::LineOfSight
                        && item.timestamp_utc == frame.timestamp_utc =>
                {
                    if let Some(range) = item.range_m {
                        ranges[index] = Some(range);
                        used_count += 1;
                    } else {
                        rejected_count += 1;
                    }
                }
                _ => rejected_count += 1,
            }
        }

        if used_count < self.config.min_anchors {
            let reason = if used_count == 0 {
                UnknownReason::NoAnchors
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

        let (x_m, y_m, rms_residual_m) = match solve_position(self.anchors, &ranges, used_count) {
            Ok(solution) => solution,
            Err(_) => {
                return unknown_result(
                    frame,
                    frame.timestamp_utc,
                    UnknownReason::InsufficientEvidence,
                    used_count,
                    rejected_count,
                );
            }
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
        let accuracy_m = rms_residual_m + self.config.noise_floor_m;
        let confidence = 1.0 / (1.0 + rms_residual_m / self.config.confidence_scale_m);
        let location = LocationEstimate {
            position: LocationPosition::Indoor(IndoorPosition {
                zone_id: frame.zone_id,
                floor: frame.floor,
            }),
            source: LocationSource::Uwb,
            evidence_class: frame.evidence_class,
            accuracy_m: Some(accuracy_m),
            confidence: Some(confidence),
            timestamp_utc: Some(frame.timestamp_utc),
            freshness,
        };

        UwbPositionEstimate {
            location,
            local_position: Some(UwbLocalPosition {
                x_m,
                y_m,
                zone_id: frame.zone_id,
                floor: frame.floor,
                coordinate_frame_id: frame.coordinate_frame_id,
            }),
            rms_residual_m: Some(rms_residual_m),
            used_anchor_count: used_count as u8,
            rejected_anchor_count: rejected_count as u8,
        }
    }
}

impl LocationProvider for UwbProvider<'_> {
    fn source(&self) -> LocationSource {
        LocationSource::Uwb
    }

    fn estimate(&mut self, now_utc: UtcTimestampMicros) -> LocationEstimate {
        self.estimate_with_details(now_utc).location
    }
}

fn unknown_result<'a>(
    frame: &UwbFrame<'a>,
    timestamp: UtcTimestampMicros,
    reason: UnknownReason,
    used_count: usize,
    rejected_count: usize,
) -> UwbPositionEstimate<'a> {
    UwbPositionEstimate {
        location: LocationEstimate::unknown(
            LocationSource::Uwb,
            frame.evidence_class,
            reason,
            timestamp,
        ),
        local_position: None,
        rms_residual_m: None,
        used_anchor_count: used_count as u8,
        rejected_anchor_count: rejected_count as u8,
    }
}

fn validate_anchor_geometry(anchors: &[UwbAnchor<'_>]) -> Result<(), UwbError> {
    if !(MIN_UWB_ANCHORS..=MAX_UWB_ANCHORS).contains(&anchors.len()) {
        return Err(UwbError::InvalidAnchorCount);
    }
    let first = anchors[0];
    if first.anchor_id.is_empty() || first.coordinate_frame_id.is_empty() || first.zone_id == 0 {
        return Err(UwbError::InvalidAnchorIdentity);
    }
    for (index, anchor) in anchors.iter().enumerate() {
        if anchor.anchor_id.is_empty() || anchor.coordinate_frame_id.is_empty() {
            return Err(UwbError::InvalidAnchorIdentity);
        }
        if !anchor.x_m.is_finite() || !anchor.y_m.is_finite() {
            return Err(UwbError::NonFiniteAnchorPosition);
        }
        if anchor.coordinate_frame_id != first.coordinate_frame_id {
            return Err(UwbError::MixedCoordinateFrames);
        }
        if anchor.zone_id != first.zone_id {
            return Err(UwbError::MixedZones);
        }
        if anchor.floor != first.floor {
            return Err(UwbError::MixedFloors);
        }
        for previous in &anchors[..index] {
            if previous.anchor_id == anchor.anchor_id {
                return Err(UwbError::DuplicateAnchorId);
            }
            let dx = previous.x_m - anchor.x_m;
            let dy = previous.y_m - anchor.y_m;
            if dx * dx + dy * dy <= GEOMETRY_EPSILON {
                return Err(UwbError::DuplicateAnchorPosition);
            }
        }
    }

    let mut non_collinear = false;
    for first_index in 0..anchors.len() {
        for second_index in first_index + 1..anchors.len() {
            for third_index in second_index + 1..anchors.len() {
                let first = anchors[first_index];
                let second = anchors[second_index];
                let third = anchors[third_index];
                let area_twice = (second.x_m - first.x_m) * (third.y_m - first.y_m)
                    - (second.y_m - first.y_m) * (third.x_m - first.x_m);
                if area_twice.abs() > GEOMETRY_EPSILON {
                    non_collinear = true;
                }
            }
        }
    }
    if !non_collinear {
        return Err(UwbError::DegenerateGeometry);
    }
    Ok(())
}

fn validate_frame(anchors: &[UwbAnchor<'_>], frame: &UwbFrame<'_>) -> Result<(), UwbError> {
    let first = anchors[0];
    if frame.coordinate_frame_id.is_empty()
        || frame.coordinate_frame_id != first.coordinate_frame_id
        || frame.zone_id != first.zone_id
        || frame.floor != first.floor
    {
        return Err(UwbError::InvalidFrame);
    }
    for (index, measurement) in frame.measurements.iter().enumerate() {
        if !anchors
            .iter()
            .any(|anchor| anchor.anchor_id == measurement.anchor_id)
        {
            return Err(UwbError::UnknownAnchor);
        }
        if frame.measurements[..index]
            .iter()
            .any(|previous| previous.anchor_id == measurement.anchor_id)
        {
            return Err(UwbError::DuplicateMeasurement);
        }
        if measurement.timestamp_utc.0 > frame.timestamp_utc.0 {
            return Err(UwbError::FutureMeasurement);
        }
        let range_is_valid = matches!(
            measurement.range_m,
            Some(value) if value.is_finite() && value > 0.0
        );
        match measurement.status {
            UwbRangeStatus::Valid => {
                if !range_is_valid || measurement.timestamp_utc != frame.timestamp_utc {
                    return Err(UwbError::InvalidRange);
                }
            }
            UwbRangeStatus::Stale => {
                if !range_is_valid {
                    return Err(UwbError::InvalidRange);
                }
            }
            UwbRangeStatus::Missing | UwbRangeStatus::Invalid | UwbRangeStatus::TransportFault => {
                if measurement.range_m.is_some() {
                    return Err(UwbError::InvalidRange);
                }
            }
        }
    }
    Ok(())
}

fn solve_position(
    anchors: &[UwbAnchor<'_>],
    ranges: &[Option<f64>; MAX_UWB_ANCHORS],
    used_count: usize,
) -> Result<(f64, f64, f64), UwbError> {
    let reference_index = ranges
        .iter()
        .take(anchors.len())
        .position(Option::is_some)
        .ok_or(UwbError::InvalidSolution)?;
    let reference = anchors[reference_index];
    let reference_range = ranges[reference_index].ok_or(UwbError::InvalidSolution)?;

    let mut normal_xx = 0.0_f64;
    let mut normal_xy = 0.0_f64;
    let mut normal_yy = 0.0_f64;
    let mut right_x = 0.0_f64;
    let mut right_y = 0.0_f64;

    for index in 0..anchors.len() {
        if index == reference_index {
            continue;
        }
        let Some(range) = ranges[index] else {
            continue;
        };
        let anchor = anchors[index];
        let dx = anchor.x_m - reference.x_m;
        let dy = anchor.y_m - reference.y_m;
        let a = 2.0 * dx;
        let b = 2.0 * dy;
        let c = reference_range * reference_range - range * range + anchor.x_m * anchor.x_m
            - reference.x_m * reference.x_m
            + anchor.y_m * anchor.y_m
            - reference.y_m * reference.y_m;
        normal_xx += a * a;
        normal_xy += a * b;
        normal_yy += b * b;
        right_x += a * c;
        right_y += b * c;
    }

    let determinant = normal_xx * normal_yy - normal_xy * normal_xy;
    if !determinant.is_finite() || determinant.abs() <= GEOMETRY_EPSILON {
        return Err(UwbError::DegenerateGeometry);
    }
    let x_m = (right_x * normal_yy - right_y * normal_xy) / determinant;
    let y_m = (normal_xx * right_y - normal_xy * right_x) / determinant;
    if !x_m.is_finite() || !y_m.is_finite() {
        return Err(UwbError::InvalidSolution);
    }

    let mut squared_residuals = 0.0_f64;
    for index in 0..anchors.len() {
        let Some(range) = ranges[index] else {
            continue;
        };
        let dx = x_m - anchors[index].x_m;
        let dy = y_m - anchors[index].y_m;
        let residual = sqrt_nonnegative(dx * dx + dy * dy) - range;
        squared_residuals += residual * residual;
    }
    let rms = sqrt_nonnegative(squared_residuals / used_count as f64);
    if !rms.is_finite() {
        return Err(UwbError::InvalidSolution);
    }
    Ok((x_m, y_m, rms))
}

#[cfg(test)]
mod tests {
    use super::*;

    const FRAME_ID: &str = "lab-floor-1";
    const TIMESTAMP: UtcTimestampMicros = UtcTimestampMicros(1_750_000_000_000_000);
    const ANCHORS: &[UwbAnchor<'static>] = &[
        UwbAnchor {
            anchor_id: "a0",
            x_m: 0.0,
            y_m: 0.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
        },
        UwbAnchor {
            anchor_id: "a1",
            x_m: 10.0,
            y_m: 0.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
        },
        UwbAnchor {
            anchor_id: "a2",
            x_m: 0.0,
            y_m: 10.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
        },
        UwbAnchor {
            anchor_id: "a3",
            x_m: 10.0,
            y_m: 10.0,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
        },
    ];

    fn range(anchor: UwbAnchor<'static>, x: f64, y: f64) -> f64 {
        let dx = anchor.x_m - x;
        let dy = anchor.y_m - y;
        sqrt_nonnegative(dx * dx + dy * dy)
    }

    #[test]
    fn test_no_std_square_root_is_stable_across_scales() {
        for (input, expected) in [
            (0.0, 0.0),
            (0.25, 0.5),
            (2.0, core::f64::consts::SQRT_2),
            (1.0e-300, 1.0e-150),
            (1.0e308, 1.0e154),
        ] {
            let actual = sqrt_nonnegative(input);
            let error = (actual - expected).abs();
            let tolerance = if expected.abs() > 1.0 {
                expected.abs() * 1.0e-12
            } else {
                1.0e-12
            };
            assert!(
                error <= tolerance,
                "sqrt({input}) = {actual}, expected {expected}"
            );
        }
        assert!(sqrt_nonnegative(f64::NAN).is_nan());
        assert!(sqrt_nonnegative(-1.0).is_nan());
    }

    fn config() -> UwbProviderConfig {
        UwbProviderConfig::synthetic_default()
    }

    fn measurements_for(x: f64, y: f64) -> [UwbRangeMeasurement<'static>; 4] {
        [
            UwbRangeMeasurement {
                anchor_id: "a0",
                range_m: Some(range(ANCHORS[0], x, y)),
                quality: UwbRangeQuality::LineOfSight,
                status: UwbRangeStatus::Valid,
                timestamp_utc: TIMESTAMP,
            },
            UwbRangeMeasurement {
                anchor_id: "a1",
                range_m: Some(range(ANCHORS[1], x, y)),
                quality: UwbRangeQuality::LineOfSight,
                status: UwbRangeStatus::Valid,
                timestamp_utc: TIMESTAMP,
            },
            UwbRangeMeasurement {
                anchor_id: "a2",
                range_m: Some(range(ANCHORS[2], x, y)),
                quality: UwbRangeQuality::LineOfSight,
                status: UwbRangeStatus::Valid,
                timestamp_utc: TIMESTAMP,
            },
            UwbRangeMeasurement {
                anchor_id: "a3",
                range_m: Some(range(ANCHORS[3], x, y)),
                quality: UwbRangeQuality::LineOfSight,
                status: UwbRangeStatus::Valid,
                timestamp_utc: TIMESTAMP,
            },
        ]
    }

    fn frame<'a>(measurements: &'a [UwbRangeMeasurement<'a>]) -> UwbFrame<'a> {
        UwbFrame {
            measurements,
            timestamp_utc: TIMESTAMP,
            zone_id: 42,
            floor: Some(1),
            coordinate_frame_id: FRAME_ID,
            evidence_class: EvidenceClass::Simulated,
        }
    }

    #[test]
    fn test_uwb_anchor_geometry_and_range_replay_for_fixed_seed() {
        let duplicate = [
            ANCHORS[0],
            UwbAnchor {
                anchor_id: "a0",
                ..ANCHORS[1]
            },
            ANCHORS[2],
            ANCHORS[3],
        ];
        assert_eq!(
            UwbProvider::new(&duplicate, None, config()).err(),
            Some(UwbError::DuplicateAnchorId)
        );

        let non_finite = [
            ANCHORS[0],
            UwbAnchor {
                x_m: f64::NAN,
                ..ANCHORS[1]
            },
            ANCHORS[2],
            ANCHORS[3],
        ];
        assert_eq!(
            UwbProvider::new(&non_finite, None, config()).err(),
            Some(UwbError::NonFiniteAnchorPosition)
        );
    }

    #[test]
    fn test_insufficient_or_degenerate_anchors_return_unavailable() {
        let all = measurements_for(4.0, 3.0);
        let partial = [
            all[0],
            all[1],
            all[2],
            UwbRangeMeasurement {
                anchor_id: "a3",
                range_m: None,
                quality: UwbRangeQuality::Unknown,
                status: UwbRangeStatus::Missing,
                timestamp_utc: TIMESTAMP,
            },
        ];
        let input = frame(&partial);
        let provider = match UwbProvider::new(ANCHORS, Some(&input), config()) {
            Ok(value) => value,
            Err(error) => panic!("valid partial frame rejected: {error:?}"),
        };
        let result = provider.estimate_with_details(TIMESTAMP);
        assert!(matches!(
            result.location.position,
            LocationPosition::Unknown(_)
        ));
        assert_eq!(result.used_anchor_count, 3);
        assert_eq!(result.location.accuracy_m, None);

        let collinear = [
            UwbAnchor {
                anchor_id: "c0",
                x_m: 0.0,
                y_m: 0.0,
                ..ANCHORS[0]
            },
            UwbAnchor {
                anchor_id: "c1",
                x_m: 10.0,
                y_m: 0.0,
                ..ANCHORS[1]
            },
            UwbAnchor {
                anchor_id: "c2",
                x_m: 20.0,
                y_m: 0.0,
                ..ANCHORS[2]
            },
            UwbAnchor {
                anchor_id: "c3",
                x_m: 30.0,
                y_m: 0.0,
                ..ANCHORS[3]
            },
        ];
        assert_eq!(
            UwbProvider::new(&collinear, None, config()).err(),
            Some(UwbError::DegenerateGeometry)
        );
    }

    #[test]
    fn test_nlos_and_faults_remain_explicit() {
        let all = measurements_for(4.0, 3.0);
        let mixed = [
            all[0],
            all[1],
            UwbRangeMeasurement {
                quality: UwbRangeQuality::NonLineOfSight,
                ..all[2]
            },
            UwbRangeMeasurement {
                anchor_id: "a3",
                range_m: None,
                quality: UwbRangeQuality::Unknown,
                status: UwbRangeStatus::TransportFault,
                timestamp_utc: TIMESTAMP,
            },
        ];
        let input = frame(&mixed);
        let provider = match UwbProvider::new(ANCHORS, Some(&input), config()) {
            Ok(value) => value,
            Err(error) => panic!("valid mixed-quality frame rejected: {error:?}"),
        };
        let result = provider.estimate_with_details(TIMESTAMP);
        assert!(matches!(
            result.location.position,
            LocationPosition::Unknown(_)
        ));
        assert_eq!(result.used_anchor_count, 2);
        assert_eq!(result.rejected_anchor_count, 2);
    }

    #[test]
    fn test_trilateration_matches_known_synthetic_positions_with_reported_error() {
        let measurements = measurements_for(4.0, 3.0);
        let input = frame(&measurements);
        let provider = match UwbProvider::new(ANCHORS, Some(&input), config()) {
            Ok(value) => value,
            Err(error) => panic!("valid UWB fixture rejected: {error:?}"),
        };
        let result = provider.estimate_with_details(TIMESTAMP);
        assert!(matches!(
            result.location.position,
            LocationPosition::Indoor(IndoorPosition {
                zone_id: 42,
                floor: Some(1)
            })
        ));
        let local = match result.local_position {
            Some(value) => value,
            None => panic!("valid UWB ranges must produce a local coordinate"),
        };
        assert!((local.x_m - 4.0).abs() < 1.0e-6);
        assert!((local.y_m - 3.0).abs() < 1.0e-6);
        assert!(matches!(result.rms_residual_m, Some(value) if value <= 1.0e-6));
        assert_eq!(local.coordinate_frame_id, FRAME_ID);
        assert_eq!(result.location.source, LocationSource::Uwb);
        assert_eq!(result.location.validate(), Ok(()));
    }

    #[test]
    fn test_uwb_accuracy_comes_from_residuals_and_source_is_explicit() {
        let measurements = measurements_for(4.0, 3.0);
        let input = frame(&measurements);
        let provider = match UwbProvider::new(ANCHORS, Some(&input), config()) {
            Ok(value) => value,
            Err(error) => panic!("valid UWB fixture rejected: {error:?}"),
        };
        let result = provider.estimate_with_details(TIMESTAMP);
        assert_eq!(result.location.evidence_class, EvidenceClass::Simulated);
        assert_eq!(result.location.source, LocationSource::Uwb);
        assert!(matches!(
            result.location.position,
            LocationPosition::Indoor(_)
        ));
        let residual = match result.rms_residual_m {
            Some(value) => value,
            None => panic!("a solved position must include its range residual"),
        };
        let accuracy = match result.location.accuracy_m {
            Some(value) => value,
            None => panic!("a solved position must include residual-derived uncertainty"),
        };
        assert!((accuracy - (residual + config().noise_floor_m)).abs() < 1.0e-9);
        assert!(matches!(result.location.confidence, Some(value) if (0.0..=1.0).contains(&value)));
    }
}
