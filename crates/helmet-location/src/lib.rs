#[[no_std]]

//! Provider-neutral contracts for the optional positioning domain.
//!
//! This crate contains no radio drivers, site maps, positioning algorithms,
//! clock access, or I/O. Providers receive an injected UTC timestamp and
//! report source, evidence, uncertainty, and freshness explicitly.

pub mod uwb;

/// Origin of a location estimate.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LocationSource {
    /// Global Navigation Satellite System provider.
    Gnss,
    /// Ultra-wideband ranging provider.
    Uwb,
    /// Bluetooth Low Energy proximity or direction-finding provider.
    Ble,
    /// Wi-Fi ranging or positioning provider.
    Wifi,
    /// Estimate produced by a later provider-fusion stage.
    Fused,
    /// The provider origin is not known.
    Unknown,
}

/// Provenance class for the measurements used by an estimate.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EvidenceClass {
    /// Deterministic or synthetic data; never evidence of physical position.
    Simulated,
    /// Data acquired from a physical source; not a certification of accuracy.
    Physical,
}

/// Age/availability state of the source observation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LocationFreshness {
    /// A current observation according to the provider's injected clock.
    Fresh,
    /// A previously observed position that must be presented as last-known.
    Stale,
    /// No usable observation is available.
    Missing,
}

/// UTC observation time represented as microseconds since the Unix epoch.
///
/// The value is supplied by the provider/caller; this crate does not read a
/// system clock or infer timestamps.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub struct UtcTimestampMicros(pub u64);

/// Coordinate reference system for geographic coordinates.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CoordinateReference {
    /// World Geodetic System 1984.
    Wgs84,
}

/// Geographic position with an explicit coordinate reference.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct GeographicPosition {
    /// Latitude in decimal degrees, within -90 through 90.
    pub latitude_deg: f64,
    /// Longitude in decimal degrees, within -180 through 180.
    pub longitude_deg: f64,
    /// Optional altitude in metres.
    pub altitude_m: Option<f64>,
    /// Datum/reference used for the latitude and longitude.
    pub reference: CoordinateReference,
}

impl GeographicPosition {
    /// Validate finite coordinates and their geographic bounds.
    pub fn validate(&self) -> Result<(), LocationValidationError> {
        if !self.latitude_deg.is_finite() || !self.longitude_deg.is_finite() {
            return Err(LocationValidationError::NonFiniteCoordinate);
        }
        if self.latitude_deg < -90.0 || self.latitude_deg > 90.0 {
            return Err(LocationValidationError::LatitudeOutOfRange);
        }
        if self.longitude_deg < -180.0 || self.longitude_deg > 180.0 {
            return Err(LocationValidationError::LongitudeOutOfRange);
        }
        if matches!(self.altitude_m, Some(value) if !value.is_finite()) {
            return Err(LocationValidationError::NonFiniteAltitude);
        }
        Ok(())
    }
}

/// Indoor location represented by a zone and optional floor, not fake GPS coordinates.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct IndoorPosition {
    /// Stable site-local zone identifier; zero is reserved as invalid.
    pub zone_id: u32,
    /// Site-local floor identifier; negative values may represent basements.
    pub floor: Option<i16>,
}

/// Why a provider cannot supply a known position.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum UnknownReason {
    /// A GNSS provider has no usable fix.
    NoFix,
    /// No usable UWB anchors are available.
    NoAnchors,
    /// No usable BLE beacons are available.
    NoBeacons,
    /// No usable Wi-Fi ranging/access-point observations are available.
    NoAccessPoints,
    /// Available evidence is insufficient to identify a position.
    InsufficientEvidence,
    /// The provider is unavailable or faulted.
    ProviderUnavailable,
    /// The provider has not been configured.
    NotConfigured,
    /// Provider observations conflict and cannot be reconciled.
    ConflictingSources,
}

/// Explicit unknown-position state with a typed reason.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct UnknownPosition {
    /// Reason that no known geographic or indoor position is available.
    pub reason: UnknownReason,
}

/// Position representation; indoor and unknown states never invent coordinates.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum LocationPosition {
    /// Geographic coordinates with an explicit reference system.
    Geographic(GeographicPosition),
    /// Site-local indoor zone and optional floor.
    Indoor(IndoorPosition),
    /// No known geographic or indoor position.
    Unknown(UnknownPosition),
}

