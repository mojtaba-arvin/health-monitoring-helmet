use super::*;
use helmet_hal::platform::{
    CapabilitySet, ComponentIdentity, HardwareProfile, PlatformCapability,
    HARDWARE_PROFILE_SCHEMA_VERSION,
};
use helmet_proto::{
    decode_frame, encode_frame, FrameHeader, MAX_FRAME_LEN as PROTOCOL_MAX_FRAME_LEN,
    MAX_PAYLOAD_LEN,
};
use std::vec::Vec;

const KEY: [u8; 32] = [0x5a; 32];
const DEVICE_ID: u64 = 7;

fn profile(with_ble: bool) -> HardwareProfile<'static> {
    HardwareProfile {
        schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
        profile_id: if with_ble {
            "test-ble-profile"
        } else {
            "test-no-ble-profile"
        },
        board: ComponentIdentity {
            vendor: "Test",
            model: "Synthetic carrier",
            revision: None,
        },
        processor: ComponentIdentity {
            vendor: "Test",
            model: "Synthetic MCU",
            revision: None,
        },
        capabilities: if with_ble {
            CapabilitySet::EMPTY.with(PlatformCapability::BleRadio)
        } else {
            CapabilitySet::EMPTY
        },
        devices: &[],
    }
}

fn config() -> BleConfig {
    BleConfig::new(24, 1_000, DEVICE_ID).expect("valid test config")
}

fn make_frame(device_id: u64, epoch: u32, sequence: u64) -> Vec<u8> {
    let payload = [0xa2, 0x00, 0x01, 0x01, 0xa0];
    let mut output = [0u8; PROTOCOL_MAX_FRAME_LEN];
    let len = encode_frame(
        &KEY,
        FrameHeader {
            device_id,
            key_epoch: epoch,
            sequence,
            monotonic_timestamp_us: sequence * 100,
        },
        &payload,
        &mut output,
    )
    .expect("encode valid test frame");
    output[..len].to_vec()
}

fn fragment_frame(frame: &[u8], value_len: usize, frame_id: u32) -> Vec<Vec<u8>> {
    let capacity = value_len - FRAGMENT_HEADER_LEN;
    let count = frame.len().div_ceil(capacity);
    let mut fragments = Vec::new();
    for index in 0..count {
        let start = index * capacity;
        let end = core::cmp::min(start + capacity, frame.len());
        let mut value = Vec::new();
        value.extend_from_slice(&frame_id.to_be_bytes());
        value.push(index as u8);
        value.push(count as u8);
        value.extend_from_slice(&(frame.len() as u16).to_be_bytes());
        value.extend_from_slice(&frame[start..end]);
        fragments.push(value);
    }
    fragments
}

struct TestAuthenticator;

impl FrameAuthenticator for TestAuthenticator {
    fn authenticate(&mut self, frame: &[u8]) -> Option<AuthenticatedFrame> {
        let mut plaintext = [0u8; MAX_PAYLOAD_LEN];
        let decoded = decode_frame(&KEY, frame, &mut plaintext).ok()?;
        AuthenticatedFrame::new(
            decoded.header.device_id,
            decoded.header.key_epoch,
            decoded.header.sequence,
            Some(250),
        )
    }
}

#[test]
fn ble_transport_fragmentation_and_reconnect() {
    let mut adapter = BleAdapter::<2>::new(&profile(true), config()).expect("BLE profile accepted");
    adapter.on_connected().expect("connect");
    let frame = make_frame(DEVICE_ID, 1, 1);
    let fragments = fragment_frame(&frame, config().max_gatt_value_len(), 11);
    assert!(fragments.len() > 1);
    let mut auth = TestAuthenticator;
    assert_eq!(
        adapter.receive_fragment(100, &fragments[0], &mut auth),
        Ok(ReceiveStatus::FragmentAccepted)
    );
    let dropped = adapter.on_disconnected();
    assert!(dropped.dropped_partial_frame);
    assert_eq!(adapter.state(), LinkState::Disconnected);
    adapter.on_connected().expect("reconnect");
    for (index, fragment) in fragments.iter().enumerate() {
        let status = adapter
            .receive_fragment(200 + index as u64, fragment, &mut auth)
            .expect("fragment accepted");
        if index + 1 == fragments.len() {
            assert!(matches!(status, ReceiveStatus::FrameAccepted { .. }));
        }
    }
    assert_eq!(adapter.state(), LinkState::ConnectedAuthenticated);
    let mut output = [0u8; MAX_FRAME_LEN];
    let received = adapter
        .dequeue_rx(&mut output)
        .expect("dequeue")
        .expect("frame");
    assert_eq!(received.authenticated.sequence, 1);
    assert_eq!(received.authenticated.clock_uncertainty_us, Some(250));
    assert_eq!(&output[..received.len], frame.as_slice());

    let outbound = make_frame(DEVICE_ID, 1, 2);
    adapter.enqueue_tx(&outbound).expect("queue outbound");
    let mut value = [0u8; MAX_GATT_VALUE_LEN];
    let mut sent = 0;
    loop {
        let token = adapter
            .encode_next_tx_fragment(&mut value)
            .expect("encode fragment")
            .expect("pending fragment");
        assert!(token.value_len() <= config().max_gatt_value_len());
        sent += 1;
        let done = adapter.commit_tx_fragment(token).expect("commit");
        if done {
            break;
        }
    }
    assert!(sent > 1);
    assert_eq!(adapter.tx_queue_len(), 0);
    let _ = adapter.on_disconnected();
    assert_eq!(adapter.state(), LinkState::Disconnected);
    adapter.on_connected().expect("reconnect");
    assert_eq!(
        adapter.enqueue_tx(&outbound),
        Err(BleError::NotAuthenticated)
    );
}

