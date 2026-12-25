//! Deterministic host-only BG95 LTE/MQTT software example; no modem or network is accessed.
#![forbid(unsafe_code)]

use helmet_proto::{
    decode_frame, encode_frame, CodecError, FrameHeader, ReplayWindow, MAX_FRAME_LEN,
    MAX_PAYLOAD_LEN,
};
use helmet_transport::{
    Availability, EvidenceScope, SendReceipt, SimulatedTransport, SimulatedTransportConfig,
    TransportError, TransportKind, TransportProvider, TransportStatus,
};
use std::collections::HashMap;
use std::error::Error;
use std::fmt;

const MAX_AT_COMMAND_BYTES: usize = 128;
const MAX_MQTT_PAYLOAD_BYTES: usize = MAX_FRAME_LEN;
const MOCK_BROKER_HOST: &str = "broker.mock";
const MOCK_BROKER_PORT: u16 = 1883;
const TEST_KEY: [u8; 32] = [0x42; 32];
const EVENT_PAYLOAD: &[u8] = &[0xa2, 0x00, 0x01, 0x01, 0xa1, 0x00, 0x01];

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum BrokerError {
    InvalidState,
    InvalidEndpoint,
    InvalidClientId,
    InvalidTopic,
    EmptyPayload,
    UnsupportedQos,
    Rejected,
    AuthenticationFailed,
    InvalidFrame,
    ReplayRejected,
}

impl fmt::Display for BrokerError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "mock broker error: {self:?}")
    }
}

impl Error for BrokerError {}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct PubAck {
    packet_id: u16,
    reason_code: u8,
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct PublishedMessage {
    topic: String,
    payload: Vec<u8>,
    qos: u8,
    packet_id: u16,
    device_id: u64,
    key_epoch: u32,
    sequence: u64,
}

trait MqttBroker {
    fn open(&mut self, host: &str, port: u16) -> Result<(), BrokerError>;
    fn connect(&mut self, client_id: &str) -> Result<(), BrokerError>;
    fn publish(
        &mut self,
        topic: &str,
        payload: &[u8],
        qos: u8,
        packet_id: u16,
    ) -> Result<PubAck, BrokerError>;
    fn disconnect(&mut self) -> Result<(), BrokerError>;
    fn close(&mut self) -> Result<(), BrokerError>;
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
struct MockMqttBroker {
    opened: bool,
    connected: bool,
    reject_publishes: bool,
    published: Vec<PublishedMessage>,
    replay_windows: HashMap<(u64, u32), ReplayWindow>,
    highest_epoch_by_device: HashMap<u64, u32>,
}

impl MockMqttBroker {
    fn published(&self) -> &[PublishedMessage] {
        &self.published
    }
}

impl MqttBroker for MockMqttBroker {
    fn open(&mut self, host: &str, port: u16) -> Result<(), BrokerError> {
        if self.opened || self.connected {
            return Err(BrokerError::InvalidState);
        }
        if host != MOCK_BROKER_HOST || port != MOCK_BROKER_PORT {
            return Err(BrokerError::InvalidEndpoint);
        }
        self.opened = true;
        Ok(())
    }

    fn connect(&mut self, client_id: &str) -> Result<(), BrokerError> {
        if !self.opened || self.connected {
            return Err(BrokerError::InvalidState);
        }
        if client_id.is_empty() || client_id.len() > 64 {
            return Err(BrokerError::InvalidClientId);
        }
        self.connected = true;
        Ok(())
    }