/// Provider-neutral location estimate and its provenance/quality metadata.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct LocationEstimate {
    /// Geographic, indoor, or explicitly unknown position.
    pub position: LocationPosition,
    /// Provider/source that produced this estimate.
    pub source: LocationSource,
    /// Synthetic versus physical evidence provenance.
    pub evidence_class: EvidenceClass,
    /// Optional provider-reported uncertainty radius in metres; not a guarantee.
    pub accuracy_m: Option<f64>,
    /// Optional normalized provider quality indicator in the inclusive range 0–1.
    ///
    /// This is not a calibrated probability unless provider-specific evidence
    /// establishes that interpretation.
    pub confidence: Option<f64>,
    /// Source observation time in UTC; absent only for a missing observation.
    pub timestamp_utc: Option<UtcTimestampMicros>,
    /// Explicit freshness/availability state.
    pub freshness: LocationFreshness,
}

impl LocationEstimate {
    /// Build an explicit missing estimate without fabricating coordinates or time.
    pub const fn missing(
        source: LocationSource,
        evidence_class: EvidenceClass,
        reason: UnknownReason,
    ) -> Self {
        Self {
            position: LocationPosition::Unknown(UnknownPosition { reason }),
            source,
            evidence_class,
            accuracy_m: None,
            confidence: None,
            timestamp_utc: None,
            freshness: LocationFreshness::Missing,
        }
    }

    /// Build a current but unknown estimate with an explicit observation time.
    pub const fn unknown(
        source: LocationSource,
        evidence_class: EvidenceClass,
        reason: UnknownReason,
        timestamp_utc: UtcTimestampMicros,
    ) -> Self {
        Self {
            position: LocationPosition::Unknown(UnknownPosition { reason }),
            source,
            evidence_class,
            accuracy_m: None,
            confidence: None,
            timestamp_utc: Some(timestamp_utc),
            freshness: LocationFreshness::Fresh,
        }
    }

    /// Validate source, position, quality, and freshness consistency.
    pub fn validate(&self) -> Result<(), LocationValidationError> {
        if let Some(accuracy) = self.accuracy_m {
            if !accuracy.is_finite() || accuracy <= 0.0 {
                return Err(LocationValidationError::InvalidAccuracy);
            }
        }
        if let Some(confidence) = self.confidence {
            if !confidence.is_finite() || !(0.0..=1.0).contains(&confidence) {
                return Err(LocationValidationError::InvalidConfidence);
            }
        }

        match self.position {
            LocationPosition::Geographic(position) => position.validate()?,
            LocationPosition::Indoor(position) if position.zone_id == 0 => {
                return Err(LocationValidationError::IndoorZoneIdReserved);
            }
            LocationPosition::Indoor(_) | LocationPosition::Unknown(_) => {}
        }

        if matches!(self.position, LocationPosition::Unknown(_))
            && (self.accuracy_m.is_some() || self.confidence.is_some())
        {
            return Err(LocationValidationError::UnknownPositionHasQuality);
        }

        match self.freshness {
            LocationFreshness::Fresh => {
                if self.timestamp_utc.is_none() {
                    return Err(LocationValidationError::ObservedStateRequiresTimestamp);
                }
            }
            LocationFreshness::Stale => {
                if self.timestamp_utc.is_none() {
                    return Err(LocationValidationError::ObservedStateRequiresTimestamp);
                }
                if matches!(self.position, LocationPosition::Unknown(_)) {
                    return Err(LocationValidationError::StaleRequiresKnownPosition);
                }
            }
            LocationFreshness::Missing => {
                if !matches!(self.position, LocationPosition::Unknown(_)) {
                    return Err(LocationValidationError::MissingMustBeUnknown);
                }
                if self.timestamp_utc.is_some() {
                    return Err(LocationValidationError::MissingMustNotHaveTimestamp);
                }
            }
        }

        if self.source == LocationSource::Unknown
            && !matches!(self.position, LocationPosition::Unknown(_))
        {
            return Err(LocationValidationError::UnknownSourceMustNotHaveKnownPosition);
        }

        Ok(())
    }

    /// Validate an estimate and ensure its source matches the provider contract.
    pub fn validate_for_source(
        &self,
        expected_source: LocationSource,
    ) -> Result<(), LocationValidationError> {
        self.validate()?;
        if self.source != expected_source {
            return Err(LocationValidationError::SourceMismatch);
        }
        Ok(())
    }
}

