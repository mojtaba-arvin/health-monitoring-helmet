//! Versioned, fail-closed source selection for GNSS/UWB/BLE/Wi-Fi estimates.
//!
//! Qualification limits and per-site priorities are injected by the caller. This
//! module intentionally defines no production threshold defaults: illustrative
//! values belong only in deterministic tests or a separately approved policy.
//! Candidates are evaluated against the supplied clock; stale estimates are
//! never promoted to a current position and no previous position is retained.

use crate::{
    EvidenceClass, LocationEstimate, LocationFreshness, LocationPosition, LocationSource,
    UnknownReason, UtcTimestampMicros,
};

#[cfg(test)]
use crate::{CoordinateReference, GeographicPosition, IndoorPosition};

/// Maximum number of raw provider candidates accepted by one selection decision.
pub const MAX_LOCATION_PROVIDERS: usize = 4;
const SUPPORTED_SOURCES: [LocationSource; MAX_LOCATION_PROVIDERS] = [
    LocationSource::Gnss,
    LocationSource::Uwb,
    LocationSource::Ble,
    LocationSource::Wifi,
];

/// Declared environment used to choose a site-specific source priority.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SiteType {
    /// Indoor site; policy normally prefers local ranging/proximity sources.
    Indoor,
    /// Outdoor site; policy may prefer a qualified GNSS fix.
    Outdoor,
    /// Mixed indoor/outdoor site; policy supplies an explicit combined order.
    Mixed,
    /// Site classification is unavailable; selection fails closed.
    Unknown,
}

/// Ordered, bounded source preference for one site type.
///
/// Unused array entries must be `LocationSource::Unknown`. The policy validator
/// rejects duplicates, unsupported sources, and invalid lengths.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SourcePriority {
    /// Sources in descending preference order.
    pub sources: [LocationSource; MAX_LOCATION_PROVIDERS],
    /// Number of active entries in `sources`.
    pub len: u8,
}

impl SourcePriority {
    /// Construct a priority list. Call policy validation before using it.
    pub const fn new(sources: [LocationSource; MAX_LOCATION_PROVIDERS], len: u8) -> Self {
        Self { sources, len }
    }

    fn validate(self) -> bool {
        let len = self.len as usize;
        if len == 0 || len > MAX_LOCATION_PROVIDERS {
            return false;
        }
        for index in 0..len {
            let source = self.sources[index];
            if !is_provider_source(source) {
                return false;
            }
            for previous in 0..index {
                if self.sources[previous] == source {
                    return false;
                }
            }
        }
        for index in len..MAX_LOCATION_PROVIDERS {
            if self.sources[index] != LocationSource::Unknown {
                return false;
            }
        }
        true
    }

    fn contains(self, source: LocationSource) -> bool {
        self.sources[..self.len as usize].contains(&source)
    }
}

/// Provider-specific evidence required before a candidate can qualify.
///
/// These fields are summaries of the provider's explicit result, not inferred
/// from coordinates. Adapters must preserve missing/fault states as unavailable
/// or omit the corresponding metric.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum ProviderEvidence {
    /// Receiver fix validity, satellite count, and HDOP from the GNSS solution.
    Gnss {
        /// Receiver explicitly reports a valid navigation fix.
        fix_valid: bool,
        /// Satellites used by the navigation solution, if reported.
        satellites_used: Option<u8>,
        /// Receiver-reported HDOP; never converted into metres.
        hdop: Option<f64>,
    },
    /// Qualified line-of-sight ranging geometry from UWB.
    Uwb {
        /// Provider confirms that the anchor geometry is non-degenerate.
        geometry_qualified: bool,
        /// Count of valid line-of-sight ranges used by the solution.
        valid_los_ranges: u8,
        /// Provider-reported RMS range residual in metres.
        rms_residual_m: Option<f64>,
    },
    /// Qualified BLE beacon geometry and measurement count.
    Ble {
        /// Provider confirms that the beacon geometry is non-degenerate.
        geometry_qualified: bool,
        /// Count of valid beacon observations used by the solution.
        valid_beacons: u8,
        /// Provider-reported RMS range residual in metres.
        rms_residual_m: Option<f64>,
    },
    /// Qualified Wi-Fi fingerprint or ranging evidence.
    Wifi {
        /// Provider confirms that its local positioning evidence is usable.
        geometry_qualified: bool,
        /// Count of valid access-point observations used by the solution.
        valid_access_points: u8,
    },
}

/// One provider's current availability, estimate, and explicit qualification evidence.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ProviderCandidate {
    /// Stable source identity; must match both the estimate and evidence variant.
    pub source: LocationSource,
    /// False when the provider is absent, disconnected, faulted, or disabled.
    pub available: bool,
    /// Provider-neutral estimate, including source, quality, provenance, and freshness.
    pub estimate: LocationEstimate,
    /// Provider-specific evidence; absent when no usable evidence is available.
    pub evidence: Option<ProviderEvidence>,
}