    fn publish(
        &mut self,
        topic: &str,
        payload: &[u8],
        qos: u8,
        packet_id: u16,
    ) -> Result<PubAck, BrokerError> {
        if !self.connected {
            return Err(BrokerError::InvalidState);
        }
        if !topic.starts_with("helmet/") || topic.len() > 96 {
            return Err(BrokerError::InvalidTopic);
        }
        if payload.is_empty() {
            return Err(BrokerError::EmptyPayload);
        }
        if payload.len() > MAX_MQTT_PAYLOAD_BYTES {
            return Err(BrokerError::Rejected);
        }
        if qos != 1 || packet_id == 0 {
            return Err(BrokerError::UnsupportedQos);
        }
        if self.reject_publishes {
            return Err(BrokerError::Rejected);
        }

        let mut plaintext = [0u8; MAX_PAYLOAD_LEN];
        let decoded = decode_frame(&TEST_KEY, payload, &mut plaintext).map_err(|error| {
            match error {
                CodecError::AuthenticationFailed => BrokerError::AuthenticationFailed,
                _ => BrokerError::InvalidFrame,
            }
        })?;
        let header = decoded.header;
        if self
            .highest_epoch_by_device
            .get(&header.device_id)
            .is_some_and(|highest| header.key_epoch < *highest)
        {
            return Err(BrokerError::ReplayRejected);
        }

        let replay_key = (header.device_id, header.key_epoch);
        let window = self.replay_windows.entry(replay_key).or_default();
        if !window.would_accept(header.sequence) {
            return Err(BrokerError::ReplayRejected);
        }
        window
            .commit(header.sequence)
            .map_err(|_| BrokerError::ReplayRejected)?;
        self.highest_epoch_by_device
            .entry(header.device_id)
            .and_modify(|highest| *highest = (*highest).max(header.key_epoch))
            .or_insert(header.key_epoch);
        self.published.push(PublishedMessage {
            topic: topic.to_owned(),
            payload: payload.to_vec(),
            qos,
            packet_id,
            device_id: header.device_id,
            key_epoch: header.key_epoch,
            sequence: header.sequence,
        });
        Ok(PubAck {
            packet_id,
            reason_code: 0,
        })
    }

    fn disconnect(&mut self) -> Result<(), BrokerError> {
        if !self.connected {
            return Err(BrokerError::InvalidState);
        }
        self.connected = false;
        Ok(())
    }

    fn close(&mut self) -> Result<(), BrokerError> {
        if !self.opened || self.connected {
            return Err(BrokerError::InvalidState);
        }
        self.opened = false;
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum ModemState {
    Reset,
    Ready,
    SimReady,
    Registered,
    MqttOpen,
    MqttConnected,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum ModemError {
    CommandTooLong,
    InvalidCommand,
    UnsupportedCommand,
    InvalidState,
    Timeout,
    NetworkLost,
    PayloadTooLarge,
    PayloadLengthMismatch,
    MissingPublishPrompt,
    Broker(BrokerError),
}

impl fmt::Display for ModemError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "mock modem error: {self:?}")
    }
}

impl Error for ModemError {}

struct PendingPublish {
    topic: String,
    expected_len: usize,
    message_id: u16,
    qos: u8,
}

trait AtCommandPort {
    fn execute(&mut self, command: &str) -> Result<String, ModemError>;
    fn write_payload(&mut self, payload: &[u8]) -> Result<String, ModemError>;
}

struct MockBg95Modem<B: MqttBroker> {
    broker: B,
    state: ModemState,
    echo_disabled: bool,
    pending_publish: Option<PendingPublish>,
    command_log: Vec<String>,
    fail_open_timeout: bool,
    fail_reset_timeout: bool,
    network_lost: bool,
}

impl<B: MqttBroker> MockBg95Modem<B> {
    fn new(broker: B) -> Self {
        Self {
            broker,
            state: ModemState::Reset,
            echo_disabled: false,
            pending_publish: None,
            command_log: Vec::new(),
            fail_open_timeout: false,
            fail_reset_timeout: false,
            network_lost: false,
        }
    }

    #[cfg(test)]
    fn with_open_timeout(broker: B) -> Self {
        let mut modem = Self::new(broker);
        modem.fail_open_timeout = true;
        modem
    }

    #[cfg(test)]
    fn with_reset_timeout(broker: B) -> Self {
        let mut modem = Self::new(broker);
        modem.fail_reset_timeout = true;
        modem
    }

    #[cfg(test)]
    fn with_network_loss(broker: B) -> Self {
        let mut modem = Self::new(broker);
        modem.network_lost = true;
        modem
    }

    fn broker(&self) -> &B {
        &self.broker
    }

