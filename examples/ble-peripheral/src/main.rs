#![forbid(unsafe_code)]

use helmet_hal::platform::{
    CapabilitySet, ComponentIdentity, HardwareProfile, PlatformCapability,
    HARDWARE_PROFILE_SCHEMA_VERSION,
};
use helmet_proto::{
    decode_frame, encode_frame, FrameHeader, ReplayWindow, MAX_FRAME_LEN, MAX_PAYLOAD_LEN,
};
use helmet_transport_ble::{
    AuthenticatedFrame, BleAdapter, BleConfig, BleError, BleGattPort, BleTransportError,
    DisconnectReport, FrameAuthenticator, LinkState, PumpStatus, FRAGMENT_HEADER_LEN,
};
use std::collections::VecDeque;
use std::error::Error;
use std::fmt;

const CENTRAL_DEVICE_ID: u64 = 0x4345_4e54_5241_4c;
const DEVICE_ID: u64 = 0x4845_4c4d_4554;
const CENTRAL_KEY: [u8; 32] = [0x51; 32];
const DEVICE_KEY: [u8; 32] = [0x72; 32];
const GATT_VALUE_LEN: usize = 24;
const REASSEMBLY_TIMEOUT_US: u64 = 10_000;
const TEST_PAYLOAD: &[u8] = &[0xa2, 0x00, 0x01, 0x01, 0xa0];

