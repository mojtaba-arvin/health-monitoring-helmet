#![forbid(unsafe_code)]

//! Hardware-neutral transport-provider contracts and deterministic simulators.
//!
//! The BLE, Wi-Fi, LTE, and LoRa/LoRaWAN variants in this crate are software
//! scenario labels. Their quality, range, loss, latency, bandwidth, and payload
//! limits are configured fixture values, not measured radio characteristics.
//! No physical radio, production network, or emergency-dispatch behavior is
//! implemented here.

pub mod failover;
pub mod selector;

use core::fmt;

/// The transport family represented by a provider.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum TransportKind {
    /// Bluetooth Low Energy scenario.
    Ble,
    /// Wi-Fi scenario.
    Wifi,
    /// Cellular/LTE scenario.
    Lte,
    /// LoRa/LoRaWAN scenario.
    Lora,
}

impl TransportKind {
    /// Every transport kind supported by the software simulator.
    pub const ALL: [Self; 4] = [Self::Ble, Self::Wifi, Self::Lte, Self::Lora];

    /// Stable lowercase identifier used in deterministic reports.
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Ble => "ble",
            Self::Wifi => "wifi",
            Self::Lte => "lte",
            Self::Lora => "lora",
        }
    }
}

/// Software availability classification for a provider.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Availability {
    /// The configured fixture is connected and within its scenario range.
    Available,
    /// The fixture is connected, but configured quality or loss is degraded.
    Degraded,
    /// The fixture is disconnected or outside its configured scenario range.
    Unavailable,
}

impl Availability {
    /// Stable lowercase identifier used in deterministic reports.
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Available => "available",
            Self::Degraded => "degraded",
            Self::Unavailable => "unavailable",
        }
    }
}

/// Evidence boundary attached to every simulated status and receipt.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EvidenceScope {
    /// Deterministic software-simulation evidence only.
    SoftwareSimulationOnly,
}

impl EvidenceScope {
    /// Stable identifier for reports and downstream evidence checks.
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::SoftwareSimulationOnly => "SOFTWARE_SIMULATION_ONLY",
        }
    }
}

/// Synthetic signal-quality estimate supplied by a scenario.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SignalQualityEstimate {
    /// Configured quality score in the inclusive range 0–100.
    pub quality_percent: u8,
    /// Configured confidence score in the inclusive range 0–100.
    pub confidence_percent: u8,
}

/// Synthetic link-performance estimate supplied by a scenario.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct LinkPerformanceEstimate {
    /// Configured baseline latency estimate in milliseconds.
    pub latency_ms: u32,
    /// Configured bandwidth estimate in kilobits per second.
    pub bandwidth_kbps: u32,
}

/// Capabilities explicitly declared by a simulated provider configuration.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TransportCapabilities {
    /// Maximum payload accepted by this software fixture.
    pub max_payload_bytes: usize,
    /// Whether this scenario declares acknowledgement support.
    pub acknowledgements: bool,
    /// Whether this scenario declares payload-fragmentation support.
    pub fragmentation: bool,
    /// Whether this scenario declares broadcast support.
    pub broadcast: bool,
    /// Whether this scenario declares store-and-forward support.
    pub store_and_forward: bool,
}

/// Complete, immutable view of a provider's current scenario state.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TransportStatus {
    /// Transport family represented by the provider.
    pub kind: TransportKind,
    /// Current software availability classification.
    pub availability: Availability,
    /// Configured synthetic signal-quality estimate.
    pub signal_quality: SignalQualityEstimate,
    /// Configured synthetic latency and bandwidth estimates.
    pub performance: LinkPerformanceEstimate,
    /// Capabilities declared by the scenario.
    pub capabilities: TransportCapabilities,
    /// Evidence boundary for every field in this status.
    pub evidence_scope: EvidenceScope,
    /// Stable scenario identifier supplied by the caller.
    pub scenario_id: u32,
    /// Fixed seed used by the deterministic simulator.
    pub seed: u64,
}

