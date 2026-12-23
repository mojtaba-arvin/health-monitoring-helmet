//! Deterministic software-only transport failover and store-and-forward queue.
//!
//! The controller preserves application event identity, original sequence, and
//! provenance while selecting only providers allowed by the caller's policy.
//! All outcomes remain software-simulation evidence; no radio or production
//! network performance is inferred.

use crate::selector::{
    select_transport, PolicyError, RejectedAlternative, SelectionOutcome, SelectionPolicy,
};
use crate::{Availability, EvidenceScope, SendReceipt, TransportKind, TransportProvider};
use core::fmt;
use std::collections::HashSet;

/// Delivery class used to order locally queued messages.
///
/// Variant declaration order is the strict queue order: P0, indices, then
/// optional raw data. Original message sequence breaks ties within a class.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd)]
pub enum MessagePriority {
    /// Critical control or alert event.
    P0,
    /// Derived index or summary event.
    Indices,
    /// Optional raw sensor payload.
    RawData,
}

/// Source and deterministic-simulation provenance attached to an event.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DeliveryProvenance {
    /// Stable source identifier that created the event.
    pub source_id: String,
    /// Non-zero scenario identifier associated with the event.
    pub scenario_id: u32,
    /// Fixed seed associated with the source scenario.
    pub seed: u64,
    /// Evidence boundary for the event.
    pub evidence_scope: EvidenceScope,
}

/// Application event retained by the local store-and-forward queue.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct OutboundMessage {
    /// Stable event identity used for deduplication.
    pub event_id: String,
    /// Original application sequence; never replaced by a transport sequence.
    pub sequence: u64,
    /// Queue class; lower enum order is delivered first.
    pub priority: MessagePriority,
    /// Opaque event payload.
    pub payload: Vec<u8>,
    /// Original event provenance, preserved through failover and reconnect.
    pub provenance: DeliveryProvenance,
}

/// Successful delivery with both application and transport identities.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DeliveryReceipt {
    /// Stable application event identity.
    pub event_id: String,
    /// Original application sequence supplied by the producer.
    pub original_sequence: u64,
    /// Priority class used by the local queue.
    pub priority: MessagePriority,
    /// Original provenance supplied by the producer.
    pub provenance: DeliveryProvenance,
    /// Receipt returned by the selected transport provider.
    pub transport_receipt: SendReceipt,
}

/// Explicit outage state when no remaining provider satisfies policy.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct OutageState {
    /// Stable reason code returned by transport selection.
    pub reason: &'static str,
    /// Number of messages retained locally.
    pub pending_count: usize,
    /// Providers whose send operation failed during this flush attempt.
    pub failed_transports: Vec<TransportKind>,
    /// Policy rejection details in configured provider order.
    pub rejected: [Option<RejectedAlternative>; 4],
    /// Evidence boundary for this outage record.
    pub evidence_scope: EvidenceScope,
}

/// Result of one queue flush or reconnect-and-flush attempt.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct FlushReport {
    /// Events successfully delivered during this operation, in queue order.
    pub delivered: Vec<DeliveryReceipt>,
    /// Providers that were connected after bounded reconnect attempts.
    pub reconnected: Vec<TransportKind>,
    /// Number of events still retained locally.
    pub pending_count: usize,
    /// Most recently selected provider, if one remains active.
    pub current_transport: Option<TransportKind>,
    /// Explicit outage state when queued work could not be delivered.
    pub outage: Option<OutageState>,
}

/// Invalid event input or provider configuration for the failover controller.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum FailoverError {
    /// The supplied selection policy is invalid.
    InvalidPolicy(PolicyError),
    /// More than one provider represents the same transport kind.
    DuplicateProvider(TransportKind),
    /// Event identity is empty or whitespace-only.
    EmptyEventId,
    /// Event payload is empty.
    EmptyPayload,
    /// Provenance source or scenario identifier is invalid.
    InvalidProvenance,
    /// Application sequence zero is reserved and cannot be queued.
    ZeroSequence,
    /// The event identity has already been queued or delivered.
    DuplicateEventId(String),
    /// The application sequence has already been used.
    DuplicateSequence(u64),
}