#[test]
fn ble_profile_is_optional_and_authenticated() {
    assert_eq!(
        BleAdapter::<2>::new(&profile(false), config()).err(),
        Some(BleError::ProfileNotSupported)
    );
    let mut adapter = BleAdapter::<2>::new(&profile(true), config()).expect("BLE profile accepted");
    adapter.on_connected().expect("connect");
    let unauthenticated = fragment_frame(b"not-an-authenticated-protocol-frame", 24, 12);
    let mut auth = TestAuthenticator;
    let mut result = Ok(ReceiveStatus::FragmentAccepted);
    for fragment in &unauthenticated {
        result = adapter.receive_fragment(10, fragment, &mut auth);
    }
    assert_eq!(result, Err(BleError::AuthenticationFailed));
    assert_eq!(adapter.state(), LinkState::ConnectedUnauthenticated);

    let valid = make_frame(DEVICE_ID, 1, 1);
    for (index, fragment) in fragment_frame(&valid, 24, 13).iter().enumerate() {
        adapter
            .receive_fragment(20 + index as u64, fragment, &mut auth)
            .expect("authenticated frame");
    }
    assert_eq!(adapter.state(), LinkState::ConnectedAuthenticated);
}

#[test]
fn receive_queue_backpressure_retains_completed_authenticated_frame() {
    let mut adapter = BleAdapter::<1>::new(&profile(true), config()).expect("profile");
    adapter.on_connected().expect("connect");
    let mut auth = TestAuthenticator;
    for sequence in [1, 2] {
        let frame = make_frame(DEVICE_ID, 1, sequence);
        let fragments = fragment_frame(&frame, 24, sequence as u32 + 20);
        for (index, fragment) in fragments.iter().enumerate() {
            let status =
                adapter.receive_fragment(sequence * 100 + index as u64, fragment, &mut auth);
            if sequence == 2 && index + 1 == fragments.len() {
                assert!(matches!(
                    status,
                    Ok(ReceiveStatus::FrameAcceptedBackpressure { .. })
                ));
            } else {
                status.expect("fragment");
            }
        }
    }
    assert_eq!(adapter.rx_queue_len(), 1);
    let mut output = [0u8; MAX_FRAME_LEN];
    assert_eq!(
        adapter
            .dequeue_rx(&mut output)
            .expect("first dequeue")
            .unwrap()
            .authenticated
            .sequence,
        1
    );
    assert_eq!(adapter.rx_queue_len(), 1);
    assert_eq!(
        adapter
            .dequeue_rx(&mut output)
            .expect("second dequeue")
            .unwrap()
            .authenticated
            .sequence,
        2
    );
}

#[test]
fn authenticated_sequence_gaps_are_reported_and_replays_rejected() {
    let mut adapter = BleAdapter::<2>::new(&profile(true), config()).expect("profile");
    adapter.on_connected().expect("connect");
    let mut auth = TestAuthenticator;
    for sequence in [1, 3] {
        let frame = make_frame(DEVICE_ID, 1, sequence);
        let fragments = fragment_frame(&frame, 24, sequence as u32 + 40);
        let mut last = ReceiveStatus::FragmentAccepted;
        for (index, fragment) in fragments.iter().enumerate() {
            last = adapter
                .receive_fragment(sequence * 100 + index as u64, fragment, &mut auth)
                .expect("valid frame");
        }
        if sequence == 3 {
            assert_eq!(
                last,
                ReceiveStatus::FrameAccepted {
                    frame_id: 43,
                    missing_sequences: 1,
                }
            );
        }
    }
    let replay = make_frame(DEVICE_ID, 1, 2);
    let fragments = fragment_frame(&replay, 24, 44);
    let mut result = Ok(ReceiveStatus::FragmentAccepted);
    for (index, fragment) in fragments.iter().enumerate() {
        result = adapter.receive_fragment(500 + index as u64, fragment, &mut auth);
    }
    assert_eq!(result, Err(BleError::ReplayRejected));
}