/// Configurable deterministic scenario inputs for a simulated transport.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SimulatedTransportConfig {
    /// Fixed seed for deterministic packet-loss, jitter, and reconnect choices.
    pub seed: u64,
    /// Non-zero identifier for the scenario represented in receipts.
    pub scenario_id: u32,
    /// Initial connection state.
    pub initially_connected: bool,
    /// Synthetic distance from the scenario endpoint, in metres.
    pub distance_m: u32,
    /// Synthetic range boundary, in metres.
    pub range_limit_m: u32,
    /// Synthetic signal-quality score, 0–100.
    pub signal_quality_percent: u8,
    /// Synthetic confidence score, 0–100.
    pub quality_confidence_percent: u8,
    /// Configured packet-loss probability in permille, 0–1000.
    pub packet_loss_permille: u16,
    /// Configured baseline latency estimate in milliseconds.
    pub base_latency_ms: u32,
    /// Maximum deterministic latency jitter in milliseconds.
    pub latency_jitter_ms: u32,
    /// Configured bandwidth estimate in kilobits per second.
    pub bandwidth_kbps: u32,
    /// Configured transport capabilities.
    pub capabilities: TransportCapabilities,
    /// Probability of a successful reconnect attempt, in permille.
    pub reconnect_success_permille: u16,
    /// Maximum number of deterministic reconnect attempts.
    pub max_reconnect_attempts: u8,
}

impl SimulatedTransportConfig {
    /// Construct a bounded generic fixture profile.
    ///
    /// The values are intentionally arbitrary software-test inputs. Callers
    /// should supply their own values for each scenario; these defaults must
    /// never be interpreted as BLE, Wi-Fi, LTE, or LoRa radio specifications.
    pub const fn fixture(seed: u64, scenario_id: u32) -> Self {
        Self {
            seed,
            scenario_id,
            initially_connected: true,
            distance_m: 8,
            range_limit_m: 40,
            signal_quality_percent: 87,
            quality_confidence_percent: 65,
            packet_loss_permille: 250,
            base_latency_ms: 12,
            latency_jitter_ms: 4,
            bandwidth_kbps: 256,
            capabilities: TransportCapabilities {
                max_payload_bytes: 256,
                acknowledgements: true,
                fragmentation: true,
                broadcast: false,
                store_and_forward: false,
            },
            reconnect_success_permille: 750,
            max_reconnect_attempts: 3,
        }
    }

    fn validate(self) -> Result<Self, TransportError> {
        if self.scenario_id == 0
            || self.range_limit_m == 0
            || self.bandwidth_kbps == 0
            || self.capabilities.max_payload_bytes == 0
            || self.signal_quality_percent > 100
            || self.quality_confidence_percent > 100
            || self.packet_loss_permille > 1000
            || self.reconnect_success_permille > 1000
            || self.max_reconnect_attempts == 0
        {
            return Err(TransportError::InvalidConfiguration);
        }
        Ok(self)
    }
}

/// Typed failures returned by a provider.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum TransportError {
    /// One or more scenario parameters are outside their supported bounds.
    InvalidConfiguration,
    /// The provider is not connected.
    NotConnected,
    /// The configured scenario distance exceeds its configured range boundary.
    OutOfRange {
        /// Scenario distance in metres.
        distance_m: u32,
        /// Configured scenario range in metres.
        range_limit_m: u32,
    },
    /// The caller supplied an empty payload.
    EmptyPayload,
    /// The payload exceeds the configured scenario limit.
    PayloadTooLarge {
        /// Actual payload length.
        actual_bytes: usize,
        /// Configured maximum payload length.
        max_bytes: usize,
    },
    /// The deterministic scenario dropped this send attempt.
    PacketLost {
        /// Monotonic send sequence assigned to the dropped attempt.
        sequence: u64,
    },
    /// The bounded reconnect budget was exhausted.
    ReconnectExhausted {
        /// Number of attempts made.
        attempts: u8,
    },
    /// The monotonic send sequence cannot be incremented.
    SequenceExhausted,
}

impl fmt::Display for TransportError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidConfiguration => {
                formatter.write_str("invalid simulated transport configuration")
            }
            Self::NotConnected => formatter.write_str("simulated transport is not connected"),
            Self::OutOfRange {
                distance_m,
                range_limit_m,
            } => {
                write!(
                    formatter,
                    "scenario distance {distance_m}m exceeds configured range {range_limit_m}m"
                )
            }
            Self::EmptyPayload => formatter.write_str("payload must not be empty"),
            Self::PayloadTooLarge {
                actual_bytes,
                max_bytes,
            } => {
                write!(
                    formatter,
                    "payload length {actual_bytes} exceeds configured limit {max_bytes}"
                )
            }
            Self::PacketLost { sequence } => {
                write!(formatter, "simulated packet loss at sequence {sequence}")
            }
            Self::ReconnectExhausted { attempts } => {
                write!(
                    formatter,
                    "simulated reconnect exhausted after {attempts} attempts"
                )
            }
            Self::SequenceExhausted => formatter.write_str("simulated send sequence exhausted"),
        }
    }
}