/// Caller-supplied policy; no numeric qualification limits are hardcoded here.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct LocationSelectionPolicy {
    /// Non-zero policy revision recorded with every selection result.
    pub version: u16,
    /// Preference order for indoor sites.
    pub indoor_priority: SourcePriority,
    /// Preference order for outdoor sites.
    pub outdoor_priority: SourcePriority,
    /// Preference order for mixed sites.
    pub mixed_priority: SourcePriority,
    /// Maximum age of an estimate accepted as current.
    pub max_age_micros: u64,
    /// Whether deterministic/synthetic observations may be selected.
    pub allow_simulated: bool,
    /// Whether physical-source observations may be selected.
    pub allow_physical: bool,
    /// Optional minimum normalized provider confidence.
    pub min_confidence: Option<f64>,
    /// Optional maximum provider-reported uncertainty in metres.
    pub max_accuracy_m: Option<f64>,
    /// Minimum satellite count for a GNSS fix.
    pub min_gnss_satellites: u8,
    /// Optional maximum GNSS HDOP; HDOP is never interpreted as metres.
    pub max_gnss_hdop: Option<f64>,
    /// Minimum number of valid LOS UWB ranges.
    pub min_uwb_los_ranges: u8,
    /// Optional maximum UWB RMS range residual in metres.
    pub max_uwb_residual_m: Option<f64>,
    /// Minimum number of valid BLE beacon observations.
    pub min_ble_beacons: u8,
    /// Optional maximum BLE RMS range residual in metres.
    pub max_ble_residual_m: Option<f64>,
    /// Minimum number of valid Wi-Fi access-point observations.
    pub min_wifi_access_points: u8,
    /// Provenance to use for a current unknown result when no candidate qualifies.
    pub unknown_evidence_class: EvidenceClass,
}

impl LocationSelectionPolicy {
    /// Validate policy version, site priorities, and every configured threshold.
    pub fn validate(self) -> Result<(), PolicyValidationError> {
        if self.version == 0 {
            return Err(PolicyValidationError::UnsupportedVersion);
        }
        if self.max_age_micros == 0 {
            return Err(PolicyValidationError::InvalidAge);
        }
        if !self.allow_simulated && !self.allow_physical {
            return Err(PolicyValidationError::NoEvidenceClassAllowed);
        }
        if (self.unknown_evidence_class == EvidenceClass::Simulated && !self.allow_simulated)
            || (self.unknown_evidence_class == EvidenceClass::Physical && !self.allow_physical)
        {
            return Err(PolicyValidationError::UnknownEvidenceClassDisallowed);
        }
        if !self.indoor_priority.validate()
            || !self.outdoor_priority.validate()
            || !self.mixed_priority.validate()
        {
            return Err(PolicyValidationError::InvalidPriority);
        }
        if self.min_gnss_satellites == 0
            || self.min_uwb_los_ranges == 0
            || self.min_ble_beacons == 0
            || self.min_wifi_access_points == 0
        {
            return Err(PolicyValidationError::InvalidMinimumEvidence);
        }
        if !optional_positive(self.max_accuracy_m)
            || !optional_unit_interval(self.min_confidence)
            || !optional_positive(self.max_gnss_hdop)
            || !optional_positive(self.max_uwb_residual_m)
            || !optional_positive(self.max_ble_residual_m)
        {
            return Err(PolicyValidationError::InvalidThreshold);
        }
        Ok(())
    }

    fn priority_for(self, site_type: SiteType) -> Option<SourcePriority> {
        match site_type {
            SiteType::Indoor => Some(self.indoor_priority),
            SiteType::Outdoor => Some(self.outdoor_priority),
            SiteType::Mixed => Some(self.mixed_priority),
            SiteType::Unknown => None,
        }
    }
}

/// Policy configuration error; callers must correct the policy, not bypass it.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PolicyValidationError {
    /// Policy version zero is reserved.
    UnsupportedVersion,
    /// Maximum age must be non-zero.
    InvalidAge,
    /// At least one evidence class must be explicitly permitted.
    NoEvidenceClassAllowed,
    /// The unknown-result provenance is not permitted by this policy.
    UnknownEvidenceClassDisallowed,
    /// A site priority is empty, duplicated, unsupported, or has invalid padding.
    InvalidPriority,
    /// Every provider-specific minimum evidence count must be non-zero.
    InvalidMinimumEvidence,
    /// A configured numeric threshold is non-finite or outside its valid range.
    InvalidThreshold,
}

