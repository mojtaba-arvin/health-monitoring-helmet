//! Deterministic, profile-aware transport selection policy.
//!
//! Selection consumes software-simulator status and explicit profile/policy
//! inputs. Scores and thresholds are configuration, never radio facts.

use crate::{Availability, TransportKind, TransportStatus};

/// The objective used to rank eligible providers.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SelectionPreference {
    /// Rank by the explicit, versioned provider order.
    ConfiguredOrder,
    /// Prefer the lowest configured relative cost score.
    LowestCost,
    /// Prefer the lowest configured relative power score.
    LowestPower,
    /// Prefer the lowest configured latency estimate.
    LowestLatency,
    /// Prefer the highest configured bandwidth estimate.
    HighestBandwidth,
    /// Prefer the highest configured signal-quality estimate.
    HighestQuality,
}

/// Versioned, caller-supplied policy and profile constraints.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SelectionPolicy {
    /// Non-zero policy revision for audit and deterministic replay.
    pub version: u32,
    /// Provider tie-break order; each transport kind must occur exactly once.
    pub priority: [TransportKind; 4],
    /// Primary ranking objective.
    pub preference: SelectionPreference,
    /// Profile compatibility for BLE, Wi-Fi, LTE, and LoRa respectively.
    pub profile_compatible: [bool; 4],
    /// Whether degraded-but-connected providers may be selected.
    pub allow_degraded: bool,
    /// Optional minimum synthetic quality score.
    pub minimum_quality_percent: Option<u8>,
    /// Optional minimum synthetic quality confidence.
    pub minimum_confidence_percent: Option<u8>,
    /// Optional minimum synthetic bandwidth estimate in kbps.
    pub minimum_bandwidth_kbps: Option<u32>,
    /// Optional maximum synthetic latency estimate in milliseconds.
    pub maximum_latency_ms: Option<u32>,
    /// Payload size that the selected provider must accept.
    pub required_payload_bytes: usize,
    /// Relative cost scores indexed by BLE, Wi-Fi, LTE, and LoRa.
    pub cost_scores: [u32; 4],
    /// Relative power scores indexed by BLE, Wi-Fi, LTE, and LoRa.
    pub power_scores: [u32; 4],
}

impl SelectionPolicy {
    /// Validate policy revision, thresholds, and a complete unique priority order.
    pub fn validate(self) -> Result<Self, PolicyError> {
        if self.version == 0
            || self
                .minimum_quality_percent
                .is_some_and(|value| value > 100)
            || self
                .minimum_confidence_percent
                .is_some_and(|value| value > 100)
            || self.required_payload_bytes == 0
        {
            return Err(PolicyError::InvalidPolicy);
        }
        for (index, kind) in self.priority.iter().enumerate() {
            if self.priority[..index].contains(kind) {
                return Err(PolicyError::DuplicatePriority);
            }
        }
        Ok(self)
    }
}

/// Invalid or ambiguous policy input.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PolicyError {
    /// Policy version, threshold, or payload requirement is invalid.
    InvalidPolicy,
    /// Priority order does not contain four unique transport kinds.
    DuplicatePriority,
}

/// Why a provider was excluded from selection.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RejectionReason {
    /// The active hardware profile does not support this transport.
    ProfileIncompatible,
    /// The provider is disconnected or outside its configured scenario range.
    Unavailable,
    /// Policy does not permit a degraded provider.
    DegradedNotAllowed,
    /// Quality estimate is below the caller-supplied minimum.
    QualityBelowMinimum,
    /// Quality confidence is below the caller-supplied minimum.
    ConfidenceBelowMinimum,
    /// Bandwidth estimate is below the caller-supplied minimum.
    BandwidthBelowMinimum,
    /// Latency estimate is above the caller-supplied maximum.
    LatencyAboveMaximum,
    /// Provider cannot accept the required payload size.
    PayloadUnsupported,
}