impl std::error::Error for TransportError {}

/// Successful send receipt emitted by a provider.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SendReceipt {
    /// Transport family represented by the provider.
    pub kind: TransportKind,
    /// Monotonic sequence assigned to this send attempt.
    pub sequence: u64,
    /// Number of payload bytes accepted by the simulator.
    pub payload_bytes: usize,
    /// Number of attempts used by this send operation.
    pub attempts: u8,
    /// Configured baseline plus deterministic jitter, in milliseconds.
    pub estimated_latency_ms: u32,
    /// Scenario identifier supplied by the caller.
    pub scenario_id: u32,
    /// Fixed seed used by the deterministic simulator.
    pub seed: u64,
    /// Evidence boundary for this receipt.
    pub evidence_scope: EvidenceScope,
}

/// Successful bounded reconnect receipt.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ReconnectReceipt {
    /// Transport family represented by the provider.
    pub kind: TransportKind,
    /// Number of attempts used; zero when already connected.
    pub attempts: u8,
    /// Whether the simulated link is connected after the operation.
    pub connected: bool,
    /// Scenario identifier supplied by the caller.
    pub scenario_id: u32,
    /// Fixed seed used by the deterministic simulator.
    pub seed: u64,
    /// Evidence boundary for this receipt.
    pub evidence_scope: EvidenceScope,
}

/// Typed provider interface consumed by higher-level software.
pub trait TransportProvider {
    /// Return the provider's current typed status and declared capabilities.
    fn status(&self) -> TransportStatus;

    /// Attempt to send one payload using the configured scenario.
    fn send(&mut self, payload: &[u8]) -> Result<SendReceipt, TransportError>;

    /// Attempt to reconnect within the configured bounded retry budget.
    fn reconnect(&mut self) -> Result<ReconnectReceipt, TransportError>;
}

/// Deterministic software-only transport simulator for one transport kind.
#[derive(Clone, Debug)]
pub struct SimulatedTransport {
    kind: TransportKind,
    config: SimulatedTransportConfig,
    connected: bool,
    next_sequence: u64,
    random: DeterministicRandom,
}

impl SimulatedTransport {
    /// Create a simulator from a transport kind and validated scenario inputs.
    pub fn new(
        kind: TransportKind,
        config: SimulatedTransportConfig,
    ) -> Result<Self, TransportError> {
        let config = config.validate()?;
        Ok(Self {
            kind,
            connected: config.initially_connected,
            next_sequence: 0,
            random: DeterministicRandom::new(config.seed),
            config,
        })
    }

    /// Set the synthetic scenario distance without changing the fixed seed.
    pub fn set_distance_m(&mut self, distance_m: u32) {
        self.config.distance_m = distance_m;
    }

    /// Disconnect the simulated link.
    pub fn disconnect(&mut self) {
        self.connected = false;
    }

    /// Return whether the simulated link is connected.
    pub const fn is_connected(&self) -> bool {
        self.connected
    }

    fn in_range(&self) -> bool {
        self.config.distance_m <= self.config.range_limit_m
    }

    fn out_of_range_error(&self) -> TransportError {
        TransportError::OutOfRange {
            distance_m: self.config.distance_m,
            range_limit_m: self.config.range_limit_m,
        }
    }

    fn next_sequence(&mut self) -> Result<u64, TransportError> {
        self.next_sequence = self
            .next_sequence
            .checked_add(1)
            .ok_or(TransportError::SequenceExhausted)?;
        Ok(self.next_sequence)
    }
}

impl TransportProvider for SimulatedTransport {
    fn status(&self) -> TransportStatus {
        let availability = if !self.connected || !self.in_range() {
            Availability::Unavailable
        } else if self.config.signal_quality_percent < 50 || self.config.packet_loss_permille >= 250
        {
            Availability::Degraded
        } else {
            Availability::Available
        };

        TransportStatus {
            kind: self.kind,
            availability,
            signal_quality: SignalQualityEstimate {
                quality_percent: self.config.signal_quality_percent,
                confidence_percent: self.config.quality_confidence_percent,
            },
            performance: LinkPerformanceEstimate {
                latency_ms: self.config.base_latency_ms,
                bandwidth_kbps: self.config.bandwidth_kbps,
            },
            capabilities: self.config.capabilities,
            evidence_scope: EvidenceScope::SoftwareSimulationOnly,
            scenario_id: self.config.scenario_id,
            seed: self.config.seed,
        }
    }