/// Invalid provider inventory or policy input.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SelectionError {
    /// The policy failed validation.
    InvalidPolicy(PolicyValidationError),
    /// More than four source candidates were supplied.
    TooManyProviders,
    /// A provider source appears more than once.
    DuplicateProvider,
    /// Fused/unknown sources cannot be used as raw provider candidates.
    UnsupportedProvider,
}

/// Why one provider candidate was not selected.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SourceRejectionReason {
    /// Provider is not installed, enabled, connected, or healthy.
    ProviderUnavailable,
    /// Provider is not permitted by this site's configured priority.
    NotAllowedForSiteType,
    /// Site type is unknown, so no source may be selected.
    SiteTypeUnknown,
    /// Candidate identity and estimate source do not agree.
    SourceMismatch,
    /// Provider-neutral estimate failed contract validation.
    InvalidEstimate,
    /// Candidate reports an unknown position rather than a usable fix.
    UnknownPosition,
    /// Candidate is explicitly stale.
    StaleObservation,
    /// Candidate has no observation.
    MissingObservation,
    /// Candidate timestamp is later than the injected decision clock.
    FutureObservation,
    /// Candidate age exceeds the configured policy limit.
    ObservationTooOld,
    /// Candidate provenance is disallowed by policy.
    EvidenceClassDisallowed,
    /// Policy requires accuracy but the provider did not report it.
    AccuracyUnavailable,
    /// Provider-reported accuracy exceeds the policy maximum.
    AccuracyExceeded,
    /// Policy requires confidence but the provider did not report it.
    ConfidenceUnavailable,
    /// Provider confidence is below the policy minimum.
    ConfidenceBelowMinimum,
    /// Provider-specific qualification evidence is absent.
    EvidenceMissing,
    /// Evidence variant does not match the candidate source.
    EvidenceSourceMismatch,
    /// GNSS receiver did not report a valid fix.
    GnssFixInvalid,
    /// GNSS satellite count is absent.
    GnssSatelliteCountMissing,
    /// GNSS satellite count is below the policy minimum.
    GnssSatellitesInsufficient,
    /// Policy requires HDOP but the receiver did not report it.
    GnssHdopMissing,
    /// GNSS HDOP is non-finite or non-positive.
    GnssHdopInvalid,
    /// GNSS HDOP exceeds the policy maximum.
    GnssHdopExceeded,
    /// UWB anchor geometry is not qualified.
    UwbGeometryInsufficient,
    /// UWB valid LOS range count is below the policy minimum.
    UwbRangesInsufficient,
    /// Policy requires a UWB residual but none was reported.
    UwbResidualMissing,
    /// UWB residual is non-finite or non-positive.
    UwbResidualInvalid,
    /// UWB residual exceeds the policy maximum.
    UwbResidualExceeded,
    /// BLE beacon geometry is not qualified.
    BleGeometryInsufficient,
    /// BLE valid beacon count is below the policy minimum.
    BleBeaconsInsufficient,
    /// Policy requires a BLE residual but none was reported.
    BleResidualMissing,
    /// BLE residual is non-finite or non-positive.
    BleResidualInvalid,
    /// BLE residual exceeds the policy maximum.
    BleResidualExceeded,
    /// Wi-Fi positioning evidence is not qualified.
    WifiGeometryInsufficient,
    /// Wi-Fi access-point count is below the policy minimum.
    WifiAccessPointsInsufficient,
    /// Candidate qualified but a higher-priority source was selected.
    LowerPriority,
}

/// Deterministic reason for the final selection decision.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SelectionReason {
    /// Highest-priority qualified source was selected.
    SelectedByPolicy,
    /// No configured source met the policy requirements.
    NoQualifiedProvider,
    /// Unknown site type prevented source selection.
    UnknownSiteType,
}

/// Auditable outcome for one candidate that was not selected.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SourceRejection {
    /// Source whose candidate was rejected or not preferred.
    pub source: LocationSource,
    /// Deterministic reason for not selecting the source.
    pub reason: SourceRejectionReason,
}

/// Selection result; when no source qualifies, `estimate` is explicitly unknown.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct LocationSelectionResult {
    /// Selected estimate or a current unknown estimate; never a cached last-known fix.
    pub estimate: LocationEstimate,
    /// Selected source, or Unknown when no provider qualified.
    pub selected_source: LocationSource,
    /// Zero-based index in the configured site priority, when selected.
    pub selected_priority: Option<u8>,
    /// Policy revision used to make the decision.
    pub policy_version: u16,
    /// Overall decision reason.
    pub reason: SelectionReason,
    /// Per-provider rejection/priority diagnostics in deterministic order.
    pub rejections: [Option<SourceRejection>; MAX_LOCATION_PROVIDERS],
    /// Number of populated entries in `rejections`.
    pub rejection_count: u8,
}

