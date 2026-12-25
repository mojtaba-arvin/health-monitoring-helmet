//! Deterministic host-only LoRa/SX1262 software example; no physical radio is initialized.
#![forbid(unsafe_code)]

use helmet_bsp_stm32wl55jc::{
    validate_compile_profile, LoRaConfig, RadioConfigurationError, RadioOperationError,
    SubGhzRadio, MAX_RADIO_FRAME_BYTES, PHYSICAL_STATUS, PROFILE_ID, RADIO_CAPABILITIES,
    SUPPORT_MATURITY,
};
use helmet_transport::{
    EvidenceScope, ReconnectReceipt, SendReceipt, SimulatedTransport,
    SimulatedTransportConfig, TransportError, TransportKind, TransportProvider,
};
use std::collections::VecDeque;
use std::error::Error;
use std::fmt;

const PING_FRAME: &[u8] = b"PING:demo-001";
const PONG_FRAME: &[u8] = b"PONG:demo-001";
const FIXTURE_AIRTIME_MS: u32 = 100;

#[derive(Clone, Debug, Eq, PartialEq)]
struct RegionPolicy {
    region_id: String,
    duty_cycle_permille: u16,
    duty_cycle_window_ms: u32,
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct LoraProfile {
    radio: LoRaConfig,
    region: RegionPolicy,
    max_payload_bytes: usize,
    max_airtime_ms: u32,
    rf_range_m: Option<u32>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum ProfileError {
    MissingRegion,
    InvalidDutyCycle,
    InvalidDutyCycleWindow,
    InvalidPayloadLimit,
    InvalidAirtimeLimit,
    EmptyPayload,
    PayloadTooLarge,
    AirtimeTooLong,
    DutyCycleExceeded,
    Radio(RadioConfigurationError),
}

impl LoraProfile {
    fn validate(&self) -> Result<(), ProfileError> {
        if self.region.region_id.trim().is_empty() {
            return Err(ProfileError::MissingRegion);
        }
        if self.region.duty_cycle_permille == 0 || self.region.duty_cycle_permille > 1000 {
            return Err(ProfileError::InvalidDutyCycle);
        }
        if self.region.duty_cycle_window_ms == 0 {
            return Err(ProfileError::InvalidDutyCycleWindow);
        }
        if self.max_payload_bytes == 0 || self.max_payload_bytes > MAX_RADIO_FRAME_BYTES {
            return Err(ProfileError::InvalidPayloadLimit);
        }
        if self.max_airtime_ms == 0 {
            return Err(ProfileError::InvalidAirtimeLimit);
        }
        self.radio.validate().map_err(ProfileError::Radio)
    }

    fn check_transmission(
        &self,
        payload_len: usize,
        airtime_ms: u32,
        used_airtime_ms: u32,
    ) -> Result<(), ProfileError> {
        self.validate()?;
        if payload_len == 0 {
            return Err(ProfileError::EmptyPayload);
        }
        if payload_len > self.max_payload_bytes {
            return Err(ProfileError::PayloadTooLarge);
        }
        if airtime_ms == 0 || airtime_ms > self.max_airtime_ms {
            return Err(ProfileError::AirtimeTooLong);
        }
        let budget_ms = (self.region.duty_cycle_window_ms as u64
            * self.region.duty_cycle_permille as u64)
            / 1000;
        if used_airtime_ms as u64 + airtime_ms as u64 > budget_ms {
            return Err(ProfileError::DutyCycleExceeded);
        }
        Ok(())
    }
}

fn example_profile() -> LoraProfile {
    LoraProfile {
        radio: LoRaConfig {
            frequency_hz: 915_000_000,
            bandwidth_hz: 125_000,
            spreading_factor: 9,
        },
        region: RegionPolicy {
            region_id: "LAB-TEST-REGION".to_owned(),
            duty_cycle_permille: 100,
            duty_cycle_window_ms: 60_000,
        },
        max_payload_bytes: 64,
        max_airtime_ms: 500,
        rf_range_m: None,
    }
}

#[derive(Default)]
struct VirtualSx1262 {
    configuration: Option<LoRaConfig>,
    receive_queue: VecDeque<Vec<u8>>,
    transmitted: Vec<Vec<u8>>,
}

impl VirtualSx1262 {
    fn queue_receive(&mut self, frame: &[u8]) -> Result<(), RadioOperationError> {
        if frame.len() > MAX_RADIO_FRAME_BYTES {
            return Err(RadioOperationError::FrameTooLarge);
        }
        self.receive_queue.push_back(frame.to_vec());
        Ok(())
    }

    fn transmitted(&self) -> &[Vec<u8>] {
        &self.transmitted
    }
}

impl SubGhzRadio for VirtualSx1262 {
    type Error = RadioOperationError;

    fn configure_lora(&mut self, config: LoRaConfig) -> Result<(), Self::Error> {
        config
            .validate()
            .map_err(RadioOperationError::InvalidConfiguration)?;
        self.configuration = Some(config);
        Ok(())
    }

    fn transmit(&mut self, frame: &[u8]) -> Result<(), Self::Error> {
        if self.configuration.is_none() {
            return Err(RadioOperationError::NotConfigured);
        }
        if frame.len() > MAX_RADIO_FRAME_BYTES {
            return Err(RadioOperationError::FrameTooLarge);
        }
        self.transmitted.push(frame.to_vec());
        Ok(())
    }

    fn receive(&mut self, buffer: &mut [u8]) -> Result<Option<usize>, Self::Error> {
        if self.configuration.is_none() {
            return Err(RadioOperationError::NotConfigured);
        }
        let Some(frame) = self.receive_queue.pop_front() else {
            return Ok(None);
        };
        if buffer.len() < frame.len() {
            self.receive_queue.push_front(frame);
            return Err(RadioOperationError::ReceiveBufferTooSmall);
        }
        buffer[..frame.len()].copy_from_slice(&frame);
        Ok(Some(frame.len()))
    }
}

fn transport_config(
    seed: u64,
    scenario_id: u32,
    initially_connected: bool,
    packet_loss_permille: u16,
    reconnect_success_permille: u16,
    max_reconnect_attempts: u8,
    base_latency_ms: u32,
) -> SimulatedTransportConfig {
    let mut config = SimulatedTransportConfig::fixture(seed, scenario_id);
    config.initially_connected = initially_connected;
    config.distance_m = 2;
    config.range_limit_m = 100;
    config.signal_quality_percent = 80;
    config.quality_confidence_percent = 90;
    config.packet_loss_permille = packet_loss_permille;
    config.base_latency_ms = base_latency_ms;
    config.latency_jitter_ms = 0;
    config.bandwidth_kbps = 256;
    config.capabilities.max_payload_bytes = MAX_RADIO_FRAME_BYTES;
    config.reconnect_success_permille = reconnect_success_permille;
    config.max_reconnect_attempts = max_reconnect_attempts;
    config
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct DemoReport {
    profile: LoraProfile,
    send_receipt: SendReceipt,
    loss_error: TransportError,
    reconnect_receipt: ReconnectReceipt,
    reconnect_send_receipt: SendReceipt,
    received_payload: Vec<u8>,
    transmitted_frame_count: usize,
    evidence_scope: EvidenceScope,
}

#[derive(Debug)]
enum DemoError {
    BspProfileInvalid,
    Profile(ProfileError),
    Radio(RadioOperationError),
    Transport(TransportError),
    NoPong,
    UnexpectedDelivery,
}

impl fmt::Display for DemoError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "LoRa ping example failed: {self:?}")
    }
}