const TEST_SERVICE_UUID: [u8; 16] = [
    0x7d, 0x9a, 0x11, 0x00, 0x5a, 0x50, 0x4c, 0x41, 0x80, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x01,
];
const TEST_VERSION_UUID: [u8; 16] = [
    0x7d, 0x9a, 0x11, 0x01, 0x5a, 0x50, 0x4c, 0x41, 0x80, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x01,
];
const TEST_TELEMETRY_UUID: [u8; 16] = [
    0x7d, 0x9a, 0x11, 0x02, 0x5a, 0x50, 0x4c, 0x41, 0x80, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x01,
];
const TEST_CONTROL_UUID: [u8; 16] = [
    0x7d, 0x9a, 0x11, 0x03, 0x5a, 0x50, 0x4c, 0x41, 0x80, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x01,
];

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum GattCharacteristicId {
    Version,
    Telemetry,
    Control,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum GattOperation {
    Read,
    Notify,
    Write,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum AccessPolicy {
    PublicRead,
    AuthenticatedPeer,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct GattCharacteristicDescriptor {
    uuid: [u8; 16],
    operation: GattOperation,
    access: AccessPolicy,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct GattServiceDescriptor {
    uuid: [u8; 16],
    version: u16,
    version_characteristic: GattCharacteristicDescriptor,
    telemetry_characteristic: GattCharacteristicDescriptor,
    control_characteristic: GattCharacteristicDescriptor,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum GattAccessError {
    OperationNotAllowed,
    AuthenticationRequired,
}

impl GattServiceDescriptor {
    fn test_v1() -> Self {
        Self {
            uuid: TEST_SERVICE_UUID,
            version: 1,
            version_characteristic: GattCharacteristicDescriptor {
                uuid: TEST_VERSION_UUID,
                operation: GattOperation::Read,
                access: AccessPolicy::PublicRead,
            },
            telemetry_characteristic: GattCharacteristicDescriptor {
                uuid: TEST_TELEMETRY_UUID,
                operation: GattOperation::Notify,
                access: AccessPolicy::AuthenticatedPeer,
            },
            control_characteristic: GattCharacteristicDescriptor {
                uuid: TEST_CONTROL_UUID,
                operation: GattOperation::Write,
                access: AccessPolicy::AuthenticatedPeer,
            },
        }
    }

    fn characteristic(self, id: GattCharacteristicId) -> GattCharacteristicDescriptor {
        match id {
            GattCharacteristicId::Version => self.version_characteristic,
            GattCharacteristicId::Telemetry => self.telemetry_characteristic,
            GattCharacteristicId::Control => self.control_characteristic,
        }
    }

    fn authorize(
        self,
        characteristic: GattCharacteristicId,
        operation: GattOperation,
        link_state: LinkState,
        authenticated_peer_id: Option<u64>,
    ) -> Result<(), GattAccessError> {
        let descriptor = self.characteristic(characteristic);
        if descriptor.operation != operation {
            return Err(GattAccessError::OperationNotAllowed);
        }
        match descriptor.access {
            AccessPolicy::PublicRead if operation == GattOperation::Read => Ok(()),
            AccessPolicy::AuthenticatedPeer
                if link_state == LinkState::ConnectedAuthenticated
                    && authenticated_peer_id == Some(CENTRAL_DEVICE_ID) =>
            {
                Ok(())
            }
            _ => Err(GattAccessError::AuthenticationRequired),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum PortError {
    Disconnected,
    ValueTooLarge,
    OutputBufferTooSmall,
}

impl fmt::Display for PortError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "simulated GATT port error: {self:?}")
    }
}

struct SimulatedGattPort {
    connected: bool,
    max_value_len: usize,
    incoming: VecDeque<Vec<u8>>,
    notifications: Vec<Vec<u8>>,
}

impl SimulatedGattPort {
    fn new(max_value_len: usize) -> Self {
        Self {
            connected: false,
            max_value_len,
            incoming: VecDeque::new(),
            notifications: Vec::new(),
        }
    }

    fn set_connected(&mut self, connected: bool) {
        self.connected = connected;
    }

    fn queue_write(&mut self, value: Vec<u8>) -> Result<(), PortError> {
        if !self.connected {
            return Err(PortError::Disconnected);
        }
        if value.len() > self.max_value_len {
            return Err(PortError::ValueTooLarge);
        }
        self.incoming.push_back(value);
        Ok(())
    }

    fn take_notifications(&mut self) -> Vec<Vec<u8>> {
        std::mem::take(&mut self.notifications)
    }
}

impl BleGattPort for SimulatedGattPort {
    type Error = PortError;

    fn is_connected(&self) -> bool {
        self.connected
    }

    fn send_notification(&mut self, value: &[u8]) -> Result<(), Self::Error> {
        if !self.connected {
            return Err(PortError::Disconnected);
        }
        if value.len() > self.max_value_len {
            return Err(PortError::ValueTooLarge);
        }
        self.notifications.push(value.to_vec());
        Ok(())
    }

    fn receive_notification(&mut self, output: &mut [u8]) -> Result<Option<usize>, Self::Error> {
        if !self.connected {
            return Err(PortError::Disconnected);
        }
        let Some(value) = self.incoming.pop_front() else {
            return Ok(None);
        };
        if value.len() > output.len() {
            return Err(PortError::OutputBufferTooSmall);
        }
        output[..value.len()].copy_from_slice(&value);
        Ok(Some(value.len()))
    }
}

struct ProtocolAuthenticator {
    key: [u8; 32],
    expected_device_id: u64,
    highest_epoch: Option<u32>,
    replay_window: ReplayWindow,
}

impl ProtocolAuthenticator {
    fn new(key: [u8; 32], expected_device_id: u64) -> Self {
        Self {
            key,
            expected_device_id,
            highest_epoch: None,
            replay_window: ReplayWindow::default(),
        }
    }
}

impl FrameAuthenticator for ProtocolAuthenticator {
    fn authenticate(&mut self, frame: &[u8]) -> Option<AuthenticatedFrame> {
        let mut plaintext = [0u8; MAX_PAYLOAD_LEN];
        let decoded = decode_frame(&self.key, frame, &mut plaintext).ok()?;
        let header = decoded.header;
        if header.device_id != self.expected_device_id
            || header.key_epoch == 0
            || header.sequence == 0
            || self
                .highest_epoch
                .is_some_and(|highest| header.key_epoch < highest)
        {
            return None;
        }

        if self.highest_epoch != Some(header.key_epoch) {
            let mut next_window = ReplayWindow::default();
            if !next_window.would_accept(header.sequence) {
                return None;
            }
            next_window.commit(header.sequence).ok()?;
            self.replay_window = next_window;
            self.highest_epoch = Some(header.key_epoch);
        } else {
            if !self.replay_window.would_accept(header.sequence) {
                return None;
            }
            self.replay_window.commit(header.sequence).ok()?;
        }

        AuthenticatedFrame::new(
            header.device_id,
            header.key_epoch,
            header.sequence,
            Some(250),
        )
    }
}

struct SimulatedCentral {
    device_id: u64,
    key: [u8; 32],
    max_value_len: usize,
    next_frame_id: u32,
}

impl SimulatedCentral {
    fn new(device_id: u64, key: [u8; 32], max_value_len: usize) -> Self {
        Self {
            device_id,
            key,
            max_value_len,
            next_frame_id: 1,
        }
    }

    fn queue_authenticated_frame(
        &mut self,
        port: &mut SimulatedGattPort,
        sequence: u64,
    ) -> Result<Vec<Vec<u8>>, DemoError> {
        let frame = encode_protocol_frame(&self.key, self.device_id, 1, sequence);
        let frame_id = self.next_frame_id;
        self.next_frame_id = self.next_frame_id.wrapping_add(1).max(1);
        let fragments = fragment_frame(&frame, self.max_value_len, frame_id)?;
        for fragment in &fragments {
            port.queue_write(fragment.clone()).map_err(DemoError::Port)?;
        }
        Ok(fragments)
    }

    fn reassemble_notifications(&self, values: &[Vec<u8>]) -> Result<Vec<u8>, DemoError> {
        reassemble_fragments(values, self.max_value_len)
    }
}

fn host_ble_profile() -> HardwareProfile<'static> {
    HardwareProfile {
        schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
        profile_id: "host-ble-gatt-simulator-v1",
        board: ComponentIdentity {
            vendor: "Project test fixture",
            model: "Host simulated board",
            revision: None,
        },
        processor: ComponentIdentity {
            vendor: "Host",
            model: "Deterministic simulator",
            revision: None,
        },
        capabilities: CapabilitySet::EMPTY.with(PlatformCapability::BleRadio),
        devices: &[],
    }
}

fn encode_protocol_frame(
    key: &[u8; 32],
    device_id: u64,
    key_epoch: u32,
    sequence: u64,
) -> Vec<u8> {
    let header = FrameHeader {
        device_id,
        key_epoch,
        sequence,
        monotonic_timestamp_us: sequence * 1_000,
    };
    let mut output = [0u8; MAX_FRAME_LEN];
    let len = encode_frame(key, header, TEST_PAYLOAD, &mut output)
        .expect("fixed deterministic-CBOR fixture encodes");
    output[..len].to_vec()
}

fn fragment_frame(
    frame: &[u8],
    max_value_len: usize,
    frame_id: u32,
) -> Result<Vec<Vec<u8>>, DemoError> {
    if frame.is_empty()
        || frame.len() > MAX_FRAME_LEN
        || max_value_len <= FRAGMENT_HEADER_LEN
        || frame_id == 0
    {
        return Err(DemoError::MalformedFrame);
    }
    let payload_capacity = max_value_len - FRAGMENT_HEADER_LEN;
    let count = frame.len().div_ceil(payload_capacity);
    if count == 0 || count > u8::MAX as usize {
        return Err(DemoError::MalformedFrame);
    }
    let mut fragments = Vec::with_capacity(count);
    for index in 0..count {
        let start = index * payload_capacity;
        let end = core::cmp::min(start + payload_capacity, frame.len());
        let mut value = Vec::with_capacity(FRAGMENT_HEADER_LEN + end - start);
        value.extend_from_slice(&frame_id.to_be_bytes());
        value.push(index as u8);
        value.push(count as u8);
        value.extend_from_slice(&(frame.len() as u16).to_be_bytes());
        value.extend_from_slice(&frame[start..end]);
        fragments.push(value);
    }
    Ok(fragments)
}

fn reassemble_fragments(
    fragments: &[Vec<u8>],
    max_value_len: usize,
) -> Result<Vec<u8>, DemoError> {
    let first = fragments.first().ok_or(DemoError::MalformedFrame)?;
    if first.len() <= FRAGMENT_HEADER_LEN || first.len() > max_value_len {
        return Err(DemoError::MalformedFrame);
    }
    let frame_id = u32::from_be_bytes([first[0], first[1], first[2], first[3]]);
    let fragment_count = first[5] as usize;
    let total_len = u16::from_be_bytes([first[6], first[7]]) as usize;
    let payload_capacity = max_value_len - FRAGMENT_HEADER_LEN;
    if frame_id == 0
        || fragment_count == 0
        || fragment_count != fragments.len()
        || total_len == 0
        || total_len > MAX_FRAME_LEN
        || total_len.div_ceil(payload_capacity) != fragment_count
    {
        return Err(DemoError::MalformedFrame);
    }

    let mut output = vec![0u8; total_len];
    for (index, fragment) in fragments.iter().enumerate() {
        if fragment.len() <= FRAGMENT_HEADER_LEN || fragment.len() > max_value_len {
            return Err(DemoError::MalformedFrame);
        }
        let current_id =
            u32::from_be_bytes([fragment[0], fragment[1], fragment[2], fragment[3]]);
        let current_total =
            u16::from_be_bytes([fragment[6], fragment[7]]) as usize;
        if current_id != frame_id
            || fragment[4] as usize != index
            || fragment[5] as usize != fragment_count
            || current_total != total_len
        {
            return Err(DemoError::MalformedFrame);
        }
        let start = index * payload_capacity;
        let payload = &fragment[FRAGMENT_HEADER_LEN..];
        if start + payload.len() > total_len {
            return Err(DemoError::MalformedFrame);
        }
        output[start..start + payload.len()].copy_from_slice(payload);
    }
    Ok(output)
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct DemoReport {
    service_version: u16,
    version_read_public: bool,
    preauth_control_denied: bool,
    authenticated_peer_id: u64,
    telemetry_access_granted: bool,
    control_access_granted: bool,
    telemetry_fragment_count: usize,
    reconnect_fragment_count: usize,
    first_telemetry_verified: bool,
    second_telemetry_verified: bool,
    disconnect_report: DisconnectReport,
    reconnect_requires_auth: bool,
    reconnect_authenticated: bool,
}

#[derive(Debug)]
enum DemoError {
    Ble(BleError),
    Port(PortError),
    Access(GattAccessError),
    MalformedFrame,
    ProtocolAuthentication,
    MissingFrame,
    UnexpectedState,
}

impl fmt::Display for DemoError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "BLE peripheral example failed: {self:?}")
    }
}

impl Error for DemoError {}

fn map_ble_transport_error(error: BleTransportError<PortError>) -> DemoError {
    match error {
        BleTransportError::Adapter(error) => DemoError::Ble(error),
        BleTransportError::Port(error) => DemoError::Port(error),
    }
}

fn pump_all_rx(
    adapter: &mut BleAdapter<4>,
    port: &mut SimulatedGattPort,
    fragments: &[Vec<u8>],
    start_time_us: u64,
    authenticator: &mut ProtocolAuthenticator,
) -> Result<(), DemoError> {
    for (index, fragment) in fragments.iter().enumerate() {
        port.queue_write(fragment.clone()).map_err(DemoError::Port)?;
        adapter
            .pump_rx(
                port,
                start_time_us + index as u64 * 10,
                authenticator,
            )
            .map_err(map_ble_transport_error)?;
    }
    Ok(())
}

fn pump_all_tx(
    adapter: &mut BleAdapter<4>,
    port: &mut SimulatedGattPort,
) -> Result<usize, DemoError> {
    let mut sent = 0;
    while adapter.tx_queue_len() > 0 {
        match adapter
            .pump_tx(port)
            .map_err(map_ble_transport_error)?
        {
            PumpStatus::Progress => sent += 1,
            PumpStatus::Idle | PumpStatus::Backpressure => {
                return Err(DemoError::UnexpectedState);
            }
        }
    }
    Ok(sent)
}

fn verify_device_frame(frame: &[u8], expected_sequence: u64) -> Result<bool, DemoError> {
    let mut plaintext = [0u8; MAX_PAYLOAD_LEN];
    let decoded = decode_frame(&DEVICE_KEY, frame, &mut plaintext)
        .map_err(|_| DemoError::ProtocolAuthentication)?;
    Ok(decoded.header.device_id == DEVICE_ID
        && decoded.header.key_epoch == 1
        && decoded.header.sequence == expected_sequence
        && decoded.message_type == 1)
}

fn run_demo() -> Result<DemoReport, DemoError> {
    let service = GattServiceDescriptor::test_v1();
    let profile = host_ble_profile();
    let config = BleConfig::new(GATT_VALUE_LEN, REASSEMBLY_TIMEOUT_US, CENTRAL_DEVICE_ID)
        .map_err(DemoError::Ble)?;
    let mut adapter = BleAdapter::<4>::new(&profile, config).map_err(DemoError::Ble)?;
    let mut port = SimulatedGattPort::new(GATT_VALUE_LEN);
    let mut central = SimulatedCentral::new(CENTRAL_DEVICE_ID, CENTRAL_KEY, GATT_VALUE_LEN);
    let mut authenticator = ProtocolAuthenticator::new(CENTRAL_KEY, CENTRAL_DEVICE_ID);

    port.set_connected(true);
    adapter.on_connected().map_err(DemoError::Ble)?;
    let version_read_public = service
        .authorize(
            GattCharacteristicId::Version,
            GattOperation::Read,
            adapter.state(),
            None,
        )
        .is_ok();
    let preauth_control_denied = service
        .authorize(
            GattCharacteristicId::Control,
            GattOperation::Write,
            adapter.state(),
            None,
        )
        .is_err();

    let first_auth_fragments = central.queue_authenticated_frame(&mut port, 1)?;
    pump_all_rx(
        &mut adapter,
        &mut port,
        &first_auth_fragments,
        100,
        &mut authenticator,
    )?;
    let mut authenticated_buffer = [0u8; MAX_FRAME_LEN];
    let authenticated = adapter
        .dequeue_rx(&mut authenticated_buffer)
        .map_err(DemoError::Ble)?
        .ok_or(DemoError::MissingFrame)?;
    let authenticated_peer_id = authenticated.authenticated.device_id;
    let telemetry_access_granted = service
        .authorize(
            GattCharacteristicId::Telemetry,
            GattOperation::Notify,
            adapter.state(),
            Some(authenticated_peer_id),
        )
        .is_ok();
    let control_access_granted = service
        .authorize(
            GattCharacteristicId::Control,
            GattOperation::Write,
            adapter.state(),
            Some(authenticated_peer_id),
        )
        .is_ok();

    let first_telemetry = encode_protocol_frame(&DEVICE_KEY, DEVICE_ID, 1, 1);
    adapter
        .enqueue_tx(&first_telemetry)
        .map_err(DemoError::Ble)?;
    let telemetry_fragment_count = pump_all_tx(&mut adapter, &mut port)?;
    let first_notifications = port.take_notifications();
    let first_reassembled = central.reassemble_notifications(&first_notifications)?;
    let first_telemetry_verified = verify_device_frame(&first_reassembled, 1)?;

    let second_auth_fragments = {
        let frame = encode_protocol_frame(&CENTRAL_KEY, CENTRAL_DEVICE_ID, 1, 2);
        fragment_frame(&frame, GATT_VALUE_LEN, 200)?
    };
    port.queue_write(second_auth_fragments[0].clone())
        .map_err(DemoError::Port)?;
    adapter
        .pump_rx(&mut port, 1_000, &mut authenticator)
        .map_err(map_ble_transport_error)?;
    let disconnect_report = adapter.on_disconnected();
    port.set_connected(false);

    port.set_connected(true);
    adapter.on_connected().map_err(DemoError::Ble)?;
    let reconnect_requires_auth = matches!(
        adapter.enqueue_tx(&first_telemetry),
        Err(BleError::NotAuthenticated)
    );
    pump_all_rx(
        &mut adapter,
        &mut port,
        &second_auth_fragments,
        1_100,
        &mut authenticator,
    )?;
    let mut reconnected_buffer = [0u8; MAX_FRAME_LEN];
    let reauthenticated = adapter
        .dequeue_rx(&mut reconnected_buffer)
        .map_err(DemoError::Ble)?
        .ok_or(DemoError::MissingFrame)?;
    let reconnect_authenticated = adapter.state() == LinkState::ConnectedAuthenticated
        && reauthenticated.authenticated.device_id == CENTRAL_DEVICE_ID
        && reauthenticated.authenticated.sequence == 2;

    let second_telemetry = encode_protocol_frame(&DEVICE_KEY, DEVICE_ID, 1, 2);
    adapter
        .enqueue_tx(&second_telemetry)
        .map_err(DemoError::Ble)?;
    let reconnect_fragment_count = pump_all_tx(&mut adapter, &mut port)?;
    let second_notifications = port.take_notifications();
    let second_reassembled = central.reassemble_notifications(&second_notifications)?;
    let second_telemetry_verified = verify_device_frame(&second_reassembled, 2)?;

    Ok(DemoReport {
        service_version: service.version,
        version_read_public,
        preauth_control_denied,
        authenticated_peer_id,
        telemetry_access_granted,
        control_access_granted,
        telemetry_fragment_count,
        reconnect_fragment_count,
        first_telemetry_verified,
        second_telemetry_verified,
        disconnect_report,
        reconnect_requires_auth,
        reconnect_authenticated,
    })
}

fn main() -> Result<(), DemoError> {
    let report = run_demo()?;
    println!("service_version={}", report.service_version);
    println!("service_uuid_namespace=TEST_ONLY");
    println!("version_read_public={}", report.version_read_public);
    println!("preauth_control=denied:{}", report.preauth_control_denied);
    println!("authenticated_peer_id={}", report.authenticated_peer_id);
    println!("telemetry_access_granted={}", report.telemetry_access_granted);
    println!("control_access_granted={}", report.control_access_granted);
    println!("telemetry_fragments={}", report.telemetry_fragment_count);
    println!("first_telemetry_verified={}", report.first_telemetry_verified);
    println!(
        "disconnect_partial_dropped={}",
        report.disconnect_report.dropped_partial_frame
    );
    println!("reconnect_requires_auth={}", report.reconnect_requires_auth);
    println!("reconnect_authenticated={}", report.reconnect_authenticated);
    println!("reconnect_fragments={}", report.reconnect_fragment_count);
    println!("second_telemetry_verified={}", report.second_telemetry_verified);
    println!("physical_ble=UNVERIFIED");
    println!("rf_range=UNVERIFIED");
    println!("evidence_scope=SOFTWARE_SIMULATION_ONLY");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_ble_example_exposes_versioned_telemetry_service() {
        let service = GattServiceDescriptor::test_v1();
        assert_eq!(service.version, 1);
        assert_ne!(service.uuid, service.version_characteristic.uuid);
        assert_ne!(service.uuid, service.telemetry_characteristic.uuid);
        assert_ne!(service.uuid, service.control_characteristic.uuid);
        assert_ne!(
            service.version_characteristic.uuid,
            service.telemetry_characteristic.uuid
        );
        assert_ne!(
            service.version_characteristic.uuid,
            service.control_characteristic.uuid
        );
        assert_ne!(
            service.telemetry_characteristic.uuid,
            service.control_characteristic.uuid
        );
        assert_eq!(
            service.version_characteristic.access,
            AccessPolicy::PublicRead
        );
        assert_eq!(
            service.telemetry_characteristic.access,
            AccessPolicy::AuthenticatedPeer
        );
        assert_eq!(
            service.control_characteristic.access,
            AccessPolicy::AuthenticatedPeer
        );
    }

    #[test]
    fn test_ble_gatt_access_is_scoped_and_authenticated() {
        let service = GattServiceDescriptor::test_v1();
        assert_eq!(
            service.authorize(
                GattCharacteristicId::Version,
                GattOperation::Read,
                LinkState::Disconnected,
                None
            ),
            Ok(())
        );
        assert_eq!(
            service.authorize(
                GattCharacteristicId::Telemetry,
                GattOperation::Notify,
                LinkState::ConnectedUnauthenticated,
                None
            ),
            Err(GattAccessError::AuthenticationRequired)
        );
        assert_eq!(
            service.authorize(
                GattCharacteristicId::Control,
                GattOperation::Write,
                LinkState::ConnectedUnauthenticated,
                None
            ),
            Err(GattAccessError::AuthenticationRequired)
        );
        assert_eq!(
            service.authorize(
                GattCharacteristicId::Telemetry,
                GattOperation::Write,
                LinkState::ConnectedAuthenticated,
                Some(CENTRAL_DEVICE_ID)
            ),
            Err(GattAccessError::OperationNotAllowed)
        );
        assert_eq!(
            service.authorize(
                GattCharacteristicId::Telemetry,
                GattOperation::Notify,
                LinkState::ConnectedAuthenticated,
                Some(CENTRAL_DEVICE_ID)
            ),
            Ok(())
        );
        assert_eq!(
            service.authorize(
                GattCharacteristicId::Control,
                GattOperation::Write,
                LinkState::ConnectedAuthenticated,
                Some(CENTRAL_DEVICE_ID)
            ),
            Ok(())
        );
        assert_eq!(
            service.authorize(
                GattCharacteristicId::Control,
                GattOperation::Write,
                LinkState::ConnectedAuthenticated,
                Some(CENTRAL_DEVICE_ID + 1)
            ),
            Err(GattAccessError::AuthenticationRequired)
        );
    }

    #[test]
    fn test_ble_example_runs_against_simulated_central_without_radio() {
        let first = run_demo().expect("simulated central completes");
        let second = run_demo().expect("deterministic replay completes");
        assert_eq!(first, second);
        assert_eq!(first.service_version, 1);
        assert_eq!(first.authenticated_peer_id, CENTRAL_DEVICE_ID);
        assert!(first.version_read_public);
        assert!(first.preauth_control_denied);
        assert!(first.telemetry_access_granted);
        assert!(first.control_access_granted);
        assert!(first.first_telemetry_verified);
        assert!(first.second_telemetry_verified);
    }

    #[test]
    fn test_disconnect_reconnect_and_fragmentation_are_tested() {
        let report = run_demo().expect("disconnect/reconnect scenario completes");
        assert!(report.telemetry_fragment_count > 1);
        assert!(report.reconnect_fragment_count > 1);
        assert!(report.disconnect_report.dropped_partial_frame);
        assert!(report.reconnect_requires_auth);
        assert!(report.reconnect_authenticated);
    }

    #[test]
    fn authenticator_rejects_replay_wrong_key_and_wrong_identity() {
        let mut authenticator =
            ProtocolAuthenticator::new(CENTRAL_KEY, CENTRAL_DEVICE_ID);
        let valid = encode_protocol_frame(&CENTRAL_KEY, CENTRAL_DEVICE_ID, 1, 1);
        assert!(authenticator.authenticate(&valid).is_some());
        assert!(authenticator.authenticate(&valid).is_none());

        let wrong_key = [0x33; 32];
        let unauthenticated =
            encode_protocol_frame(&wrong_key, CENTRAL_DEVICE_ID, 1, 2);
        assert!(authenticator.authenticate(&unauthenticated).is_none());

        let wrong_device =
            encode_protocol_frame(&CENTRAL_KEY, CENTRAL_DEVICE_ID + 1, 1, 2);
        assert!(authenticator.authenticate(&wrong_device).is_none());
    }
}