    fn command_count(&self) -> usize {
        self.command_log.len()
    }
}

impl<B: MqttBroker> AtCommandPort for MockBg95Modem<B> {
    fn execute(&mut self, command: &str) -> Result<String, ModemError> {
        if command.is_empty() || command.contains('\r') || command.contains('\n') {
            return Err(ModemError::InvalidCommand);
        }
        if command.len() > MAX_AT_COMMAND_BYTES {
            return Err(ModemError::CommandTooLong);
        }
        if self.pending_publish.is_some() {
            return Err(ModemError::InvalidState);
        }
        self.command_log.push(command.to_owned());

        match command {
            "AT" if self.state == ModemState::Reset => {
                self.state = ModemState::Ready;
                Ok("OK\r\n".to_owned())
            }
            "ATE0" if self.state == ModemState::Ready => {
                self.echo_disabled = true;
                Ok("OK\r\n".to_owned())
            }
            "AT+CPIN?" if self.state == ModemState::Ready && self.echo_disabled => {
                self.state = ModemState::SimReady;
                Ok("+CPIN: READY\r\nOK\r\n".to_owned())
            }
            "AT+CSQ"
                if matches!(self.state, ModemState::SimReady | ModemState::Registered) =>
            {
                if self.network_lost {
                    return Err(ModemError::NetworkLost);
                }
                Ok("+CSQ: 20,99\r\nOK\r\n".to_owned())
            }
            "AT+QNWINFO" if self.state == ModemState::SimReady => {
                if self.network_lost {
                    return Err(ModemError::NetworkLost);
                }
                self.state = ModemState::Registered;
                Ok("+QNWINFO: \"CAT-M1\",\"00101\",\"LTE BAND 20\",\"791\"\r\nOK\r\n"
                    .to_owned())
            }
            "AT+CGATT?" if self.state == ModemState::Registered => {
                if self.network_lost {
                    return Err(ModemError::NetworkLost);
                }
                Ok("+CGATT: 1\r\nOK\r\n".to_owned())
            }
            "AT+CFUN=1,1" => {
                if self.fail_reset_timeout {
                    return Err(ModemError::Timeout);
                }
                match self.state {
                    ModemState::MqttConnected => {
                        self.broker
                            .disconnect()
                            .map_err(ModemError::Broker)?;
                        self.broker.close().map_err(ModemError::Broker)?;
                    }
                    ModemState::MqttOpen => {
                        self.broker.close().map_err(ModemError::Broker)?;
                    }
                    _ => {}
                }
                self.state = ModemState::Reset;
                self.echo_disabled = false;
                self.network_lost = false;
                Ok("OK\r\n".to_owned())
            }
            _ if command.starts_with("AT+QMTOPEN=") => {
                if self.state != ModemState::Registered {
                    return Err(ModemError::InvalidState);
                }
                if self.network_lost {
                    return Err(ModemError::NetworkLost);
                }
                if self.fail_open_timeout {
                    return Err(ModemError::Timeout);
                }
                let (host, port) = parse_host_port(command)?;
                self.broker
                    .open(host, port)
                    .map_err(ModemError::Broker)?;
                self.state = ModemState::MqttOpen;
                Ok("+QMTOPEN: 0,0\r\nOK\r\n".to_owned())
            }
            _ if command.starts_with("AT+QMTCONN=") => {
                if self.state != ModemState::MqttOpen {
                    return Err(ModemError::InvalidState);
                }
                if self.network_lost {
                    return Err(ModemError::NetworkLost);
                }
                let client_id = parse_client_id(command)?;
                self.broker
                    .connect(client_id)
                    .map_err(ModemError::Broker)?;
                self.state = ModemState::MqttConnected;
                Ok("+QMTCONN: 0,0,0\r\nOK\r\n".to_owned())
            }
            _ if command.starts_with("AT+QMTPUB=") => {
                if self.state != ModemState::MqttConnected {
                    return Err(ModemError::InvalidState);
                }
                if self.network_lost {
                    return Err(ModemError::NetworkLost);
                }
                self.pending_publish = Some(parse_publish(command)?);
                if self
                    .pending_publish
                    .as_ref()
                    .is_some_and(|pending| pending.expected_len == 0
                        || pending.expected_len > MAX_MQTT_PAYLOAD_BYTES)
                {
                    self.pending_publish = None;
                    return Err(ModemError::PayloadTooLarge);
                }
                Ok(">".to_owned())
            }
            "AT+QMTDISC=0" if self.state == ModemState::MqttConnected => {
                self.broker
                    .disconnect()
                    .map_err(ModemError::Broker)?;
                self.state = ModemState::MqttOpen;
                Ok("+QMTDISC: 0,0\r\nOK\r\n".to_owned())
            }
            "AT+QMTCLOSE=0" if self.state == ModemState::MqttOpen => {
                self.broker.close().map_err(ModemError::Broker)?;
                self.state = ModemState::Registered;
                Ok("+QMTCLOSE: 0,0\r\nOK\r\n".to_owned())
            }
            "AT" | "ATE0" | "AT+CPIN?" | "AT+CSQ" | "AT+QNWINFO" | "AT+CGATT?"
            | "AT+QMTDISC=0" | "AT+QMTCLOSE=0" => Err(ModemError::InvalidState),
            _ => Err(ModemError::UnsupportedCommand),
        }
    }