    fn send(&mut self, payload: &[u8]) -> Result<SendReceipt, TransportError> {
        if payload.is_empty() {
            return Err(TransportError::EmptyPayload);
        }
        if !self.connected {
            return Err(TransportError::NotConnected);
        }
        if !self.in_range() {
            return Err(self.out_of_range_error());
        }
        if payload.len() > self.config.capabilities.max_payload_bytes {
            return Err(TransportError::PayloadTooLarge {
                actual_bytes: payload.len(),
                max_bytes: self.config.capabilities.max_payload_bytes,
            });
        }

        let sequence = self.next_sequence()?;
        if self.random.next_permille() < self.config.packet_loss_permille {
            return Err(TransportError::PacketLost { sequence });
        }

        let jitter = self.random.next_bounded(self.config.latency_jitter_ms);
        Ok(SendReceipt {
            kind: self.kind,
            sequence,
            payload_bytes: payload.len(),
            attempts: 1,
            estimated_latency_ms: self.config.base_latency_ms.saturating_add(jitter),
            scenario_id: self.config.scenario_id,
            seed: self.config.seed,
            evidence_scope: EvidenceScope::SoftwareSimulationOnly,
        })
    }

    fn reconnect(&mut self) -> Result<ReconnectReceipt, TransportError> {
        if self.connected {
            return Ok(ReconnectReceipt {
                kind: self.kind,
                attempts: 0,
                connected: true,
                scenario_id: self.config.scenario_id,
                seed: self.config.seed,
                evidence_scope: EvidenceScope::SoftwareSimulationOnly,
            });
        }
        if !self.in_range() {
            return Err(self.out_of_range_error());
        }

        for attempt in 1..=self.config.max_reconnect_attempts {
            if self.random.next_permille() < self.config.reconnect_success_permille {
                self.connected = true;
                return Ok(ReconnectReceipt {
                    kind: self.kind,
                    attempts: attempt,
                    connected: true,
                    scenario_id: self.config.scenario_id,
                    seed: self.config.seed,
                    evidence_scope: EvidenceScope::SoftwareSimulationOnly,
                });
            }
        }

        Err(TransportError::ReconnectExhausted {
            attempts: self.config.max_reconnect_attempts,
        })
    }
}

#[derive(Clone, Debug)]
struct DeterministicRandom {
    state: u64,
}

impl DeterministicRandom {
    fn new(seed: u64) -> Self {
        Self {
            state: if seed == 0 {
                0x9E37_79B9_7F4A_7C15
            } else {
                seed
            },
        }
    }