impl fmt::Display for FailoverError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidPolicy(_) => formatter.write_str("invalid transport selection policy"),
            Self::DuplicateProvider(kind) => {
                write!(formatter, "duplicate provider for transport {}", kind.as_str())
            }
            Self::EmptyEventId => formatter.write_str("event identity must not be empty"),
            Self::EmptyPayload => formatter.write_str("event payload must not be empty"),
            Self::InvalidProvenance => {
                formatter.write_str("event provenance requires a source and non-zero scenario")
            }
            Self::ZeroSequence => formatter.write_str("application sequence zero is reserved"),
            Self::DuplicateEventId(event_id) => {
                write!(formatter, "duplicate application event identity {event_id}")
            }
            Self::DuplicateSequence(sequence) => {
                write!(formatter, "duplicate application sequence {sequence}")
            }
        }
    }
}

impl std::error::Error for FailoverError {}

/// Provider-independent deterministic failover controller.
///
/// Providers must have unique transport kinds. An empty provider list is
/// permitted so callers can retain messages and expose an explicit outage.
pub struct FailoverController<P: TransportProvider> {
    providers: Vec<P>,
    policy: SelectionPolicy,
    pending: Vec<OutboundMessage>,
    seen_event_ids: HashSet<String>,
    seen_sequences: HashSet<u64>,
    current_transport: Option<TransportKind>,
    outage: Option<OutageState>,
}

impl<P: TransportProvider> FailoverController<P> {
    /// Create a controller after validating policy and provider uniqueness.
    pub fn new(
        providers: Vec<P>,
        policy: SelectionPolicy,
    ) -> Result<Self, FailoverError> {
        let policy = policy.validate().map_err(FailoverError::InvalidPolicy)?;
        let mut seen = [false; 4];
        for provider in &providers {
            let kind = provider.status().kind;
            let index = kind_index(kind);
            if seen[index] {
                return Err(FailoverError::DuplicateProvider(kind));
            }
            seen[index] = true;
        }

        Ok(Self {
            providers,
            policy,
            pending: Vec::new(),
            seen_event_ids: HashSet::new(),
            seen_sequences: HashSet::new(),
            current_transport: None,
            outage: None,
        })
    }

    /// Queue an event without changing its identity, sequence, or provenance.
    ///
    /// Duplicate event identities and application sequences are rejected so a
    /// reconnect cannot silently enqueue the same event twice.
    pub fn enqueue(&mut self, message: OutboundMessage) -> Result<(), FailoverError> {
        if message.event_id.trim().is_empty() {
            return Err(FailoverError::EmptyEventId);
        }
        if message.sequence == 0 {
            return Err(FailoverError::ZeroSequence);
        }
        if message.payload.is_empty() {
            return Err(FailoverError::EmptyPayload);
        }
        if message.provenance.source_id.trim().is_empty()
            || message.provenance.scenario_id == 0
        {
            return Err(FailoverError::InvalidProvenance);
        }
        if self.seen_event_ids.contains(&message.event_id)
            || self
                .pending
                .iter()
                .any(|pending| pending.event_id == message.event_id)
        {
            return Err(FailoverError::DuplicateEventId(message.event_id));
        }
        if self.seen_sequences.contains(&message.sequence)
            || self
                .pending
                .iter()
                .any(|pending| pending.sequence == message.sequence)
        {
            return Err(FailoverError::DuplicateSequence(message.sequence));
        }

        self.seen_sequences.insert(message.sequence);
        self.pending.push(message);
        Ok(())
    }