/// Select the first qualified provider in the versioned site-specific priority.
///
/// The caller supplies a single clock value and current candidate inventory.
/// No state is retained between calls; stale estimates are rejected rather than
/// reused as a last-known current position.
pub fn select_location(
    site_type: SiteType,
    candidates: &[ProviderCandidate],
    now_utc: UtcTimestampMicros,
    policy: LocationSelectionPolicy,
) -> Result<LocationSelectionResult, SelectionError> {
    policy.validate().map_err(SelectionError::InvalidPolicy)?;
    if candidates.len() > MAX_LOCATION_PROVIDERS {
        return Err(SelectionError::TooManyProviders);
    }
    for (index, candidate) in candidates.iter().enumerate() {
        if !is_provider_source(candidate.source) {
            return Err(SelectionError::UnsupportedProvider);
        }
        if candidates[..index]
            .iter()
            .any(|previous| previous.source == candidate.source)
        {
            return Err(SelectionError::DuplicateProvider);
        }
    }

    let mut result = LocationSelectionResult {
        estimate: LocationEstimate::unknown(
            LocationSource::Unknown,
            policy.unknown_evidence_class,
            UnknownReason::NotConfigured,
            now_utc,
        ),
        selected_source: LocationSource::Unknown,
        selected_priority: None,
        policy_version: policy.version,
        reason: SelectionReason::NoQualifiedProvider,
        rejections: [None; MAX_LOCATION_PROVIDERS],
        rejection_count: 0,
    };

    let Some(priority) = policy.priority_for(site_type) else {
        result.reason = SelectionReason::UnknownSiteType;
        for candidate in candidates {
            record_rejection(
                &mut result,
                candidate.source,
                SourceRejectionReason::SiteTypeUnknown,
            );
        }
        return Ok(result);
    };

    let any_available = candidates.iter().any(|candidate| candidate.available);
    let mut any_considered_available = false;
    let mut selected = false;

    for rank in 0..priority.len as usize {
        let source = priority.sources[rank];
        let Some(candidate) = candidates
            .iter()
            .find(|candidate| candidate.source == source)
        else {
            continue;
        };
        any_considered_available |= candidate.available;
        match qualify_candidate(candidate, now_utc, policy) {
            Ok(()) if !selected => {
                result.estimate = candidate.estimate;
                result.selected_source = source;
                result.selected_priority = Some(rank as u8);
                result.reason = SelectionReason::SelectedByPolicy;
                selected = true;
            }
            Ok(()) => record_rejection(&mut result, source, SourceRejectionReason::LowerPriority),
            Err(reason) => record_rejection(&mut result, source, reason),
        }
    }

    // Record candidates excluded by this site's configured priority in canonical
    // source order so diagnostics do not depend on inventory input order.
    for source in SUPPORTED_SOURCES {
        if !priority.contains(source)
            && candidates
                .iter()
                .any(|candidate| candidate.source == source)
        {
            record_rejection(
                &mut result,
                source,
                SourceRejectionReason::NotAllowedForSiteType,
            );
        }
    }

    if selected {
        return Ok(result);
    }

    let unknown_reason = if any_considered_available {
        UnknownReason::InsufficientEvidence
    } else if any_available {
        UnknownReason::NotConfigured
    } else {
        UnknownReason::ProviderUnavailable
    };
    result.estimate = LocationEstimate::unknown(
        LocationSource::Unknown,
        policy.unknown_evidence_class,
        unknown_reason,
        now_utc,
    );
    Ok(result)
}