impl Error for DemoError {}

fn run_demo() -> Result<DemoReport, DemoError> {
    validate_compile_profile().map_err(|_| DemoError::BspProfileInvalid)?;
    let profile = example_profile();
    profile.validate().map_err(DemoError::Profile)?;

    let mut radio = VirtualSx1262::default();
    radio
        .configure_lora(profile.radio)
        .map_err(DemoError::Radio)?;
    profile
        .check_transmission(PING_FRAME.len(), FIXTURE_AIRTIME_MS, 0)
        .map_err(DemoError::Profile)?;
    radio.transmit(PING_FRAME).map_err(DemoError::Radio)?;

    let mut healthy_link = SimulatedTransport::new(
        TransportKind::Lora,
        transport_config(42, 1, true, 0, 1000, 3, 42),
    )
    .map_err(DemoError::Transport)?;
    let send_receipt = healthy_link
        .send(PING_FRAME)
        .map_err(DemoError::Transport)?;
    radio
        .queue_receive(PONG_FRAME)
        .map_err(DemoError::Radio)?;
    let mut receive_buffer = [0u8; MAX_RADIO_FRAME_BYTES];
    let received_len = radio
        .receive(&mut receive_buffer)
        .map_err(DemoError::Radio)?
        .ok_or(DemoError::NoPong)?;
    let received_payload = receive_buffer[..received_len].to_vec();

    let mut loss_link = SimulatedTransport::new(
        TransportKind::Lora,
        transport_config(43, 2, true, 1000, 1000, 3, 42),
    )
    .map_err(DemoError::Transport)?;
    let loss_error = match loss_link.send(PING_FRAME) {
        Err(error @ TransportError::PacketLost { .. }) => error,
        Err(error) => return Err(DemoError::Transport(error)),
        Ok(_) => return Err(DemoError::UnexpectedDelivery),
    };

    let mut reconnect_link = SimulatedTransport::new(
        TransportKind::Lora,
        transport_config(44, 3, false, 0, 1000, 3, 17),
    )
    .map_err(DemoError::Transport)?;
    let reconnect_receipt = reconnect_link
        .reconnect()
        .map_err(DemoError::Transport)?;
    let reconnect_send_receipt = reconnect_link
        .send(PING_FRAME)
        .map_err(DemoError::Transport)?;

    Ok(DemoReport {
        profile,
        send_receipt,
        loss_error,
        reconnect_receipt,
        reconnect_send_receipt,
        received_payload,
        transmitted_frame_count: radio.transmitted().len(),
        evidence_scope: healthy_link.status().evidence_scope,
    })
}