/// One rejected provider and its deterministic explanation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RejectedAlternative {
    /// Rejected transport kind.
    pub kind: TransportKind,
    /// First policy rule that rejected this provider.
    pub reason: RejectionReason,
}

/// Successful provider selection with policy provenance.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SelectedTransport {
    /// Selected provider kind.
    pub kind: TransportKind,
    /// Policy revision used for selection.
    pub policy_version: u32,
    /// Human-readable stable reason code.
    pub reason: &'static str,
    /// Rejected alternatives in policy priority order.
    pub rejected: [Option<RejectedAlternative>; 4],
}

/// Result when no provider satisfies the active profile and policy.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct StoreAndForward {
    /// Policy revision that produced the fallback.
    pub policy_version: u32,
    /// Stable explanation for the fallback.
    pub reason: &'static str,
    /// Rejected alternatives in policy priority order.
    pub rejected: [Option<RejectedAlternative>; 4],
}

/// Deterministic selection outcome.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SelectionOutcome {
    /// An eligible provider was selected.
    Selected(SelectedTransport),
    /// No eligible provider; caller must use its store-and-forward path.
    StoreAndForward(StoreAndForward),
}

/// Select a profile-compatible provider using only supplied statuses and policy.
pub fn select_transport(
    statuses: &[TransportStatus],
    policy: SelectionPolicy,
) -> Result<SelectionOutcome, PolicyError> {
    let policy = policy.validate()?;
    let mut rejected = [None; 4];
    let mut candidates: Vec<TransportStatus> = Vec::new();

    for kind in policy.priority {
        let Some(status) = statuses.iter().find(|status| status.kind == kind) else {
            rejected[index(kind)] = Some(RejectedAlternative {
                kind,
                reason: RejectionReason::Unavailable,
            });
            continue;
        };
        let reason = rejection(status, policy);
        if let Some(reason) = reason {
            rejected[index(kind)] = Some(RejectedAlternative { kind, reason });
        } else {
            candidates.push(*status);
        }
    }

    candidates.sort_by(|left, right| compare(left, right, policy));
    if let Some(selected) = candidates.first() {
        return Ok(SelectionOutcome::Selected(SelectedTransport {
            kind: selected.kind,
            policy_version: policy.version,
            reason: match policy.preference {
                SelectionPreference::ConfiguredOrder => "configured_priority",
                SelectionPreference::LowestCost => "lowest_configured_cost",
                SelectionPreference::LowestPower => "lowest_configured_power",
                SelectionPreference::LowestLatency => "lowest_configured_latency",
                SelectionPreference::HighestBandwidth => "highest_configured_bandwidth",
                SelectionPreference::HighestQuality => "highest_configured_quality",
            },
            rejected,
        }));
    }
    Ok(SelectionOutcome::StoreAndForward(StoreAndForward {
        policy_version: policy.version,
        reason: "no_profile_compatible_provider_satisfies_policy",
        rejected,
    }))
}

fn index(kind: TransportKind) -> usize {
    match kind {
        TransportKind::Ble => 0,
        TransportKind::Wifi => 1,
        TransportKind::Lte => 2,
        TransportKind::Lora => 3,
    }
}

fn rejection(status: &TransportStatus, policy: SelectionPolicy) -> Option<RejectionReason> {
    if !policy.profile_compatible[index(status.kind)] {
        return Some(RejectionReason::ProfileIncompatible);
    }
    match status.availability {
        Availability::Unavailable => return Some(RejectionReason::Unavailable),
        Availability::Degraded if !policy.allow_degraded => {
            return Some(RejectionReason::DegradedNotAllowed)
        }
        Availability::Available | Availability::Degraded => {}
    }
    if policy
        .minimum_quality_percent
        .is_some_and(|minimum| status.signal_quality.quality_percent < minimum)
    {
        return Some(RejectionReason::QualityBelowMinimum);
    }
    if policy
        .minimum_confidence_percent
        .is_some_and(|minimum| status.signal_quality.confidence_percent < minimum)
    {
        return Some(RejectionReason::ConfidenceBelowMinimum);
    }
    if policy
        .minimum_bandwidth_kbps
        .is_some_and(|minimum| status.performance.bandwidth_kbps < minimum)
    {
        return Some(RejectionReason::BandwidthBelowMinimum);
    }
    if policy
        .maximum_latency_ms
        .is_some_and(|maximum| status.performance.latency_ms > maximum)
    {
        return Some(RejectionReason::LatencyAboveMaximum);
    }
    if status.capabilities.max_payload_bytes < policy.required_payload_bytes {
        return Some(RejectionReason::PayloadUnsupported);
    }
    None
}