fn qualify_candidate(
    candidate: &ProviderCandidate,
    now_utc: UtcTimestampMicros,
    policy: LocationSelectionPolicy,
) -> Result<(), SourceRejectionReason> {
    if !candidate.available {
        return Err(SourceRejectionReason::ProviderUnavailable);
    }
    if candidate.estimate.source != candidate.source {
        return Err(SourceRejectionReason::SourceMismatch);
    }
    if candidate.estimate.validate().is_err() {
        return Err(SourceRejectionReason::InvalidEstimate);
    }
    if matches!(candidate.estimate.position, LocationPosition::Unknown(_)) {
        return Err(SourceRejectionReason::UnknownPosition);
    }
    match candidate.estimate.freshness {
        LocationFreshness::Fresh => {}
        LocationFreshness::Stale => return Err(SourceRejectionReason::StaleObservation),
        LocationFreshness::Missing => return Err(SourceRejectionReason::MissingObservation),
    }
    let timestamp = candidate
        .estimate
        .timestamp_utc
        .ok_or(SourceRejectionReason::InvalidEstimate)?;
    if timestamp.0 > now_utc.0 {
        return Err(SourceRejectionReason::FutureObservation);
    }
    if now_utc.0 - timestamp.0 > policy.max_age_micros {
        return Err(SourceRejectionReason::ObservationTooOld);
    }
    match candidate.estimate.evidence_class {
        EvidenceClass::Simulated if !policy.allow_simulated => {
            return Err(SourceRejectionReason::EvidenceClassDisallowed);
        }
        EvidenceClass::Physical if !policy.allow_physical => {
            return Err(SourceRejectionReason::EvidenceClassDisallowed);
        }
        _ => {}
    }
    if let Some(maximum) = policy.max_accuracy_m {
        let accuracy = candidate
            .estimate
            .accuracy_m
            .ok_or(SourceRejectionReason::AccuracyUnavailable)?;
        if accuracy > maximum {
            return Err(SourceRejectionReason::AccuracyExceeded);
        }
    }
    if let Some(minimum) = policy.min_confidence {
        let confidence = candidate
            .estimate
            .confidence
            .ok_or(SourceRejectionReason::ConfidenceUnavailable)?;
        if confidence < minimum {
            return Err(SourceRejectionReason::ConfidenceBelowMinimum);
        }
    }

    let evidence = candidate
        .evidence
        .ok_or(SourceRejectionReason::EvidenceMissing)?;
    match (candidate.source, evidence) {
        (
            LocationSource::Gnss,
            ProviderEvidence::Gnss {
                fix_valid,
                satellites_used,
                hdop,
            },
        ) => {
            if !fix_valid {
                return Err(SourceRejectionReason::GnssFixInvalid);
            }
            let satellites =
                satellites_used.ok_or(SourceRejectionReason::GnssSatelliteCountMissing)?;
            if satellites < policy.min_gnss_satellites {
                return Err(SourceRejectionReason::GnssSatellitesInsufficient);
            }
            if let Some(value) = hdop {
                if !value.is_finite() || value <= 0.0 {
                    return Err(SourceRejectionReason::GnssHdopInvalid);
                }
            }
            if let Some(maximum) = policy.max_gnss_hdop {
                let value = hdop.ok_or(SourceRejectionReason::GnssHdopMissing)?;
                if value > maximum {
                    return Err(SourceRejectionReason::GnssHdopExceeded);
                }
            }
        }
        (
            LocationSource::Uwb,
            ProviderEvidence::Uwb {
                geometry_qualified,
                valid_los_ranges,
                rms_residual_m,
            },
        ) => {
            if !geometry_qualified {
                return Err(SourceRejectionReason::UwbGeometryInsufficient);
            }
            if valid_los_ranges < policy.min_uwb_los_ranges {
                return Err(SourceRejectionReason::UwbRangesInsufficient);
            }
            validate_residual(
                rms_residual_m,
                policy.max_uwb_residual_m,
                SourceRejectionReason::UwbResidualMissing,
                SourceRejectionReason::UwbResidualInvalid,
                SourceRejectionReason::UwbResidualExceeded,
            )?;
        }
        (
            LocationSource::Ble,
            ProviderEvidence::Ble {
                geometry_qualified,
                valid_beacons,
                rms_residual_m,
            },
        ) => {
            if !geometry_qualified {
                return Err(SourceRejectionReason::BleGeometryInsufficient);
            }
            if valid_beacons < policy.min_ble_beacons {
                return Err(SourceRejectionReason::BleBeaconsInsufficient);
            }
            validate_residual(
                rms_residual_m,
                policy.max_ble_residual_m,
                SourceRejectionReason::BleResidualMissing,
                SourceRejectionReason::BleResidualInvalid,
                SourceRejectionReason::BleResidualExceeded,
            )?;
        }
        (
            LocationSource::Wifi,
            ProviderEvidence::Wifi {
                geometry_qualified,
                valid_access_points,
            },
        ) => {
            if !geometry_qualified {
                return Err(SourceRejectionReason::WifiGeometryInsufficient);
            }
            if valid_access_points < policy.min_wifi_access_points {
                return Err(SourceRejectionReason::WifiAccessPointsInsufficient);
            }
        }
        _ => return Err(SourceRejectionReason::EvidenceSourceMismatch),
    }
    Ok(())
}

fn validate_residual(
    residual: Option<f64>,
    maximum: Option<f64>,
    missing: SourceRejectionReason,
    invalid: SourceRejectionReason,
    exceeded: SourceRejectionReason,
) -> Result<(), SourceRejectionReason> {
    if let Some(value) = residual {
        if !value.is_finite() || value <= 0.0 {
            return Err(invalid);
        }
    }
    if let Some(limit) = maximum {
        let value = residual.ok_or(missing)?;
        if value > limit {
            return Err(exceeded);
        }
    }
    Ok(())
}

fn record_rejection(
    result: &mut LocationSelectionResult,
    source: LocationSource,
    reason: SourceRejectionReason,
) {
    let index = result.rejection_count as usize;
    if index < MAX_LOCATION_PROVIDERS {
        result.rejections[index] = Some(SourceRejection { source, reason });
        result.rejection_count += 1;
    }
}