    /// Deliver queued events in priority and original-sequence order.
    ///
    /// A provider that fails a send is excluded for the remainder of this
    /// flush attempt. If no eligible provider remains, pending events are kept
    /// and an explicit store-and-forward outage is returned.
    pub fn flush(&mut self) -> FlushReport {
        self.pending
            .sort_by_key(|message| (message.priority, message.sequence));
        let mut delivered = Vec::new();
        let mut failed = [false; 4];

        while !self.pending.is_empty() {
            let statuses = self
                .providers
                .iter()
                .map(|provider| {
                    let mut status = provider.status();
                    if failed[kind_index(status.kind)] {
                        status.availability = Availability::Unavailable;
                    }
                    status
                })
                .collect::<Vec<_>>();

            let selected = match select_transport(&statuses, self.policy) {
                Ok(SelectionOutcome::Selected(selected)) => selected,
                Ok(SelectionOutcome::StoreAndForward(fallback)) => {
                    self.current_transport = None;
                    self.outage = Some(OutageState {
                        reason: fallback.reason,
                        pending_count: self.pending.len(),
                        failed_transports: failed_transports(&failed, self.policy),
                        rejected: fallback.rejected,
                        evidence_scope: EvidenceScope::SoftwareSimulationOnly,
                    });
                    break;
                }
                Err(_) => {
                    self.current_transport = None;
                    self.outage = Some(OutageState {
                        reason: "invalid_selection_policy",
                        pending_count: self.pending.len(),
                        failed_transports: failed_transports(&failed, self.policy),
                        rejected: [None; 4],
                        evidence_scope: EvidenceScope::SoftwareSimulationOnly,
                    });
                    break;
                }
            };

            let Some(provider_index) = self
                .providers
                .iter()
                .position(|provider| provider.status().kind == selected.kind)
            else {
                failed[kind_index(selected.kind)] = true;
                continue;
            };

            let message = self.pending[0].clone();
            match self.providers[provider_index].send(&message.payload) {
                Ok(transport_receipt) => {
                    self.pending.remove(0);
                    self.seen_event_ids.insert(message.event_id.clone());
                    self.current_transport = Some(selected.kind);
                    delivered.push(DeliveryReceipt {
                        event_id: message.event_id,
                        original_sequence: message.sequence,
                        priority: message.priority,
                        provenance: message.provenance,
                        transport_receipt,
                    });
                }
                Err(_) => {
                    failed[kind_index(selected.kind)] = true;
                    self.current_transport = None;
                }
            }
        }

        if self.pending.is_empty() {
            self.outage = None;
        }

        FlushReport {
            delivered,
            reconnected: Vec::new(),
            pending_count: self.pending.len(),
            current_transport: self.current_transport,
            outage: self.outage.clone(),
        }
    }

    /// Attempt bounded reconnects in policy order, then flush retained events.
    pub fn reconnect(&mut self) -> FlushReport {
        let mut reconnected = Vec::new();
        for kind in self.policy.priority {
            if let Some(provider) = self
                .providers
                .iter_mut()
                .find(|provider| provider.status().kind == kind)
            {
                if provider.reconnect().is_ok()
                    && provider.status().availability != Availability::Unavailable
                {
                    reconnected.push(kind);
                }
            }
        }

        let mut report = self.flush();
        report.reconnected = reconnected;
        report
    }

    /// Return the queued messages in their current storage order.
    pub fn pending_messages(&self) -> &[OutboundMessage] {
        &self.pending
    }

    /// Return the currently selected provider, if a send has succeeded.
    pub const fn current_transport(&self) -> Option<TransportKind> {
        self.current_transport
    }

    /// Return the current explicit outage state, if delivery is blocked.
    pub fn outage(&self) -> Option<&OutageState> {
        self.outage.as_ref()
    }

    /// Return a mutable provider by kind for adapter state updates.
    pub fn provider_mut(&mut self, kind: TransportKind) -> Option<&mut P> {
        self.providers
            .iter_mut()
            .find(|provider| provider.status().kind == kind)
    }
}

