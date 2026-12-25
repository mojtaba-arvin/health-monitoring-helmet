#![forbid(unsafe_code)]

use helmet_transport::{
    Availability, EvidenceScope, SendReceipt, SimulatedTransport, SimulatedTransportConfig,
    TransportError, TransportKind, TransportProvider, TransportStatus,
};
use std::error::Error;
use std::fmt;

const MAX_AT_COMMAND_BYTES: usize = 128;
const MAX_MQTT_PAYLOAD_BYTES: usize = 256;
const MOCK_BROKER_HOST: &str = "broker.mock";
const MOCK_BROKER_PORT: u16 = 1883;
const EVENT_PAYLOAD: &[u8] =
    br#"{"event_id":"demo-001","status":"SIMULATED","evidence_scope":"SOFTWARE_SIMULATION_ONLY"}"#;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum BrokerError {
    InvalidState,
    InvalidEndpoint,
    InvalidClientId,
    InvalidTopic,
    EmptyPayload,
    UnsupportedQos,
    Rejected,
    PacketIdExhausted,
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
}

trait MqttBroker {
    fn open(&mut self, host: &str, port: u16) -> Result<(), BrokerError>;
    fn connect(&mut self, client_id: &str) -> Result<(), BrokerError>;
    fn publish(&mut self, topic: &str, payload: &[u8], qos: u8) -> Result<PubAck, BrokerError>;
    fn disconnect(&mut self) -> Result<(), BrokerError>;
    fn close(&mut self) -> Result<(), BrokerError>;
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct MockMqttBroker {
    opened: bool,
    connected: bool,
    next_packet_id: u16,
    reject_publishes: bool,
    published: Vec<PublishedMessage>,
}

impl Default for MockMqttBroker {
    fn default() -> Self {
        Self {
            opened: false,
            connected: false,
            next_packet_id: 1,
            reject_publishes: false,
            published: Vec::new(),
        }
    }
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

    fn publish(&mut self, topic: &str, payload: &[u8], qos: u8) -> Result<PubAck, BrokerError> {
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
        if qos != 1 {
            return Err(BrokerError::UnsupportedQos);
        }
        if self.reject_publishes {
            return Err(BrokerError::Rejected);
        }
        let packet_id = self.next_packet_id;
        self.next_packet_id = self
            .next_packet_id
            .checked_add(1)
            .ok_or(BrokerError::PacketIdExhausted)?;
        self.published.push(PublishedMessage {
            topic: topic.to_owned(),
            payload: payload.to_vec(),
            qos,
            packet_id,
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
        }
    }

    fn with_open_timeout(broker: B) -> Self {
        let mut modem = Self::new(broker);
        modem.fail_open_timeout = true;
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
                Ok("+CSQ: 20,99\r\nOK\r\n".to_owned())
            }
            "AT+QNWINFO" if self.state == ModemState::SimReady => {
                self.state = ModemState::Registered;
                Ok("+QNWINFO: \"CAT-M1\",\"00101\",\"LTE BAND 20\",\"791\"\r\nOK\r\n"
                    .to_owned())
            }
            "AT+CGATT?" if self.state == ModemState::Registered => {
                Ok("+CGATT: 1\r\nOK\r\n".to_owned())
            }
            _ if command.starts_with("AT+QMTOPEN=") => {
                if self.state != ModemState::Registered {
                    return Err(ModemError::InvalidState);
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
                let (topic, expected_len) = parse_publish(command)?;
                if expected_len == 0 || expected_len > MAX_MQTT_PAYLOAD_BYTES {
                    return Err(ModemError::PayloadTooLarge);
                }
                self.pending_publish = Some(PendingPublish {
                    topic,
                    expected_len,
                    message_id: 1,
                    qos: 1,
                });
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
            .publish(&pending.topic, payload, pending.qos)
            .map_err(ModemError::Broker)?;
        if ack.reason_code != 0 || ack.packet_id == 0 {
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

fn parse_publish(command: &str) -> Result<(String, usize), ModemError> {
    let rest = command
        .strip_prefix("AT+QMTPUB=0,1,1,0,\"")
        .ok_or(ModemError::InvalidCommand)?;
    let (topic, length) = rest
        .split_once("\",")
        .ok_or(ModemError::InvalidCommand)?;
    if topic.is_empty() || topic.len() > 96 {
        return Err(ModemError::InvalidCommand);
    }
    let length = length.parse::<usize>().map_err(|_| ModemError::InvalidCommand)?;
    Ok((topic.to_owned(), length))
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct DemoReport {
    transport_status: TransportStatus,
    transport_receipt: SendReceipt,
    published: PublishedMessage,
    at_command_count: usize,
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
    let transport_receipt = lte
        .send(EVENT_PAYLOAD)
        .map_err(DemoError::Transport)?;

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
    let publish_command = format!(
        "AT+QMTPUB=0,1,1,0,\"helmet/demo/events\",{}",
        EVENT_PAYLOAD.len()
    );
    modem
        .execute(&publish_command)
        .map_err(DemoError::Modem)?;
    modem
        .write_payload(EVENT_PAYLOAD)
        .map_err(DemoError::Modem)?;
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
        assert_eq!(first.published.payload, EVENT_PAYLOAD);
        assert_eq!(first.published.qos, 1);
        assert_eq!(first.at_command_count, 11);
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
        let publish = modem.execute(
            "AT+QMTPUB=0,1,1,0,\"helmet/demo/events\",4",
        );
        assert_eq!(publish, Err(ModemError::InvalidState));
    }

    #[test]
    fn publish_payload_must_match_the_prompt_length() {
        let mut modem = connected_modem(false);
        modem.execute("AT+QMTPUB=0,1,1,0,\"helmet/demo/events\",4")
            .expect("publish prompt");
        assert_eq!(
            modem.write_payload(b"abc"),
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
    fn broker_publish_rejection_is_propagated() {
        let mut modem = connected_modem(true);
        modem.execute("AT+QMTPUB=0,1,1,0,\"helmet/demo/events\",4")
            .expect("publish prompt");
        assert_eq!(
            modem.write_payload(b"test"),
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
        modem.execute("AT+QMTPUB=0,1,1,0,\"helmet/demo/events\",4")
            .expect("publish prompt");
        assert_eq!(
            modem.execute("AT+QMTDISC=0"),
            Err(ModemError::InvalidState)
        );
        modem.write_payload(b"test").expect("payload accepted");
        modem.execute("AT+QMTDISC=0").expect("disconnect");
        modem.execute("AT+QMTCLOSE=0").expect("close");
        assert!(modem.broker().published().len() == 1);
    }
}