    fn next_u64(&mut self) -> u64 {
        let mut value = self.state;
        value ^= value >> 12;
        value ^= value << 25;
        value ^= value >> 27;
        self.state = value;
        value.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    fn next_permille(&mut self) -> u16 {
        (self.next_u64() % 1000) as u16
    }

    fn next_bounded(&mut self, maximum: u32) -> u32 {
        if maximum == 0 {
            0
        } else {
            (self.next_u64() % (u64::from(maximum) + 1)) as u32
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fixture(seed: u64) -> SimulatedTransportConfig {
        SimulatedTransportConfig::fixture(seed, 17)
    }

    #[test]
    fn provider_contract_exposes_status_quality_performance_and_capabilities() {
        for kind in TransportKind::ALL {
            let provider = SimulatedTransport::new(kind, fixture(7)).expect("valid fixture");
            let status = provider.status();

            assert_eq!(status.kind, kind);
            assert_eq!(status.availability, Availability::Degraded);
            assert_eq!(status.signal_quality.quality_percent, 87);
            assert_eq!(status.signal_quality.confidence_percent, 65);
            assert_eq!(status.performance.latency_ms, 12);
            assert_eq!(status.performance.bandwidth_kbps, 256);
            assert_eq!(status.capabilities.max_payload_bytes, 256);
            assert!(status.capabilities.acknowledgements);
            assert!(status.capabilities.fragmentation);
            assert_eq!(status.evidence_scope, EvidenceScope::SoftwareSimulationOnly);
        }
    }

    #[test]
    fn ble_wifi_lte_and_lora_replay_for_a_fixed_seed() {
        for kind in TransportKind::ALL {
            let mut first =
                SimulatedTransport::new(kind, fixture(20261222)).expect("valid fixture");
            let mut second =
                SimulatedTransport::new(kind, fixture(20261222)).expect("valid fixture");

            let first_results: Vec<_> = (0..8).map(|_| first.send(b"synthetic-frame")).collect();
            let second_results: Vec<_> = (0..8).map(|_| second.send(b"synthetic-frame")).collect();

            assert_eq!(first_results, second_results);
        }
    }

    #[test]
    fn packet_loss_range_and_payload_limit_are_typed_and_bounded() {
        let mut loss_config = fixture(1);
        loss_config.packet_loss_permille = 1000;
        let mut lossy =
            SimulatedTransport::new(TransportKind::Ble, loss_config).expect("valid fixture");
        assert!(matches!(
            lossy.send(b"frame"),
            Err(TransportError::PacketLost { sequence: 1 })
        ));

        let mut range_config = fixture(2);
        range_config.distance_m = 101;
        range_config.range_limit_m = 100;
        let mut out_of_range =
            SimulatedTransport::new(TransportKind::Wifi, range_config).expect("valid fixture");
        assert_eq!(
            out_of_range.status().availability,
            Availability::Unavailable
        );
        assert!(matches!(
            out_of_range.send(b"frame"),
            Err(TransportError::OutOfRange {
                distance_m: 101,
                range_limit_m: 100
            })
        ));

        let mut payload_config = fixture(3);
        payload_config.capabilities.max_payload_bytes = 3;
        let mut limited =
            SimulatedTransport::new(TransportKind::Lte, payload_config).expect("valid fixture");
        assert!(matches!(
            limited.send(b"four"),
            Err(TransportError::PayloadTooLarge {
                actual_bytes: 4,
                max_bytes: 3
            })
        ));
    }

    #[test]
    fn reconnect_uses_a_bounded_deterministic_attempt_budget() {
        let mut success_config = fixture(4);
        success_config.initially_connected = false;
        success_config.reconnect_success_permille = 1000;
        success_config.max_reconnect_attempts = 3;
        let mut reconnecting =
            SimulatedTransport::new(TransportKind::Lora, success_config).expect("valid fixture");
        let receipt = reconnecting.reconnect().expect("first attempt succeeds");
        assert_eq!(receipt.attempts, 1);
        assert!(receipt.connected);
        assert!(reconnecting.is_connected());

        let mut failure_config = fixture(5);
        failure_config.initially_connected = false;
        failure_config.reconnect_success_permille = 0;
        failure_config.max_reconnect_attempts = 2;
        let mut failing =
            SimulatedTransport::new(TransportKind::Ble, failure_config).expect("valid fixture");
        assert_eq!(
            failing.reconnect(),
            Err(TransportError::ReconnectExhausted { attempts: 2 })
        );
    }

    #[test]
    fn reconnect_does_not_override_the_scenario_range_boundary() {
        let mut config = fixture(6);
        config.initially_connected = false;
        config.distance_m = 51;
        config.range_limit_m = 50;
        let mut provider =
            SimulatedTransport::new(TransportKind::Wifi, config).expect("valid fixture");
        assert!(matches!(
            provider.reconnect(),
            Err(TransportError::OutOfRange {
                distance_m: 51,
                range_limit_m: 50
            })
        ));
    }

    #[test]
    fn all_receipts_are_explicitly_software_simulation_evidence() {
        let mut provider =
            SimulatedTransport::new(TransportKind::Lora, fixture(7)).expect("valid fixture");
        let status = provider.status();
        let receipt = provider
            .send(b"synthetic-frame")
            .expect("fixture send succeeds");

        assert_eq!(status.evidence_scope.as_str(), "SOFTWARE_SIMULATION_ONLY");
        assert_eq!(
            receipt.evidence_scope,
            EvidenceScope::SoftwareSimulationOnly
        );
        assert_eq!(receipt.attempts, 1);
    }

    #[test]
    fn invalid_configuration_fails_closed() {
        let mut config = fixture(8);
        config.packet_loss_permille = 1001;
        assert_eq!(
            SimulatedTransport::new(TransportKind::Ble, config).err(),
            Some(TransportError::InvalidConfiguration)
        );
    }
}