fn is_provider_source(source: LocationSource) -> bool {
    matches!(
        source,
        LocationSource::Gnss | LocationSource::Uwb | LocationSource::Ble | LocationSource::Wifi
    )
}

fn optional_positive(value: Option<f64>) -> bool {
    value.is_none_or(|number| number.is_finite() && number > 0.0)
}

fn optional_unit_interval(value: Option<f64>) -> bool {
    value.is_none_or(|number| number.is_finite() && (0.0..=1.0).contains(&number))
}

#[cfg(test)]
mod tests {
    use super::*;

    const NOW: UtcTimestampMicros = UtcTimestampMicros(100);

    fn policy() -> LocationSelectionPolicy {
        LocationSelectionPolicy {
            version: 1,
            indoor_priority: SourcePriority::new(
                [
                    LocationSource::Uwb,
                    LocationSource::Ble,
                    LocationSource::Wifi,
                    LocationSource::Unknown,
                ],
                3,
            ),
            outdoor_priority: SourcePriority::new(
                [
                    LocationSource::Gnss,
                    LocationSource::Uwb,
                    LocationSource::Ble,
                    LocationSource::Wifi,
                ],
                4,
            ),
            mixed_priority: SourcePriority::new(
                [
                    LocationSource::Gnss,
                    LocationSource::Uwb,
                    LocationSource::Ble,
                    LocationSource::Wifi,
                ],
                4,
            ),
            max_age_micros: 10,
            allow_simulated: true,
            allow_physical: true,
            min_confidence: Some(0.5),
            max_accuracy_m: Some(5.0),
            min_gnss_satellites: 6,
            max_gnss_hdop: Some(2.0),
            min_uwb_los_ranges: 4,
            max_uwb_residual_m: Some(0.5),
            min_ble_beacons: 3,
            max_ble_residual_m: Some(1.0),
            min_wifi_access_points: 3,
            unknown_evidence_class: EvidenceClass::Simulated,
        }
    }

    fn estimate(
        source: LocationSource,
        evidence_class: EvidenceClass,
        timestamp_utc: UtcTimestampMicros,
        freshness: LocationFreshness,
    ) -> LocationEstimate {
        let position = if source == LocationSource::Gnss {
            LocationPosition::Geographic(GeographicPosition {
                latitude_deg: 52.5200,
                longitude_deg: 13.4050,
                altitude_m: None,
                reference: CoordinateReference::Wgs84,
            })
        } else {
            LocationPosition::Indoor(IndoorPosition {
                zone_id: 42,
                floor: Some(1),
            })
        };
        LocationEstimate {
            position,
            source,
            evidence_class,
            accuracy_m: Some(1.0),
            confidence: Some(0.9),
            timestamp_utc: Some(timestamp_utc),
            freshness,
        }
    }

    fn candidate(source: LocationSource, evidence: ProviderEvidence) -> ProviderCandidate {
        ProviderCandidate {
            source,
            available: true,
            estimate: estimate(
                source,
                EvidenceClass::Physical,
                UtcTimestampMicros(95),
                LocationFreshness::Fresh,
            ),
            evidence: Some(evidence),
        }
    }

    fn unavailable(source: LocationSource) -> ProviderCandidate {
        ProviderCandidate {
            source,
            available: false,
            estimate: LocationEstimate::missing(
                source,
                EvidenceClass::Simulated,
                UnknownReason::ProviderUnavailable,
            ),
            evidence: None,
        }
    }

    fn rejection(
        result: &LocationSelectionResult,
        source: LocationSource,
    ) -> Option<SourceRejectionReason> {
        result.rejections[..result.rejection_count as usize]
            .iter()
            .flatten()
            .find(|item| item.source == source)
            .map(|item| item.reason)
    }

    #[test]
    fn test_outdoor_valid_gnss_fix_is_selected_when_qualified() {
        let candidates = [
            candidate(
                LocationSource::Gnss,
                ProviderEvidence::Gnss {
                    fix_valid: true,
                    satellites_used: Some(8),
                    hdop: Some(1.1),
                },
            ),
            unavailable(LocationSource::Uwb),
            unavailable(LocationSource::Ble),
            unavailable(LocationSource::Wifi),
        ];
        let result = select_location(SiteType::Outdoor, &candidates, NOW, policy()).unwrap();
        assert_eq!(result.selected_source, LocationSource::Gnss);
        assert_eq!(result.estimate.source, LocationSource::Gnss);
        assert_eq!(result.selected_priority, Some(0));
        assert_eq!(result.reason, SelectionReason::SelectedByPolicy);
    }