#[test]
fn wrong_authenticated_device_is_rejected() {
    let mut adapter = BleAdapter::<1>::new(&profile(true), config()).expect("profile");
    adapter.on_connected().expect("connect");
    let frame = make_frame(DEVICE_ID + 1, 1, 1);
    let fragments = fragment_frame(&frame, 24, 51);
    let mut auth = TestAuthenticator;
    let mut result = Ok(ReceiveStatus::FragmentAccepted);
    for (index, fragment) in fragments.iter().enumerate() {
        result = adapter.receive_fragment(10 + index as u64, fragment, &mut auth);
    }
    assert_eq!(result, Err(BleError::WrongDevice));
}

#[test]
fn power_suspension_blocks_queue_and_resume_keeps_authenticated_link() {
    let mut adapter = BleAdapter::<1>::new(&profile(true), config()).expect("profile");
    adapter.on_connected().expect("connect");
    let frame = make_frame(DEVICE_ID, 1, 1);
    let fragments = fragment_frame(&frame, 24, 60);
    let mut auth = TestAuthenticator;
    for (index, fragment) in fragments.iter().enumerate() {
        adapter
            .receive_fragment(10 + index as u64, fragment, &mut auth)
            .expect("auth");
    }
    let outbound = make_frame(DEVICE_ID, 1, 2);
    let _ = adapter.set_power_state(PowerState::Suspended);
    assert_eq!(adapter.enqueue_tx(&outbound), Err(BleError::PowerSuspended));
    let _ = adapter.set_power_state(PowerState::Available);
    assert!(adapter.enqueue_tx(&outbound).is_ok());
    let report = adapter
        .set_power_state(PowerState::Fault)
        .expect("fault report");
    assert_eq!(report.dropped_tx_frames, 1);
    assert_eq!(adapter.state(), LinkState::Disconnected);
}

struct TestPort {
    connected: bool,
    fail_send: bool,
    last_sent: Option<Vec<u8>>,
}

impl BleGattPort for TestPort {
    type Error = ();

    fn is_connected(&self) -> bool {
        self.connected
    }

    fn send_notification(&mut self, value: &[u8]) -> Result<(), Self::Error> {
        if self.fail_send {
            return Err(());
        }
        self.last_sent = Some(value.to_vec());
        Ok(())
    }

    fn receive_notification(&mut self, _output: &mut [u8]) -> Result<Option<usize>, Self::Error> {
        Ok(None)
    }
}

#[test]
fn tx_fragment_is_not_committed_when_gatt_send_fails() {
    let mut adapter = BleAdapter::<1>::new(&profile(true), config()).expect("profile");
    adapter.on_connected().expect("connect");
    let frame = make_frame(DEVICE_ID, 1, 1);
    let fragments = fragment_frame(&frame, 24, 70);
    let mut auth = TestAuthenticator;
    for (index, fragment) in fragments.iter().enumerate() {
        adapter
            .receive_fragment(10 + index as u64, fragment, &mut auth)
            .expect("auth");
    }
    let outbound = make_frame(DEVICE_ID, 1, 2);
    adapter.enqueue_tx(&outbound).expect("queue");
    let mut port = TestPort {
        connected: true,
        fail_send: true,
        last_sent: None,
    };
    assert_eq!(adapter.pump_tx(&mut port), Err(BleTransportError::Port(())));
    assert_eq!(adapter.tx_queue_len(), 1);
    port.fail_send = false;
    assert_eq!(adapter.pump_tx(&mut port), Ok(PumpStatus::Progress));
    assert_eq!(adapter.tx_queue_len(), 1);
    assert!(port.last_sent.is_some());
}

#[test]
fn reassembly_timeout_and_clock_regression_are_explicit() {
    let mut adapter = BleAdapter::<1>::new(&profile(true), config()).expect("profile");
    adapter.on_connected().expect("connect");
    let frame = make_frame(DEVICE_ID, 1, 1);
    let fragments = fragment_frame(&frame, 24, 80);
    let mut auth = TestAuthenticator;
    adapter
        .receive_fragment(100, &fragments[0], &mut auth)
        .expect("first fragment");
    assert_eq!(
        adapter.receive_fragment(1_100, &fragments[1], &mut auth),
        Err(BleError::ReassemblyTimeout)
    );
    assert_eq!(
        adapter.receive_fragment(1_099, &fragments[0], &mut auth),
        Err(BleError::ClockRegression)
    );
}