/// Typed validation failure; invalid or unavailable positions remain fail-visible.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LocationValidationError {
    /// Latitude or longitude is not finite.
    NonFiniteCoordinate,
    /// Latitude is outside the inclusive -90 to 90 degree range.
    LatitudeOutOfRange,
    /// Longitude is outside the inclusive -180 to 180 degree range.
    LongitudeOutOfRange,
    /// Optional altitude is not finite.
    NonFiniteAltitude,
    /// Accuracy is non-finite or not strictly positive.
    InvalidAccuracy,
    /// Confidence is non-finite or outside the inclusive 0 to 1 range.
    InvalidConfidence,
    /// Indoor zone identifier zero is reserved.
    IndoorZoneIdReserved,
    /// Unknown positions cannot claim accuracy or confidence.
    UnknownPositionHasQuality,
    /// Fresh/stale observations must include their source timestamp.
    ObservedStateRequiresTimestamp,
    /// Missing observations must not contain a known position.
    MissingMustBeUnknown,
    /// Missing observations must not contain a timestamp.
    MissingMustNotHaveTimestamp,
    /// Stale observations must retain a known last position.
    StaleRequiresKnownPosition,
    /// Unknown source cannot claim a known geographic or indoor position.
    UnknownSourceMustNotHaveKnownPosition,
    /// Estimate source does not match the provider's declared source.
    SourceMismatch,
}

/// Provider interface; implementations inject time and never infer missing data.
///
/// Providers should return a missing estimate when no observation is available.
/// They must not substitute a default coordinate or hide stale data.
pub trait LocationProvider {
    /// Stable source identity declared by this provider.
    fn source(&self) -> LocationSource;

    /// Return the latest estimate using the caller-supplied UTC time.
    fn estimate(&mut self, now_utc: UtcTimestampMicros) -> LocationEstimate;
}

#[cfg(test)]
mod tests {
    use super::*;

    fn timestamp() -> UtcTimestampMicros {
        UtcTimestampMicros(1_750_000_000_000_000)
    }

    fn geographic_position() -> LocationPosition {
        LocationPosition::Geographic(GeographicPosition {
            latitude_deg: 12.5,
            longitude_deg: 23.75,
            altitude_m: Some(410.0),
            reference: CoordinateReference::Wgs84,
        })
    }

    #[test]
    fn test_location_estimate_preserves_source_accuracy_confidence_and_time() {
        let estimate = LocationEstimate {
            position: geographic_position(),
            source: LocationSource::Gnss,
            evidence_class: EvidenceClass::Physical,
            accuracy_m: Some(2.5),
            confidence: Some(0.92),
            timestamp_utc: Some(timestamp()),
            freshness: LocationFreshness::Fresh,
        };

        assert_eq!(estimate.validate(), Ok(()));
        assert_eq!(estimate.source, LocationSource::Gnss);
        assert_eq!(estimate.accuracy_m, Some(2.5));
        assert_eq!(estimate.confidence, Some(0.92));
        assert_eq!(estimate.timestamp_utc, Some(timestamp()));
        assert_eq!(estimate.evidence_class, EvidenceClass::Physical);
    }

    #[test]
    fn test_location_sources_include_simulated_or_physical_evidence_class() {
        let sources = [
            LocationSource::Gnss,
            LocationSource::Uwb,
            LocationSource::Ble,
            LocationSource::Wifi,
            LocationSource::Fused,
            LocationSource::Unknown,
        ];

        for source in sources {
            let simulated = LocationEstimate::unknown(
                source,
                EvidenceClass::Simulated,
                UnknownReason::InsufficientEvidence,
                timestamp(),
            );
            assert_eq!(simulated.validate(), Ok(()));
            assert_eq!(simulated.evidence_class, EvidenceClass::Simulated);
        }

        let physical = LocationEstimate::unknown(
            LocationSource::Gnss,
            EvidenceClass::Physical,
            UnknownReason::NoFix,
            timestamp(),
        );
        assert_eq!(physical.validate(), Ok(()));
        assert_eq!(physical.evidence_class, EvidenceClass::Physical);
    }

    #[test]
    fn test_missing_and_stale_locations_are_explicit() {
        let missing = LocationEstimate::missing(
            LocationSource::Gnss,
            EvidenceClass::Simulated,
            UnknownReason::NoFix,
        );
        assert_eq!(missing.freshness, LocationFreshness::Missing);
        assert_eq!(missing.timestamp_utc, None);
        assert_eq!(missing.validate(), Ok(()));

        let stale = LocationEstimate {
            position: geographic_position(),
            source: LocationSource::Uwb,
            evidence_class: EvidenceClass::Physical,
            accuracy_m: Some(3.0),
            confidence: Some(0.7),
            timestamp_utc: Some(timestamp()),
            freshness: LocationFreshness::Stale,
        };
        assert_eq!(stale.validate(), Ok(()));

        let stale_unknown = LocationEstimate {
            position: LocationPosition::Unknown(UnknownPosition {
                reason: UnknownReason::NoAnchors,
            }),
            source: LocationSource::Uwb,
            evidence_class: EvidenceClass::Physical,
            accuracy_m: None,
            confidence: None,
            timestamp_utc: Some(timestamp()),
            freshness: LocationFreshness::Stale,
        };
        assert_eq!(
            stale_unknown.validate(),
            Err(LocationValidationError::StaleRequiresKnownPosition)
        );
    }