    fn write_payload(&mut self, payload: &[u8]) -> Result<String, ModemError> {
        let pending = self
            .pending_publish
            .take()
            .ok_or(ModemError::MissingPublishPrompt)?;
        if payload.len() != pending.expected_len {
            return Err(ModemError::PayloadLengthMismatch);
        }
        if payload.is_empty() || payload.len() > MAX_MQTT_PAYLOAD_BYTES {
            return Err(ModemError::PayloadTooLarge);
        }
        let ack = self
            .broker
            .publish(
                &pending.topic,
                payload,
                pending.qos,
                pending.message_id,
            )
            .map_err(ModemError::Broker)?;
        if ack.packet_id != pending.message_id || ack.reason_code != 0 {
            return Err(ModemError::Broker(BrokerError::Rejected));
        }
        Ok(format!(
            "+QMTPUB: 0,{},0\r\nOK\r\n",
            pending.message_id
        ))
    }
}

fn parse_host_port(command: &str) -> Result<(&str, u16), ModemError> {
    let rest = command
        .strip_prefix("AT+QMTOPEN=0,\"")
        .ok_or(ModemError::InvalidCommand)?;
    let (host, port) = rest
        .split_once("\",")
        .ok_or(ModemError::InvalidCommand)?;
    let port = port.parse::<u16>().map_err(|_| ModemError::InvalidCommand)?;
    if host.is_empty() || port == 0 {
        return Err(ModemError::InvalidCommand);
    }
    Ok((host, port))
}

fn parse_client_id(command: &str) -> Result<&str, ModemError> {
    let rest = command
        .strip_prefix("AT+QMTCONN=0,\"")
        .ok_or(ModemError::InvalidCommand)?;
    let client_id = rest
        .strip_suffix('"')
        .ok_or(ModemError::InvalidCommand)?;
    if client_id.is_empty() || client_id.len() > 64 {
        return Err(ModemError::InvalidCommand);
    }
    Ok(client_id)
}

fn parse_publish(command: &str) -> Result<PendingPublish, ModemError> {
    let rest = command
        .strip_prefix("AT+QMTPUB=0,")
        .ok_or(ModemError::InvalidCommand)?;
    let (message_id, rest) = rest
        .split_once(',')
        .ok_or(ModemError::InvalidCommand)?;
    let (qos, rest) = rest.split_once(',').ok_or(ModemError::InvalidCommand)?;
    let (retain, rest) = rest.split_once(',').ok_or(ModemError::InvalidCommand)?;
    let message_id = message_id
        .parse::<u16>()
        .map_err(|_| ModemError::InvalidCommand)?;
    if message_id == 0 || qos != "1" || retain != "0" {
        return Err(ModemError::InvalidCommand);
    }
    let rest = rest.strip_prefix('"').ok_or(ModemError::InvalidCommand)?;
    let (topic, length) = rest
        .split_once("\",")
        .ok_or(ModemError::InvalidCommand)?;
    if topic.is_empty() || topic.len() > 96 {
        return Err(ModemError::InvalidCommand);
    }
    let expected_len = length
        .parse::<usize>()
        .map_err(|_| ModemError::InvalidCommand)?;
    Ok(PendingPublish {
        topic: topic.to_owned(),
        expected_len,
        message_id,
        qos: 1,
    })
}

fn encode_test_frame(key: &[u8; 32], sequence: u64) -> Vec<u8> {
    encode_test_frame_with_epoch(key, 1, sequence)
}

fn encode_test_frame_with_epoch(key: &[u8; 32], key_epoch: u32, sequence: u64) -> Vec<u8> {
    let header = FrameHeader {
        device_id: 0x4845_4c4d_4554,
        key_epoch,
        sequence,
        monotonic_timestamp_us: sequence * 1_000_000,
    };
    let mut output = [0u8; MAX_FRAME_LEN];
    let len = encode_frame(key, header, EVENT_PAYLOAD, &mut output)
        .expect("fixed deterministic-CBOR fixture encodes");
    output[..len].to_vec()
}

fn publish_frame<B: MqttBroker>(
    modem: &mut MockBg95Modem<B>,
    message_id: u16,
    frame: &[u8],
) -> Result<String, ModemError> {
    let command = format!(
        "AT+QMTPUB=0,{message_id},1,0,\"helmet/demo/events\",{}",
        frame.len()
    );
    modem.execute(&command)?;
    modem.write_payload(frame)
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct DemoReport {
    transport_status: TransportStatus,
    transport_receipt: SendReceipt,
    published: PublishedMessage,
    at_command_count: usize,
    frame_len: usize,
}

#[derive(Debug)]
enum DemoError {
    Transport(TransportError),
    Modem(ModemError),
    LteUnavailable,
    NoPublishedMessage,
}

impl fmt::Display for DemoError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Transport(error) => write!(formatter, "transport failed: {error}"),
            Self::Modem(error) => write!(formatter, "modem failed: {error}"),
            Self::LteUnavailable => formatter.write_str("LTE software scenario is unavailable"),
            Self::NoPublishedMessage => formatter.write_str("mock broker accepted no message"),
        }
    }
}