#[test]
fn key_epoch_rollback_is_rejected_after_reconnect() {
    let mut adapter = BleAdapter::<1>::new(&profile(true), config()).expect("profile");
    adapter.on_connected().expect("connect");
    let mut auth = TestAuthenticator;
    let newer = make_frame(DEVICE_ID, 2, 1);
    for (index, fragment) in fragment_frame(&newer, 24, 90).iter().enumerate() {
        adapter
            .receive_fragment(10 + index as u64, fragment, &mut auth)
            .expect("new epoch");
    }
    let mut output = [0u8; MAX_FRAME_LEN];
    adapter
        .dequeue_rx(&mut output)
        .expect("dequeue")
        .expect("frame");
    let _ = adapter.on_disconnected();
    adapter.on_connected().expect("reconnect");
    let older = make_frame(DEVICE_ID, 1, 100);
    let mut result = Ok(ReceiveStatus::FragmentAccepted);
    for (index, fragment) in fragment_frame(&older, 24, 91).iter().enumerate() {
        result = adapter.receive_fragment(100 + index as u64, fragment, &mut auth);
    }
    assert_eq!(result, Err(BleError::ReplayRejected));
}

#[test]
fn transmit_queue_capacity_is_explicit_backpressure() {
    let mut adapter = BleAdapter::<1>::new(&profile(true), config()).expect("profile");
    adapter.on_connected().expect("connect");
    let inbound = make_frame(DEVICE_ID, 1, 1);
    let mut auth = TestAuthenticator;
    for (index, fragment) in fragment_frame(&inbound, 24, 100).iter().enumerate() {
        adapter
            .receive_fragment(10 + index as u64, fragment, &mut auth)
            .expect("authenticate peer");
    }
    let first = make_frame(DEVICE_ID, 1, 2);
    let second = make_frame(DEVICE_ID, 1, 3);
    adapter.enqueue_tx(&first).expect("first queued");
    assert_eq!(adapter.enqueue_tx(&second), Err(BleError::Backpressure));
}

#[test]
fn deterministic_fragment_mutation_corpus_is_fail_closed() {
    let frame = make_frame(DEVICE_ID, 1, 1);
    let valid = fragment_frame(&frame, 24, 110);
    let first = &valid[0];
    let mut mutations = Vec::new();

    let mut value = first.clone();
    value[..4].fill(0);
    mutations.push(value);

    let mut value = first.clone();
    value[4] = 1;
    mutations.push(value);

    let mut value = first.clone();
    value[5] = 0;
    mutations.push(value);

    let mut value = first.clone();
    value[6..8].fill(0);
    mutations.push(value);

    let mut value = first.clone();
    value[6..8].copy_from_slice(&((MAX_FRAME_LEN + 1) as u16).to_be_bytes());
    mutations.push(value);

    let mut value = first.clone();
    value.pop();
    mutations.push(value);

    let mut value = first.clone();
    value.push(0);
    mutations.push(value);

    let mut value = first.clone();
    value[5] = 1;
    mutations.push(value);

    let mut value = first.clone();
    value[4] = u8::MAX;
    value[5] = u8::MAX;
    mutations.push(value);

    for (index, mutation) in mutations.iter().enumerate() {
        let mut adapter = BleAdapter::<1>::new(&profile(true), config()).expect("profile");
        adapter.on_connected().expect("connect");
        let mut auth = TestAuthenticator;
        assert!(
            adapter.receive_fragment(10, mutation, &mut auth).is_err(),
            "mutation {index} must be rejected"
        );
        assert_eq!(adapter.state(), LinkState::ConnectedUnauthenticated);
    }

    let mut adapter = BleAdapter::<1>::new(&profile(true), config()).expect("profile");
    adapter.on_connected().expect("connect");
    let mut auth = TestAuthenticator;
    assert_eq!(
        adapter.receive_fragment(10, &valid[1], &mut auth),
        Err(BleError::FragmentOutOfOrder)
    );
    assert_eq!(
        adapter.receive_fragment(11, &valid[0], &mut auth),
        Ok(ReceiveStatus::FragmentAccepted)
    );
    assert_eq!(
        adapter.receive_fragment(12, &valid[0], &mut auth),
        Err(BleError::FragmentOutOfOrder)
    );
}