    #[test]
    fn test_indoor_zone_and_floor_are_typed_without_fake_coordinates() {
        let estimate = LocationEstimate {
            position: LocationPosition::Indoor(IndoorPosition {
                zone_id: 42,
                floor: Some(-1),
            }),
            source: LocationSource::Uwb,
            evidence_class: EvidenceClass::Simulated,
            accuracy_m: Some(3.0),
            confidence: Some(0.8),
            timestamp_utc: Some(timestamp()),
            freshness: LocationFreshness::Fresh,
        };

        assert_eq!(estimate.validate(), Ok(()));
        match estimate.position {
            LocationPosition::Indoor(indoor) => {
                assert_eq!(indoor.zone_id, 42);
                assert_eq!(indoor.floor, Some(-1));
            }
            _ => panic!("indoor estimates must retain their typed zone/floor form"),
        }
    }

    #[test]
    fn test_unknown_location_is_valid_and_fail_visible() {
        let unknown = LocationEstimate::unknown(
            LocationSource::Wifi,
            EvidenceClass::Simulated,
            UnknownReason::NoAccessPoints,
            timestamp(),
        );

        assert_eq!(unknown.validate(), Ok(()));
        assert!(matches!(
            unknown.position,
            LocationPosition::Unknown(UnknownPosition {
                reason: UnknownReason::NoAccessPoints
            })
        ));
        assert_eq!(unknown.accuracy_m, None);
        assert_eq!(unknown.confidence, None);

        let missing_unknown_source = LocationEstimate::missing(
            LocationSource::Unknown,
            EvidenceClass::Physical,
            UnknownReason::ProviderUnavailable,
        );
        assert_eq!(missing_unknown_source.validate(), Ok(()));
    }

    struct InjectedClockProvider;

    impl LocationProvider for InjectedClockProvider {
        fn source(&self) -> LocationSource {
            LocationSource::Gnss
        }

        fn estimate(&mut self, now_utc: UtcTimestampMicros) -> LocationEstimate {
            LocationEstimate::unknown(
                self.source(),
                EvidenceClass::Simulated,
                UnknownReason::NoFix,
                now_utc,
            )
        }
    }

    #[test]
    fn test_provider_uses_injected_utc_time_and_declared_source() {
        let mut provider = InjectedClockProvider;
        let estimate = provider.estimate(timestamp());

        assert_eq!(estimate.validate_for_source(provider.source()), Ok(()));
        assert_eq!(estimate.timestamp_utc, Some(timestamp()));
    }

    #[test]
    fn test_invalid_coordinates_and_confidence_are_rejected() {
        let invalid_latitude = LocationEstimate {
            position: LocationPosition::Geographic(GeographicPosition {
                latitude_deg: 91.0,
                longitude_deg: 10.0,
                altitude_m: None,
                reference: CoordinateReference::Wgs84,
            }),
            source: LocationSource::Gnss,
            evidence_class: EvidenceClass::Simulated,
            accuracy_m: None,
            confidence: None,
            timestamp_utc: Some(timestamp()),
            freshness: LocationFreshness::Fresh,
        };
        assert_eq!(
            invalid_latitude.validate(),
            Err(LocationValidationError::LatitudeOutOfRange)
        );

        let invalid_confidence = LocationEstimate {
            position: geographic_position(),
            source: LocationSource::Gnss,
            evidence_class: EvidenceClass::Simulated,
            accuracy_m: Some(1.0),
            confidence: Some(1.1),
            timestamp_utc: Some(timestamp()),
            freshness: LocationFreshness::Fresh,
        };
        assert_eq!(
            invalid_confidence.validate(),
            Err(LocationValidationError::InvalidConfidence)
        );

        let unknown_source_with_coordinates = LocationEstimate {
            position: geographic_position(),
            source: LocationSource::Unknown,
            evidence_class: EvidenceClass::Physical,
            accuracy_m: Some(1.0),
            confidence: Some(0.5),
            timestamp_utc: Some(timestamp()),
            freshness: LocationFreshness::Fresh,
        };
        assert_eq!(
            unknown_source_with_coordinates.validate(),
            Err(LocationValidationError::UnknownSourceMustNotHaveKnownPosition)
        );
    }
}