impl Error for DemoError {}

fn run_demo() -> Result<DemoReport, DemoError> {
    let frame = encode_test_frame(&TEST_KEY, 1);
    let mut config = SimulatedTransportConfig::fixture(42, 7);
    config.distance_m = 2;
    config.range_limit_m = 50;
    config.signal_quality_percent = 80;
    config.quality_confidence_percent = 90;
    config.packet_loss_permille = 0;
    config.base_latency_ms = 25;
    config.latency_jitter_ms = 0;
    config.reconnect_success_permille = 1000;

    let mut lte = SimulatedTransport::new(TransportKind::Lte, config)
        .map_err(DemoError::Transport)?;
    let transport_status = lte.status();
    if transport_status.availability != Availability::Available {
        return Err(DemoError::LteUnavailable);
    }
    let transport_receipt = lte.send(&frame).map_err(DemoError::Transport)?;

    let mut modem = MockBg95Modem::new(MockMqttBroker::default());
    for command in [
        "AT",
        "ATE0",
        "AT+CPIN?",
        "AT+CSQ",
        "AT+QNWINFO",
        "AT+CGATT?",
        "AT+QMTOPEN=0,\"broker.mock\",1883",
        "AT+QMTCONN=0,\"helmet-demo\"",
    ] {
        modem.execute(command).map_err(DemoError::Modem)?;
    }
    publish_frame(&mut modem, 1, &frame).map_err(DemoError::Modem)?;
    modem
        .execute("AT+QMTDISC=0")
        .map_err(DemoError::Modem)?;
    modem
        .execute("AT+QMTCLOSE=0")
        .map_err(DemoError::Modem)?;

    let published = modem
        .broker()
        .published()
        .first()
        .cloned()
        .ok_or(DemoError::NoPublishedMessage)?;
    Ok(DemoReport {
        transport_status,
        transport_receipt,
        published,
        at_command_count: modem.command_count(),
        frame_len: frame.len(),
    })
}