    #[test]
    fn test_indoor_uwb_requires_sufficient_geometry_and_quality() {
        let mut candidates = [
            unavailable(LocationSource::Gnss),
            candidate(
                LocationSource::Uwb,
                ProviderEvidence::Uwb {
                    geometry_qualified: false,
                    valid_los_ranges: 4,
                    rms_residual_m: Some(0.2),
                },
            ),
            unavailable(LocationSource::Ble),
            unavailable(LocationSource::Wifi),
        ];
        let result = select_location(SiteType::Indoor, &candidates, NOW, policy()).unwrap();
        assert_eq!(
            rejection(&result, LocationSource::Uwb),
            Some(SourceRejectionReason::UwbGeometryInsufficient),
        );
        assert_eq!(result.selected_source, LocationSource::Unknown);

        candidates[1].evidence = Some(ProviderEvidence::Uwb {
            geometry_qualified: true,
            valid_los_ranges: 3,
            rms_residual_m: Some(0.2),
        });
        let result = select_location(SiteType::Indoor, &candidates, NOW, policy()).unwrap();
        assert_eq!(
            rejection(&result, LocationSource::Uwb),
            Some(SourceRejectionReason::UwbRangesInsufficient),
        );

        candidates[1].evidence = Some(ProviderEvidence::Uwb {
            geometry_qualified: true,
            valid_los_ranges: 4,
            rms_residual_m: Some(0.8),
        });
        let result = select_location(SiteType::Indoor, &candidates, NOW, policy()).unwrap();
        assert_eq!(
            rejection(&result, LocationSource::Uwb),
            Some(SourceRejectionReason::UwbResidualExceeded),
        );

        candidates[1].evidence = Some(ProviderEvidence::Uwb {
            geometry_qualified: true,
            valid_los_ranges: 4,
            rms_residual_m: Some(0.2),
        });
        let result = select_location(SiteType::Indoor, &candidates, NOW, policy()).unwrap();
        assert_eq!(result.selected_source, LocationSource::Uwb);
    }

    #[test]
    fn test_ble_and_wifi_fallbacks_require_minimum_declared_evidence() {
        let mut candidates = [
            unavailable(LocationSource::Gnss),
            unavailable(LocationSource::Uwb),
            candidate(
                LocationSource::Ble,
                ProviderEvidence::Ble {
                    geometry_qualified: true,
                    valid_beacons: 2,
                    rms_residual_m: Some(0.2),
                },
            ),
            candidate(
                LocationSource::Wifi,
                ProviderEvidence::Wifi {
                    geometry_qualified: true,
                    valid_access_points: 2,
                },
            ),
        ];
        let result = select_location(SiteType::Indoor, &candidates, NOW, policy()).unwrap();
        assert_eq!(
            rejection(&result, LocationSource::Ble),
            Some(SourceRejectionReason::BleBeaconsInsufficient),
        );
        assert_eq!(
            rejection(&result, LocationSource::Wifi),
            Some(SourceRejectionReason::WifiAccessPointsInsufficient),
        );
        assert_eq!(result.estimate.source, LocationSource::Unknown);
        assert!(matches!(
            result.estimate.position,
            LocationPosition::Unknown(_)
        ));

        candidates[2] = candidate(
            LocationSource::Ble,
            ProviderEvidence::Ble {
                geometry_qualified: true,
                valid_beacons: 3,
                rms_residual_m: Some(0.2),
            },
        );
        candidates[3] = candidate(
            LocationSource::Wifi,
            ProviderEvidence::Wifi {
                geometry_qualified: true,
                valid_access_points: 3,
            },
        );
        let result = select_location(SiteType::Indoor, &candidates, NOW, policy()).unwrap();
        assert_eq!(result.selected_source, LocationSource::Ble);
        assert_eq!(
            rejection(&result, LocationSource::Wifi),
            Some(SourceRejectionReason::LowerPriority),
        );

        candidates[2] = unavailable(LocationSource::Ble);
        let result = select_location(SiteType::Indoor, &candidates, NOW, policy()).unwrap();
        assert_eq!(result.selected_source, LocationSource::Wifi);
    }

    #[test]
    fn test_no_qualified_provider_returns_unknown_not_last_live_position() {
        let mut stale = candidate(
            LocationSource::Gnss,
            ProviderEvidence::Gnss {
                fix_valid: true,
                satellites_used: Some(9),
                hdop: Some(0.8),
            },
        );
        stale.estimate = estimate(
            LocationSource::Gnss,
            EvidenceClass::Physical,
            UtcTimestampMicros(1),
            LocationFreshness::Stale,
        );
        let candidates = [
            stale,
            unavailable(LocationSource::Uwb),
            unavailable(LocationSource::Ble),
            unavailable(LocationSource::Wifi),
        ];
        let result = select_location(SiteType::Outdoor, &candidates, NOW, policy()).unwrap();
        assert_eq!(result.selected_source, LocationSource::Unknown);
        assert_eq!(result.reason, SelectionReason::NoQualifiedProvider);
        assert_eq!(
            rejection(&result, LocationSource::Gnss),
            Some(SourceRejectionReason::StaleObservation),
        );
        assert!(matches!(
            result.estimate.position,
            LocationPosition::Unknown(_)
        ));
        assert_eq!(result.estimate.freshness, LocationFreshness::Fresh);
        assert_eq!(result.estimate.timestamp_utc, Some(NOW));
        assert_eq!(result.estimate.source, LocationSource::Unknown);
    }