fn kind_index(kind: TransportKind) -> usize {
    match kind {
        TransportKind::Ble => 0,
        TransportKind::Wifi => 1,
        TransportKind::Lte => 2,
        TransportKind::Lora => 3,
    }
}

fn failed_transports(
    failed: &[bool; 4],
    policy: SelectionPolicy,
) -> Vec<TransportKind> {
    policy
        .priority
        .iter()
        .copied()
        .filter(|kind| failed[kind_index(*kind)])
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{SimulatedTransport, SimulatedTransportConfig};

    fn policy() -> SelectionPolicy {
        SelectionPolicy {
            version: 1,
            priority: [
                TransportKind::Ble,
                TransportKind::Wifi,
                TransportKind::Lte,
                TransportKind::Lora,
            ],
            preference: crate::selector::SelectionPreference::ConfiguredOrder,
            profile_compatible: [true; 4],
            allow_degraded: true,
            minimum_quality_percent: None,
            minimum_confidence_percent: None,
            minimum_bandwidth_kbps: None,
            maximum_latency_ms: None,
            required_payload_bytes: 16,
            cost_scores: [1, 2, 3, 4],
            power_scores: [1, 2, 3, 4],
        }
    }

    fn config(seed: u64, scenario_id: u32, connected: bool) -> SimulatedTransportConfig {
        let mut config = SimulatedTransportConfig::fixture(seed, scenario_id);
        config.initially_connected = connected;
        config.packet_loss_permille = 0;
        config.reconnect_success_permille = 1000;
        config.max_reconnect_attempts = 3;
        config
    }

    fn provider(
        kind: TransportKind,
        seed: u64,
        scenario_id: u32,
        connected: bool,
    ) -> SimulatedTransport {
        SimulatedTransport::new(kind, config(seed, scenario_id, connected))
            .expect("valid deterministic provider fixture")
    }

    fn message(
        event_id: &str,
        sequence: u64,
        priority: MessagePriority,
    ) -> OutboundMessage {
        OutboundMessage {
            event_id: event_id.to_owned(),
            sequence,
            priority,
            payload: format!("synthetic-payload-{event_id}").into_bytes(),
            provenance: DeliveryProvenance {
                source_id: "synthetic-ppg-source".to_owned(),
                scenario_id: 17,
                seed: 42,
                evidence_scope: EvidenceScope::SoftwareSimulationOnly,
            },
        }
    }

    #[test]
    fn test_current_transport_loss_selects_next_eligible_provider() {
        let ble = provider(TransportKind::Ble, 1, 11, true);
        let wifi = provider(TransportKind::Wifi, 2, 12, true);
        let mut controller =
            FailoverController::new(vec![ble, wifi], policy()).expect("valid controller");

        controller
            .enqueue(message("event-1", 1, MessagePriority::Indices))
            .expect("first event queues");
        let first = controller.flush();
        assert_eq!(first.delivered.len(), 1);
        assert_eq!(
            first.delivered[0].transport_receipt.kind,
            TransportKind::Ble
        );
        assert_eq!(controller.current_transport(), Some(TransportKind::Ble));

        controller
            .provider_mut(TransportKind::Ble)
            .expect("BLE provider exists")
            .disconnect();
        controller
            .enqueue(message("event-2", 2, MessagePriority::Indices))
            .expect("second event queues");
        let second = controller.flush();

        assert_eq!(second.delivered.len(), 1);
        assert_eq!(
            second.delivered[0].transport_receipt.kind,
            TransportKind::Wifi
        );
        assert_eq!(controller.current_transport(), Some(TransportKind::Wifi));
    }

    #[test]
    fn test_store_and_forward_preserves_sequence_event_id_and_provenance() {
        let ble = provider(TransportKind::Ble, 3, 13, false);
        let mut controller =
            FailoverController::new(vec![ble], policy()).expect("valid controller");
        let original = message("event-preserved", 77, MessagePriority::P0);
        controller
            .enqueue(original.clone())
            .expect("event queues");

        let blocked = controller.flush();
        assert!(blocked.delivered.is_empty());
        assert_eq!(blocked.pending_count, 1);
        assert!(blocked.outage.is_some());
        assert_eq!(controller.pending_messages(), &[original.clone()]);

        let recovered = controller.reconnect();
        assert_eq!(recovered.reconnected, vec![TransportKind::Ble]);
        assert_eq!(recovered.delivered.len(), 1);
        let delivered = &recovered.delivered[0];
        assert_eq!(delivered.event_id, original.event_id);
        assert_eq!(delivered.original_sequence, original.sequence);
        assert_eq!(delivered.priority, original.priority);
        assert_eq!(delivered.provenance, original.provenance);
        assert_eq!(recovered.pending_count, 0);
        assert!(recovered.outage.is_none());
    }

    #[test]
    fn test_priority_order_is_p0_then_indices_then_raw_data() {
        let ble = provider(TransportKind::Ble, 4, 14, true);
        let mut controller =
            FailoverController::new(vec![ble], policy()).expect("valid controller");
        controller
            .enqueue(message("raw", 1, MessagePriority::RawData))
            .expect("raw event queues");
        controller
            .enqueue(message("indices", 2, MessagePriority::Indices))
            .expect("index event queues");
        controller
            .enqueue(message("p0-second", 4, MessagePriority::P0))
            .expect("second P0 event queues");
        controller
            .enqueue(message("p0-first", 3, MessagePriority::P0))
            .expect("first P0 event queues");

        let report = controller.flush();
        let ids = report
            .delivered
            .iter()
            .map(|receipt| receipt.event_id.as_str())
            .collect::<Vec<_>>();
        let sequences = report
            .delivered
            .iter()
            .map(|receipt| receipt.original_sequence)
            .collect::<Vec<_>>();

        assert_eq!(ids, vec!["p0-first", "p0-second", "indices", "raw"]);
        assert_eq!(sequences, vec![3, 4, 2, 1]);
    }

    #[test]
    fn test_reconnect_deduplicates_and_recovers_without_silent_loss() {
        let ble = provider(TransportKind::Ble, 5, 15, false);
        let mut controller =
            FailoverController::new(vec![ble], policy()).expect("valid controller");
        let original = message("event-reconnect", 101, MessagePriority::P0);
        controller
            .enqueue(original.clone())
            .expect("event queues");

        let blocked = controller.flush();
        assert_eq!(blocked.pending_count, 1);
        assert!(blocked.outage.is_some());

        let recovered = controller.reconnect();
        assert_eq!(recovered.reconnected, vec![TransportKind::Ble]);
        assert_eq!(recovered.delivered.len(), 1);
        assert_eq!(recovered.delivered[0].event_id, original.event_id);
        assert_eq!(recovered.pending_count, 0);
        assert!(recovered.outage.is_none());
        assert_eq!(
            controller.enqueue(original),
            Err(FailoverError::DuplicateEventId(
                "event-reconnect".to_owned()
            ))
        );
        assert!(controller.flush().delivered.is_empty());
        assert!(controller.pending_messages().is_empty());
    }

    #[test]
    fn test_no_provider_keeps_outage_explicit() {
        let mut controller =
            FailoverController::<SimulatedTransport>::new(Vec::new(), policy())
                .expect("empty provider set is a valid fail-closed state");
        controller
            .enqueue(message("event-no-provider", 202, MessagePriority::P0))
            .expect("event queues");

        let report = controller.flush();
        assert!(report.delivered.is_empty());
        assert_eq!(report.pending_count, 1);
        assert!(report.current_transport.is_none());
        let outage = report.outage.expect("outage remains explicit");
        assert_eq!(
            outage.reason,
            "no_profile_compatible_provider_satisfies_policy"
        );
        assert_eq!(outage.pending_count, 1);
        assert_eq!(
            outage.evidence_scope,
            EvidenceScope::SoftwareSimulationOnly
        );
        assert_eq!(controller.pending_messages().len(), 1);
    }
}