fn main() -> Result<(), DemoError> {
    let report = run_demo()?;
    println!("transport={}", report.transport_status.kind.as_str());
    println!(
        "availability={}",
        report.transport_status.availability.as_str()
    );
    println!("transport_sequence={}", report.transport_receipt.sequence);
    println!("transport_payload_bytes={}", report.transport_receipt.payload_bytes);
    println!("at_command_count={}", report.at_command_count);
    println!("mqtt_topic={}", report.published.topic);
    println!("mqtt_packet_id={}", report.published.packet_id);
    println!("mqtt_qos={}", report.published.qos);
    println!("published_messages=1");
    println!("frame_len={}", report.frame_len);
    println!("protocol=helmet-proto-v1");
    println!("idempotency=replay-window");
    println!(
        "evidence_scope={}",
        report.transport_status.evidence_scope.as_str()
    );
    println!("activation_allowed=false");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn connected_modem(reject_publishes: bool) -> MockBg95Modem<MockMqttBroker> {
        let mut broker = MockMqttBroker::default();
        broker.reject_publishes = reject_publishes;
        let mut modem = MockBg95Modem::new(broker);
        for command in [
            "AT",
            "ATE0",
            "AT+CPIN?",
            "AT+CSQ",
            "AT+QNWINFO",
            "AT+CGATT?",
            "AT+QMTOPEN=0,\"broker.mock\",1883",
            "AT+QMTCONN=0,\"helmet-demo\"",
        ] {
            modem.execute(command).expect("mock command succeeds");
        }
        modem
    }

    #[test]
    fn demo_is_deterministic_and_software_only() {
        let first = run_demo().expect("demo completes");
        let second = run_demo().expect("second demo completes");
        assert_eq!(first, second);
        assert_eq!(
            first.transport_status.evidence_scope,
            EvidenceScope::SoftwareSimulationOnly
        );
        assert_eq!(first.published.topic, "helmet/demo/events");
        assert_eq!(first.published.sequence, 1);
        assert_eq!(first.published.qos, 1);
        assert_eq!(first.at_command_count, 11);
        assert_eq!(first.frame_len, first.published.payload.len());
    }

    #[test]
    fn mqtt_commands_require_the_correct_state() {
        let mut modem = MockBg95Modem::new(MockMqttBroker::default());
        assert_eq!(
            modem.execute("AT+QMTOPEN=0,\"broker.mock\",1883"),
            Err(ModemError::InvalidState)
        );
        modem.execute("AT").expect("AT");
        modem.execute("ATE0").expect("ATE0");
        modem.execute("AT+CPIN?").expect("SIM ready");
        modem.execute("AT+QNWINFO").expect("registered");
        modem.execute("AT+QMTOPEN=0,\"broker.mock\",1883")
            .expect("broker opened");
        assert_eq!(
            modem.execute("AT+QMTPUB=0,1,1,0,\"helmet/demo/events\",64"),
            Err(ModemError::InvalidState)
        );
    }

    #[test]
    fn mqtt_publish_uses_protocol_authentication_and_idempotency() {
        let mut modem = connected_modem(false);
        let frame = encode_test_frame(&TEST_KEY, 1);
        publish_frame(&mut modem, 1, &frame).expect("authenticated frame accepted");
        assert_eq!(modem.broker().published().len(), 1);
        assert_eq!(modem.broker().published()[0].sequence, 1);

        assert_eq!(
            publish_frame(&mut modem, 2, &frame),
            Err(ModemError::Broker(BrokerError::ReplayRejected))
        );
        assert_eq!(modem.broker().published().len(), 1);

        let wrong_key = [0x24; 32];
        let unauthenticated = encode_test_frame(&wrong_key, 2);
        assert_eq!(
            publish_frame(&mut modem, 3, &unauthenticated),
            Err(ModemError::Broker(BrokerError::AuthenticationFailed))
        );
        assert_eq!(modem.broker().published().len(), 1);
    }

    #[test]
    fn older_key_epoch_is_rejected_after_epoch_advance() {
        let mut modem = connected_modem(false);
        let newer = encode_test_frame_with_epoch(&TEST_KEY, 2, 1);
        publish_frame(&mut modem, 1, &newer).expect("new key epoch accepted");
        let older = encode_test_frame_with_epoch(&TEST_KEY, 1, 2);
        assert_eq!(
            publish_frame(&mut modem, 2, &older),
            Err(ModemError::Broker(BrokerError::ReplayRejected))
        );
        assert_eq!(modem.broker().published().len(), 1);
    }

    #[test]
    fn publish_payload_must_match_the_prompt_length() {
        let mut modem = connected_modem(false);
        let frame = encode_test_frame(&TEST_KEY, 1);
        let command = format!(
            "AT+QMTPUB=0,1,1,0,\"helmet/demo/events\",{}",
            frame.len() + 1
        );
        modem.execute(&command).expect("publish prompt");
        assert_eq!(
            modem.write_payload(&frame),
            Err(ModemError::PayloadLengthMismatch)
        );
        assert!(modem.broker().published().is_empty());
    }

    #[test]
    fn open_timeout_does_not_create_a_broker_session() {
        let mut modem = MockBg95Modem::with_open_timeout(MockMqttBroker::default());
        for command in ["AT", "ATE0", "AT+CPIN?", "AT+QNWINFO"] {
            modem.execute(command).expect("registration step");
        }
        assert_eq!(
            modem.execute("AT+QMTOPEN=0,\"broker.mock\",1883"),
            Err(ModemError::Timeout)
        );
        assert!(!modem.broker().opened);
    }

    #[test]
    fn modem_reset_timeout_and_network_loss_are_fail_visible() {
        let mut reset = MockBg95Modem::with_reset_timeout(MockMqttBroker::default());
        for command in ["AT", "ATE0", "AT+CPIN?", "AT+QNWINFO"] {
            reset.execute(command).expect("registration step");
        }
        assert_eq!(
            reset.execute("AT+CFUN=1,1"),
            Err(ModemError::Timeout)
        );
        assert_eq!(reset.state, ModemState::Registered);

        let mut lost = MockBg95Modem::with_network_loss(MockMqttBroker::default());
        for command in ["AT", "ATE0", "AT+CPIN?"] {
            lost.execute(command).expect("SIM remains ready");
        }
        assert_eq!(lost.execute("AT+CSQ"), Err(ModemError::NetworkLost));
        assert_eq!(lost.execute("AT+QNWINFO"), Err(ModemError::NetworkLost));
    }

    #[test]
    fn broker_publish_rejection_is_propagated() {
        let mut modem = connected_modem(true);
        let frame = encode_test_frame(&TEST_KEY, 1);
        assert_eq!(
            publish_frame(&mut modem, 1, &frame),
            Err(ModemError::Broker(BrokerError::Rejected))
        );
        assert!(modem.broker().published().is_empty());
    }

    #[test]
    fn oversized_and_unsupported_commands_fail_closed() {
        let mut modem = MockBg95Modem::new(MockMqttBroker::default());
        assert_eq!(
            modem.execute(&"A".repeat(MAX_AT_COMMAND_BYTES + 1)),
            Err(ModemError::CommandTooLong)
        );
        modem.execute("AT").expect("AT");
        assert_eq!(
            modem.execute("AT+UNKNOWN"),
            Err(ModemError::UnsupportedCommand)
        );
    }

    #[test]
    fn publish_prompt_blocks_other_commands_until_payload_is_written() {
        let mut modem = connected_modem(false);
        let frame = encode_test_frame(&TEST_KEY, 1);
        let command = format!(
            "AT+QMTPUB=0,1,1,0,\"helmet/demo/events\",{}",
            frame.len()
        );
        modem.execute(&command).expect("publish prompt");
        assert_eq!(
            modem.execute("AT+QMTDISC=0"),
            Err(ModemError::InvalidState)
        );
        modem.write_payload(&frame).expect("payload accepted");
        modem.execute("AT+QMTDISC=0").expect("disconnect");
        modem.execute("AT+QMTCLOSE=0").expect("close");
        assert_eq!(modem.broker().published().len(), 1);
    }
}