    #[test]
    fn test_selection_reason_is_deterministic_and_auditable() {
        let gnss = candidate(
            LocationSource::Gnss,
            ProviderEvidence::Gnss {
                fix_valid: false,
                satellites_used: Some(8),
                hdop: Some(1.0),
            },
        );
        let uwb = candidate(
            LocationSource::Uwb,
            ProviderEvidence::Uwb {
                geometry_qualified: true,
                valid_los_ranges: 4,
                rms_residual_m: Some(0.2),
            },
        );
        let ble = unavailable(LocationSource::Ble);
        let wifi = candidate(
            LocationSource::Wifi,
            ProviderEvidence::Wifi {
                geometry_qualified: true,
                valid_access_points: 2,
            },
        );
        let first = [gnss, uwb, ble, wifi];
        let second = [wifi, ble, uwb, gnss];
        let left = select_location(SiteType::Outdoor, &first, NOW, policy()).unwrap();
        let right = select_location(SiteType::Outdoor, &second, NOW, policy()).unwrap();
        assert_eq!(left, right);
        assert_eq!(left.selected_source, LocationSource::Uwb);
        assert_eq!(
            rejection(&left, LocationSource::Gnss),
            Some(SourceRejectionReason::GnssFixInvalid),
        );
        assert_eq!(
            rejection(&left, LocationSource::Ble),
            Some(SourceRejectionReason::ProviderUnavailable),
        );
        assert_eq!(
            rejection(&left, LocationSource::Wifi),
            Some(SourceRejectionReason::WifiAccessPointsInsufficient),
        );
        assert_eq!(left.rejection_count, 3);
    }

    #[test]
    fn test_unknown_site_type_and_disallowed_simulated_evidence_fail_closed() {
        let candidates = [candidate(
            LocationSource::Gnss,
            ProviderEvidence::Gnss {
                fix_valid: true,
                satellites_used: Some(8),
                hdop: Some(1.0),
            },
        )];
        let unknown = select_location(SiteType::Unknown, &candidates, NOW, policy()).unwrap();
        assert_eq!(unknown.reason, SelectionReason::UnknownSiteType);
        assert!(matches!(
            unknown.estimate.position,
            LocationPosition::Unknown(_)
        ));

        let mut simulated_policy = policy();
        simulated_policy.allow_simulated = false;
        simulated_policy.unknown_evidence_class = EvidenceClass::Unknown;
        let mut simulated = candidates[0];
        simulated.estimate.evidence_class = EvidenceClass::Simulated;
        let rejected =
            select_location(SiteType::Outdoor, &[simulated], NOW, simulated_policy).unwrap();
        assert_eq!(
            rejection(&rejected, LocationSource::Gnss),
            Some(SourceRejectionReason::EvidenceClassDisallowed),
        );
        assert_eq!(rejected.selected_source, LocationSource::Unknown);
    }

    #[test]
    fn test_unknown_result_provenance_must_be_allowed_by_policy() {
        let mut invalid_policy = policy();
        invalid_policy.allow_physical = false;
        invalid_policy.unknown_evidence_class = EvidenceClass::Physical;
        let empty: [ProviderCandidate; 0] = [];
        assert_eq!(
            select_location(SiteType::Indoor, &empty, NOW, invalid_policy),
            Err(SelectionError::InvalidPolicy(
                PolicyValidationError::UnknownEvidenceClassDisallowed,
            )),
        );
    }

    #[test]
    fn test_invalid_policy_and_duplicate_sources_fail_closed() {
        let mut invalid_policy = policy();
        invalid_policy.version = 0;
        let empty: [ProviderCandidate; 0] = [];
        assert_eq!(
            select_location(SiteType::Outdoor, &empty, NOW, invalid_policy),
            Err(SelectionError::InvalidPolicy(
                PolicyValidationError::UnsupportedVersion
            )),
        );

        let duplicate = [
            unavailable(LocationSource::Gnss),
            unavailable(LocationSource::Gnss),
        ];
        assert_eq!(
            select_location(SiteType::Outdoor, &duplicate, NOW, policy()),
            Err(SelectionError::DuplicateProvider),
        );
    }
}