fn compare(
    left: &TransportStatus,
    right: &TransportStatus,
    policy: SelectionPolicy,
) -> core::cmp::Ordering {
    let primary = match policy.preference {
        SelectionPreference::ConfiguredOrder => core::cmp::Ordering::Equal,
        SelectionPreference::LowestCost => {
            policy.cost_scores[index(left.kind)].cmp(&policy.cost_scores[index(right.kind)])
        }
        SelectionPreference::LowestPower => {
            policy.power_scores[index(left.kind)].cmp(&policy.power_scores[index(right.kind)])
        }
        SelectionPreference::LowestLatency => left
            .performance
            .latency_ms
            .cmp(&right.performance.latency_ms),
        SelectionPreference::HighestBandwidth => right
            .performance
            .bandwidth_kbps
            .cmp(&left.performance.bandwidth_kbps),
        SelectionPreference::HighestQuality => right
            .signal_quality
            .quality_percent
            .cmp(&left.signal_quality.quality_percent),
    };
    primary.then_with(|| {
        let left_rank = policy
            .priority
            .iter()
            .position(|kind| *kind == left.kind)
            .unwrap_or(usize::MAX);
        let right_rank = policy
            .priority
            .iter()
            .position(|kind| *kind == right.kind)
            .unwrap_or(usize::MAX);
        left_rank.cmp(&right_rank)
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{SimulatedTransport, SimulatedTransportConfig, TransportProvider};

    fn status(kind: TransportKind, quality: u8, bandwidth: u32, latency: u32) -> TransportStatus {
        let mut config = SimulatedTransportConfig::fixture(42, 7);
        config.signal_quality_percent = quality;
        config.quality_confidence_percent = 90;
        config.packet_loss_permille = 0;
        config.bandwidth_kbps = bandwidth;
        config.base_latency_ms = latency;
        SimulatedTransport::new(kind, config)
            .expect("valid fixture")
            .status()
    }

    fn policy() -> SelectionPolicy {
        SelectionPolicy {
            version: 1,
            priority: [
                TransportKind::Ble,
                TransportKind::Wifi,
                TransportKind::Lte,
                TransportKind::Lora,
            ],
            preference: SelectionPreference::ConfiguredOrder,
            profile_compatible: [true; 4],
            allow_degraded: true,
            minimum_quality_percent: None,
            minimum_confidence_percent: None,
            minimum_bandwidth_kbps: None,
            maximum_latency_ms: None,
            required_payload_bytes: 32,
            cost_scores: [4, 3, 2, 1],
            power_scores: [1, 2, 3, 4],
        }
    }

    #[test]
    fn only_available_and_profile_compatible_provider_is_selected() {
        let mut config = SimulatedTransportConfig::fixture(1, 1);
        config.initially_connected = false;
        let unavailable = SimulatedTransport::new(TransportKind::Ble, config)
            .unwrap()
            .status();
        let wifi = status(TransportKind::Wifi, 80, 512, 20);
        let mut p = policy();
        p.profile_compatible[0] = false;
        let result = select_transport(&[unavailable, wifi], p).unwrap();
        assert!(matches!(
            result,
            SelectionOutcome::Selected(SelectedTransport {
                kind: TransportKind::Wifi,
                ..
            })
        ));
    }

    #[test]
    fn policy_priority_and_revision_are_configurable() {
        let statuses = [
            status(TransportKind::Ble, 80, 256, 20),
            status(TransportKind::Wifi, 80, 512, 10),
        ];
        let mut p = policy();
        p.preference = SelectionPreference::HighestBandwidth;
        p.version = 9;
        let result = select_transport(&statuses, p).unwrap();
        assert!(matches!(
            result,
            SelectionOutcome::Selected(SelectedTransport {
                kind: TransportKind::Wifi,
                policy_version: 9,
                reason: "highest_configured_bandwidth",
                ..
            })
        ));
    }

    #[test]
    fn result_exposes_reason_and_rejected_alternatives() {
        let mut p = policy();
        p.minimum_bandwidth_kbps = Some(300);
        let statuses = [
            status(TransportKind::Ble, 80, 256, 20),
            status(TransportKind::Wifi, 80, 512, 10),
        ];
        let result = select_transport(&statuses, p).unwrap();
        let SelectionOutcome::Selected(selected) = result else {
            panic!("expected selected provider")
        };
        assert_eq!(selected.kind, TransportKind::Wifi);
        assert_eq!(selected.reason, "configured_priority");
        assert_eq!(
            selected.rejected[index(TransportKind::Ble)].unwrap().reason,
            RejectionReason::BandwidthBelowMinimum
        );
    }

    #[test]
    fn no_qualifying_provider_returns_store_and_forward() {
        let mut p = policy();
        p.profile_compatible = [false; 4];
        let statuses = [
            status(TransportKind::Ble, 80, 256, 20),
            status(TransportKind::Wifi, 80, 512, 10),
        ];
        assert!(matches!(
            select_transport(&statuses, p).unwrap(),
            SelectionOutcome::StoreAndForward(StoreAndForward {
                reason: "no_profile_compatible_provider_satisfies_policy",
                ..
            })
        ));
    }

    #[test]
    fn radio_thresholds_are_optional_policy_inputs_not_hardware_facts() {
        let mut p = policy();
        p.minimum_quality_percent = Some(73);
        p.maximum_latency_ms = Some(44);
        let statuses = [
            status(TransportKind::Ble, 72, 256, 20),
            status(TransportKind::Wifi, 80, 512, 45),
        ];
        let result = select_transport(&statuses, p).unwrap();
        let SelectionOutcome::StoreAndForward(fallback) = result else {
            panic!("expected fallback")
        };
        assert_eq!(
            fallback.rejected[index(TransportKind::Ble)].unwrap().reason,
            RejectionReason::QualityBelowMinimum
        );
        assert_eq!(
            fallback.rejected[index(TransportKind::Wifi)]
                .unwrap()
                .reason,
            RejectionReason::LatencyAboveMaximum
        );
    }

    #[test]
    fn configured_cost_and_power_preferences_rank_only_eligible_providers() {
        let statuses = [
            status(TransportKind::Ble, 80, 256, 20),
            status(TransportKind::Wifi, 80, 512, 10),
        ];
        let mut p = policy();
        p.preference = SelectionPreference::LowestCost;
        assert!(matches!(
            select_transport(&statuses, p).unwrap(),
            SelectionOutcome::Selected(SelectedTransport {
                kind: TransportKind::Wifi,
                ..
            })
        ));
        p.preference = SelectionPreference::LowestPower;
        assert!(matches!(
            select_transport(&statuses, p).unwrap(),
            SelectionOutcome::Selected(SelectedTransport {
                kind: TransportKind::Ble,
                ..
            })
        ));
    }

    #[test]
    fn invalid_or_duplicate_policy_fails_closed() {
        let mut p = policy();
        p.priority[3] = TransportKind::Ble;
        assert_eq!(
            select_transport(&[], p),
            Err(PolicyError::DuplicatePriority)
        );
        p = policy();
        p.version = 0;
        assert_eq!(select_transport(&[], p), Err(PolicyError::InvalidPolicy));
    }
}