fn main() -> Result<(), DemoError> {
    let report = run_demo()?;
    println!("board_profile={PROFILE_ID}");
    println!("board_support_maturity={SUPPORT_MATURITY}");
    println!("board_physical_status={PHYSICAL_STATUS}");
    println!("radio=virtual-sx1262-style-subghz");
    println!("transport=lora");
    println!("ping_bytes={}", report.send_receipt.payload_bytes);
    println!("pong={}", String::from_utf8_lossy(&report.received_payload));
    println!(
        "latency_ms={}",
        report.send_receipt.estimated_latency_ms
    );
    println!("loss=packet_lost");
    println!("reconnect_attempts={}", report.reconnect_receipt.attempts);
    println!("reconnect_connected={}", report.reconnect_receipt.connected);
    println!("reconnect_latency_ms={}", report.reconnect_send_receipt.estimated_latency_ms);
    println!("transmitted_frames={}", report.transmitted_frame_count);
    println!("region={}", report.profile.region.region_id);
    println!(
        "duty_cycle_permille={}",
        report.profile.region.duty_cycle_permille
    );
    println!(
        "silicon_frequency_hz={}..{}",
        RADIO_CAPABILITIES.frequency_hz.minimum,
        RADIO_CAPABILITIES.frequency_hz.maximum
    );
    if report.profile.rf_range_m.is_some() {
        println!("rf_range=profile-supplied");
    } else {
        println!("rf_range=UNVERIFIED");
    }
    println!("evidence_scope={}", report.evidence_scope.as_str());
    println!("activation_allowed=false");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_lora_ping_builds_without_radio_hardware() {
        let first = run_demo().expect("virtual ping completes");
        let second = run_demo().expect("repeat virtual ping completes");
        assert_eq!(first, second);
        assert_eq!(first.received_payload, PONG_FRAME);
        assert_eq!(first.transmitted_frame_count, 1);
        assert_eq!(first.evidence_scope, EvidenceScope::SoftwareSimulationOnly);
        assert_eq!(PROFILE_ID, "stm32wl55jc-compile-only");
        assert_eq!(PHYSICAL_STATUS, "UNVERIFIED");
    }

    #[test]
    fn test_lora_payload_and_profile_limits_are_enforced() {
        let profile = example_profile();
        assert_eq!(
            profile.check_transmission(
                profile.max_payload_bytes + 1,
                FIXTURE_AIRTIME_MS,
                0
            ),
            Err(ProfileError::PayloadTooLarge)
        );
        assert_eq!(
            profile.check_transmission(8, profile.max_airtime_ms + 1, 0),
            Err(ProfileError::AirtimeTooLong)
        );
        assert_eq!(
            profile.check_transmission(8, 100, 5_901),
            Err(ProfileError::DutyCycleExceeded)
        );
        assert_eq!(
            profile.check_transmission(0, 100, 0),
            Err(ProfileError::EmptyPayload)
        );

        let invalid_radio = LoraProfile {
            radio: LoRaConfig {
                frequency_hz: 149_999_999,
                ..profile.radio
            },
            ..profile.clone()
        };
        assert_eq!(
            invalid_radio.validate(),
            Err(ProfileError::Radio(
                RadioConfigurationError::FrequencyOutOfRange
            ))
        );

        let mut radio = VirtualSx1262::default();
        radio.configure_lora(profile.radio).expect("valid radio profile");
        assert_eq!(
            radio.transmit(&vec![0u8; MAX_RADIO_FRAME_BYTES + 1]),
            Err(RadioOperationError::FrameTooLarge)
        );
    }

    #[test]
    fn test_virtual_radio_models_loss_delay_and_reconnect_deterministically() {
        let first = run_demo().expect("scenario completes");
        let second = run_demo().expect("same scenario repeats");
        assert_eq!(first, second);
        assert_eq!(first.send_receipt.estimated_latency_ms, 42);
        assert_eq!(
            first.loss_error,
            TransportError::PacketLost { sequence: 1 }
        );
        assert_eq!(first.reconnect_receipt.attempts, 1);
        assert!(first.reconnect_receipt.connected);
        assert_eq!(first.reconnect_send_receipt.estimated_latency_ms, 17);

        let mut exhausted = SimulatedTransport::new(
            TransportKind::Lora,
            transport_config(45, 4, false, 0, 0, 2, 10),
        )
        .expect("valid reconnect fixture");
        assert_eq!(
            exhausted.reconnect(),
            Err(TransportError::ReconnectExhausted { attempts: 2 })
        );
    }

    #[test]
    fn test_duty_cycle_and_region_constraints_are_profile_inputs_not_guessed() {
        let mut profile = example_profile();
        profile.region.region_id.clear();
        assert_eq!(profile.validate(), Err(ProfileError::MissingRegion));

        let mut profile = example_profile();
        profile.region.duty_cycle_permille = 0;
        assert_eq!(profile.validate(), Err(ProfileError::InvalidDutyCycle));

        let mut profile = example_profile();
        profile.region.duty_cycle_permille = 1001;
        assert_eq!(profile.validate(), Err(ProfileError::InvalidDutyCycle));

        let profile = example_profile();
        assert_eq!(profile.region.region_id, "LAB-TEST-REGION");
        assert_eq!(profile.region.duty_cycle_permille, 100);
        assert_eq!(profile.region.duty_cycle_window_ms, 60_000);
    }

    #[test]
    fn test_example_marks_rf_range_unverified() {
        let profile = example_profile();
        assert_eq!(profile.rf_range_m, None);
        let report = run_demo().expect("virtual ping completes");
        assert_eq!(report.profile.rf_range_m, None);
        assert_eq!(report.evidence_scope, EvidenceScope::SoftwareSimulationOnly);
    }

    #[test]
    fn receive_buffer_errors_do_not_drop_the_queued_frame() {
        let mut radio = VirtualSx1262::default();
        radio.configure_lora(example_profile().radio).unwrap();
        radio.queue_receive(PONG_FRAME).unwrap();
        assert_eq!(
            radio.receive(&mut [0u8; 2]),
            Err(RadioOperationError::ReceiveBufferTooSmall)
        );
        let mut buffer = [0u8; MAX_RADIO_FRAME_BYTES];
        let length = radio.receive(&mut buffer).unwrap().unwrap();
        assert_eq!(&buffer[..length], PONG_FRAME);
    }
}
