#![no_std]
//! Optional, bounded BLE GATT transport framing for the hardware-neutral protocol.
//!
//! This crate contains no BLE stack, radio driver, key store, or physical board
//! binding. A profile must explicitly expose BLE capability; a BSP supplies a
//! BleGattPort, and the application supplies a FrameAuthenticator that verifies
//! the complete ADR 0008 frame before it is accepted.

use core::cmp::min;
use helmet_hal::platform::{
    validate_profile, CapabilitySet, HardwareProfile, PlatformCapability, ProfileRequirements,
};
use helmet_proto::MAX_FRAME_LEN;

/// Fragment header length in bytes: frame ID, index, count, and total frame length.
pub const FRAGMENT_HEADER_LEN: usize = 8;
/// Largest accepted GATT characteristic value, including the fragment header.
pub const MAX_GATT_VALUE_LEN: usize = MAX_FRAME_LEN + FRAGMENT_HEADER_LEN;
const MIN_GATT_VALUE_LEN: usize = FRAGMENT_HEADER_LEN + 3;

/// Caller-supplied BLE transport parameters from the negotiated profile/stack.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct BleConfig {
    max_gatt_value_len: usize,
    reassembly_timeout_us: u64,
    expected_device_id: u64,
}

impl BleConfig {
    /// Construct a configuration from the negotiated GATT value limit.
    ///
    /// No MTU, timeout, device identity, or queue capacity is assumed. The
    /// configured value length must leave at least three bytes for fragment
    /// payload so every maximum-sized protocol frame fits the 8-bit fragment
    /// count. The device ID is an authenticated protocol identity, not a BLE
    /// address.
    pub const fn new(
        max_gatt_value_len: usize,
        reassembly_timeout_us: u64,
        expected_device_id: u64,
    ) -> Result<Self, BleError> {
        if max_gatt_value_len < MIN_GATT_VALUE_LEN
            || max_gatt_value_len > MAX_GATT_VALUE_LEN
            || reassembly_timeout_us == 0
            || expected_device_id == 0
        {
            return Err(BleError::InvalidConfig);
        }
        Ok(Self {
            max_gatt_value_len,
            reassembly_timeout_us,
            expected_device_id,
        })
    }

    /// Maximum complete GATT characteristic value accepted by this adapter.
    pub const fn max_gatt_value_len(self) -> usize {
        self.max_gatt_value_len
    }
}

/// Fail-closed BLE adapter errors.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BleError {
    /// The selected profile does not declare a BLE radio capability.
    ProfileNotSupported,
    /// The supplied hardware profile is invalid.
    InvalidProfile,
    /// MTU, timeout, or authenticated device identity is invalid.
    InvalidConfig,
    /// A zero-capacity compile-time queue was requested.
    InvalidCapacity,
    /// The link is disconnected.
    NotConnected,
    /// The peer has not completed application-frame authentication.
    NotAuthenticated,
    /// The selected power state suspends transport operations.
    PowerSuspended,
    /// The selected power state is faulted.
    PowerFault,
    /// A frame is empty or exceeds the protocol's maximum frame size.
    FrameTooLarge,
    /// A bounded queue is full or a completed frame is awaiting queue space.
    Backpressure,
    /// A fragment header, length, count, or payload is malformed.
    MalformedFragment,
    /// A fragment is missing, duplicated, reordered, or belongs to another frame.
    FragmentOutOfOrder,
    /// The injected monotonic time exceeded the reassembly deadline.
    ReassemblyTimeout,
    /// The injected monotonic clock moved backwards.
    ClockRegression,
    /// The application authenticator rejected the complete protocol frame.
    AuthenticationFailed,
    /// The authenticated protocol identity does not match the selected profile.
    WrongDevice,
    /// The authenticated key epoch or sequence was replayed or rolled back.
    ReplayRejected,
    /// The caller's output buffer cannot hold the next complete frame.
    OutputBufferTooSmall,
    /// A transmit fragment token is stale or does not match the queue head.
    InvalidTransmitToken,
    /// A GATT port reported a length larger than the provided receive buffer.
    PortBufferTooSmall,
}

/// Authenticated protocol identity returned only after application verification.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AuthenticatedFrame {
    /// Stable authenticated device identity from the protocol header.
    pub device_id: u64,
    /// Authenticated key epoch.
    pub key_epoch: u32,
    /// Authenticated per-epoch sequence number.
    pub sequence: u64,
    /// Caller-derived source-clock uncertainty in microseconds; None means unknown.
    pub clock_uncertainty_us: Option<u64>,
}

impl AuthenticatedFrame {
    /// Construct non-zero authenticated metadata after successful frame verification.
    pub const fn new(
        device_id: u64,
        key_epoch: u32,
        sequence: u64,
        clock_uncertainty_us: Option<u64>,
    ) -> Option<Self> {
        if device_id == 0 || key_epoch == 0 || sequence == 0 {
            None
        } else {
            Some(Self {
                device_id,
                key_epoch,
                sequence,
                clock_uncertainty_us,
            })
        }
    }
}

/// Application-owned authentication hook for complete ADR 0008 protocol frames.
///
/// Implementations MUST verify the protocol AEAD tag, key epoch, replay state,
/// and stable device identity before returning metadata. BLE pairing alone is
/// not application authorization. This adapter never receives or stores keys.
pub trait FrameAuthenticator {
    /// Authenticate one complete protocol frame; return None on any failure.
    fn authenticate(&mut self, frame: &[u8]) -> Option<AuthenticatedFrame>;
}

/// Hardware/BSP-provided GATT notification interface.
///
/// The negotiated GATT characteristic value limit is supplied by BleConfig.
pub trait BleGattPort {
    /// Adapter-specific controller/host error.
    type Error;

    /// Whether the underlying BLE connection is currently established.
    fn is_connected(&self) -> bool;

    /// Send one complete GATT characteristic value/notification.
    fn send_notification(&mut self, value: &[u8]) -> Result<(), Self::Error>;

    /// Receive one complete GATT characteristic value; None means no data.
    fn receive_notification(
        &mut self,
        output: &mut [u8],
    ) -> Result<Option<usize>, Self::Error>;
}

/// Error separating adapter policy failures from BSP/stack failures.
#[derive(Debug, Eq, PartialEq)]
pub enum BleTransportError<E> {
    /// The adapter rejected the operation.
    Adapter(BleError),
    /// The underlying GATT port failed.
    Port(E),
}

/// BLE connection and application-authentication state.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LinkState {
    /// No active BLE connection.
    Disconnected,
    /// BLE connection exists, but no authenticated application frame was accepted.
    ConnectedUnauthenticated,
    /// At least one application frame authenticated the expected device.
    ConnectedAuthenticated,
}

/// Caller-supplied power availability for this optional transport.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PowerState {
    /// Transport operations may proceed.
    Available,
    /// Transport is temporarily suspended; queued frames are retained.
    Suspended,
    /// A power fault disables the link and drops queued/partial frames.
    Fault,
}

/// Result of pumping one GATT value.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PumpStatus {
    /// No value was available to send or receive.
    Idle,
    /// One fragment was sent or received.
    Progress,
    /// A complete received frame is waiting for bounded queue space.
    Backpressure,
}

/// Result of accepting one incoming fragment.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReceiveStatus {
    /// A partial frame fragment was accepted.
    FragmentAccepted,
    /// A complete authenticated frame entered the receive queue.
    FrameAccepted {
        /// Sender-generated frame identifier.
        frame_id: u32,
        /// Missing authenticated sequence numbers since the previous accepted frame.
        missing_sequences: u64,
    },
    /// A complete authenticated frame is retained pending receive-queue capacity.
    FrameAcceptedBackpressure {
        /// Sender-generated frame identifier.
        frame_id: u32,
        /// Missing authenticated sequence numbers since the previous accepted frame.
        missing_sequences: u64,
    },
}

/// Metadata returned with one complete authenticated receive frame.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ReceivedFrame {
    /// Sender-generated frame identifier used only for transport reassembly.
    pub frame_id: u32,
    /// Authenticated protocol device/key/sequence identity.
    pub authenticated: AuthenticatedFrame,
    /// Number of missing authenticated sequence values before this frame.
    pub missing_sequences: u64,
    /// Complete encoded protocol frame length.
    pub len: usize,
}

/// Counts frames discarded when a BLE connection is closed or faulted.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct DisconnectReport {
    /// Queued outbound frames discarded rather than replayed after reconnect.
    pub dropped_tx_frames: usize,
    /// Queued inbound frames discarded on disconnect.
    pub dropped_rx_frames: usize,
    /// Whether an incomplete or queue-pending reassembly was discarded.
    pub dropped_partial_frame: bool,
}

/// Token for a fragment that may be committed only after the GATT send succeeds.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TxFragmentToken {
    frame_id: u32,
    fragment_index: u8,
    fragment_count: u8,
    value_len: usize,
}

impl TxFragmentToken {
    /// Length of the encoded GATT characteristic value.
    pub const fn value_len(self) -> usize {
        self.value_len
    }
}

#[derive(Clone, Copy)]
struct FrameSlot {
    bytes: [u8; MAX_FRAME_LEN],
    len: u16,
    frame_id: u32,
    next_fragment: u8,
    fragment_count: u8,
    authenticated: Option<AuthenticatedFrame>,
    missing_sequences: u64,
}

impl FrameSlot {
    const fn empty() -> Self {
        Self {
            bytes: [0; MAX_FRAME_LEN],
            len: 0,
            frame_id: 0,
            next_fragment: 0,
            fragment_count: 0,
            authenticated: None,
            missing_sequences: 0,
        }
    }
}

struct FixedQueue<T: Copy, const N: usize> {
    items: [Option<T>; N],
    head: usize,
    len: usize,
}

impl<T: Copy, const N: usize> FixedQueue<T, N> {
    const fn new() -> Self {
        Self {
            items: [None; N],
            head: 0,
            len: 0,
        }
    }

    fn push(&mut self, item: T) -> Result<(), T> {
        if self.len >= N {
            return Err(item);
        }
        let tail = (self.head + self.len) % N;
        self.items[tail] = Some(item);
        self.len += 1;
        Ok(())
    }

    fn pop(&mut self) -> Option<T> {
        if self.len == 0 {
            return None;
        }
        let item = self.items[self.head].take();
        self.head = (self.head + 1) % N;
        self.len -= 1;
        item
    }

    fn front(&self) -> Option<&T> {
        if self.len == 0 {
            None
        } else {
            self.items[self.head].as_ref()
        }
    }

    fn front_mut(&mut self) -> Option<&mut T> {
        if self.len == 0 {
            None
        } else {
            self.items[self.head].as_mut()
        }
    }

    fn clear(&mut self) {
        for item in self.items.iter_mut() {
            *item = None;
        }
        self.head = 0;
        self.len = 0;
    }

    const fn len(&self) -> usize {
        self.len
    }
}

#[derive(Clone, Copy)]
struct Reassembly {
    slot: FrameSlot,
    active: bool,
    complete: bool,
    started_at_us: u64,
    next_fragment: u8,
    fragment_count: u8,
    total_len: u16,
}

impl Reassembly {
    const fn new() -> Self {
        Self {
            slot: FrameSlot::empty(),
            active: false,
            complete: false,
            started_at_us: 0,
            next_fragment: 0,
            fragment_count: 0,
            total_len: 0,
        }
    }

    fn reset(&mut self) {
        *self = Self::new();
    }
}

/// Optional, bounded BLE transport adapter.
///
/// The const generic N is the caller-selected capacity of each fixed-size
/// transmit and receive queue. The adapter does not select a default queue
/// capacity, MTU, radio role, or timeout.
pub struct BleAdapter<const N: usize> {
    config: BleConfig,
    state: LinkState,
    power_state: PowerState,
    tx_queue: FixedQueue<FrameSlot, N>,
    rx_queue: FixedQueue<FrameSlot, N>,
    reassembly: Reassembly,
    next_frame_id: u32,
    last_now_us: Option<u64>,
    last_key_epoch: Option<u32>,
    last_sequence: u64,
}

impl<const N: usize> BleAdapter<N> {
    /// Create an adapter only for a valid profile that explicitly declares BLE.
    pub fn new(
        profile: &HardwareProfile<'_>,
        config: BleConfig,
    ) -> Result<Self, BleError> {
        if N == 0 {
            return Err(BleError::InvalidCapacity);
        }
        let required = CapabilitySet::EMPTY.with(PlatformCapability::BleRadio);
        if !profile.capabilities.contains(required) {
            return Err(BleError::ProfileNotSupported);
        }
        let requirements = ProfileRequirements {
            platform_capabilities: required,
            device_roles: &[],
        };
        validate_profile(profile, &requirements).map_err(|_| BleError::InvalidProfile)?;
        Ok(Self {
            config,
            state: LinkState::Disconnected,
            power_state: PowerState::Available,
            tx_queue: FixedQueue::new(),
            rx_queue: FixedQueue::new(),
            reassembly: Reassembly::new(),
            next_frame_id: 1,
            last_now_us: None,
            last_key_epoch: None,
            last_sequence: 0,
        })
    }

    /// Current link/authentication state.
    pub const fn state(&self) -> LinkState {
        self.state
    }

    /// Number of queued outbound complete frames.
    pub const fn tx_queue_len(&self) -> usize {
        self.tx_queue.len()
    }

    /// Number of queued inbound complete frames.
    pub const fn rx_queue_len(&self) -> usize {
        self.rx_queue.len()
    }

    /// Notify the adapter that the BLE connection has been established.
    ///
    /// Every reconnect returns to ConnectedUnauthenticated; the application
    /// must authenticate a fresh protocol frame before sending data.
    pub fn on_connected(&mut self) -> Result<(), BleError> {
        match self.power_state {
            PowerState::Available => {}
            PowerState::Suspended => return Err(BleError::PowerSuspended),
            PowerState::Fault => return Err(BleError::PowerFault),
        }
        self.tx_queue.clear();
        self.rx_queue.clear();
        self.reassembly.reset();
        self.state = LinkState::ConnectedUnauthenticated;
        Ok(())
    }

    /// Close the logical connection and discard stale queued/partial frames.
    ///
    /// Authenticated sequence high-water state is retained across reconnects so
    /// a delayed frame cannot become fresh merely because the link restarted.
    pub fn on_disconnected(&mut self) -> DisconnectReport {
        let report = DisconnectReport {
            dropped_tx_frames: self.tx_queue.len(),
            dropped_rx_frames: self.rx_queue.len(),
            dropped_partial_frame: self.reassembly.active,
        };
        self.tx_queue.clear();
        self.rx_queue.clear();
        self.reassembly.reset();
        self.state = LinkState::Disconnected;
        report
    }

    /// Apply an explicit power state; a fault disconnects and drops pending data.
    pub fn set_power_state(&mut self, state: PowerState) -> Option<DisconnectReport> {
        self.power_state = state;
        if state == PowerState::Fault {
            Some(self.on_disconnected())
        } else {
            None
        }
    }

    /// Queue one already encoded protocol frame for transmission.
    ///
    /// The caller must encode the frame with the shared protocol codec. The
    /// adapter fragments bytes only; it does not change protocol semantics.
    pub fn enqueue_tx(&mut self, frame: &[u8]) -> Result<u32, BleError> {
        self.ensure_operational()?;
        if self.state != LinkState::ConnectedAuthenticated {
            return Err(BleError::NotAuthenticated);
        }
        if frame.is_empty() || frame.len() > MAX_FRAME_LEN {
            return Err(BleError::FrameTooLarge);
        }
        let payload_capacity = self.config.max_gatt_value_len - FRAGMENT_HEADER_LEN;
        let count = frame.len().div_ceil(payload_capacity);
        if count == 0 || count > u8::MAX as usize {
            return Err(BleError::FrameTooLarge);
        }
        let frame_id = self.next_frame_id;
        self.next_frame_id = self.next_frame_id.wrapping_add(1);
        if self.next_frame_id == 0 {
            self.next_frame_id = 1;
        }
        let mut slot = FrameSlot::empty();
        slot.bytes[..frame.len()].copy_from_slice(frame);
        slot.len = frame.len() as u16;
        slot.frame_id = frame_id;
        slot.fragment_count = count as u8;
        self.tx_queue.push(slot).map_err(|_| BleError::Backpressure)?;
        Ok(frame_id)
    }

    /// Encode, but do not commit, the next outbound fragment.
    ///
    /// The returned token must be committed only after the GATT port confirms
    /// the send. Retrying after a port error therefore emits the same fragment.
    pub fn encode_next_tx_fragment(
        &self,
        output: &mut [u8; MAX_GATT_VALUE_LEN],
    ) -> Result<Option<TxFragmentToken>, BleError> {
        self.ensure_operational()?;
        if self.state != LinkState::ConnectedAuthenticated {
            return Err(BleError::NotAuthenticated);
        }
        let slot = match self.tx_queue.front() {
            Some(slot) => slot,
            None => return Ok(None),
        };
        let payload_capacity = self.config.max_gatt_value_len - FRAGMENT_HEADER_LEN;
        let index = slot.next_fragment as usize;
        let offset = index * payload_capacity;
        let total_len = slot.len as usize;
        if offset >= total_len || slot.fragment_count == 0 {
            return Err(BleError::InvalidTransmitToken);
        }
        let payload_len = min(payload_capacity, total_len - offset);
        output[..4].copy_from_slice(&slot.frame_id.to_be_bytes());
        output[4] = slot.next_fragment;
        output[5] = slot.fragment_count;
        output[6..8].copy_from_slice(&slot.len.to_be_bytes());
        output[FRAGMENT_HEADER_LEN..FRAGMENT_HEADER_LEN + payload_len]
            .copy_from_slice(&slot.bytes[offset..offset + payload_len]);
        Ok(Some(TxFragmentToken {
            frame_id: slot.frame_id,
            fragment_index: slot.next_fragment,
            fragment_count: slot.fragment_count,
            value_len: FRAGMENT_HEADER_LEN + payload_len,
        }))
    }

    /// Commit an outbound fragment after the GATT port successfully sends it.
    ///
    /// Returns true when the complete queued frame has been removed.
    pub fn commit_tx_fragment(&mut self, token: TxFragmentToken) -> Result<bool, BleError> {
        let slot = self
            .tx_queue
            .front()
            .copied()
            .ok_or(BleError::InvalidTransmitToken)?;
        if slot.frame_id != token.frame_id
            || slot.next_fragment != token.fragment_index
            || slot.fragment_count != token.fragment_count
        {
            return Err(BleError::InvalidTransmitToken);
        }
        if token.fragment_index + 1 == token.fragment_count {
            let _ = self.tx_queue.pop();
            Ok(true)
        } else {
            let current = self
                .tx_queue
                .front_mut()
                .ok_or(BleError::InvalidTransmitToken)?;
            current.next_fragment += 1;
            Ok(false)
        }
    }

    /// Send at most one queued fragment through the supplied GATT port.
    pub fn pump_tx<P: BleGattPort>(
        &mut self,
        port: &mut P,
    ) -> Result<PumpStatus, BleTransportError<P::Error>> {
        if !port.is_connected() {
            self.on_disconnected();
            return Err(BleTransportError::Adapter(BleError::NotConnected));
        }
        if self.state == LinkState::Disconnected {
            return Err(BleTransportError::Adapter(BleError::NotConnected));
        }
        let mut value = [0u8; MAX_GATT_VALUE_LEN];
        let token = self
            .encode_next_tx_fragment(&mut value)
            .map_err(BleTransportError::Adapter)?;
        let Some(token) = token else {
            return Ok(PumpStatus::Idle);
        };
        port.send_notification(&value[..token.value_len()])
            .map_err(BleTransportError::Port)?;
        self.commit_tx_fragment(token)
            .map_err(BleTransportError::Adapter)?;
        Ok(PumpStatus::Progress)
    }

    /// Receive at most one GATT notification and process its fragment.
    pub fn pump_rx<P: BleGattPort, A: FrameAuthenticator>(
        &mut self,
        port: &mut P,
        now_us: u64,
        authenticator: &mut A,
    ) -> Result<PumpStatus, BleTransportError<P::Error>> {
        if !port.is_connected() {
            self.on_disconnected();
            return Err(BleTransportError::Adapter(BleError::NotConnected));
        }
        if self.state == LinkState::Disconnected {
            return Err(BleTransportError::Adapter(BleError::NotConnected));
        }
        self.ensure_operational().map_err(BleTransportError::Adapter)?;
        if self.reassembly.complete {
            self.flush_completed();
            if self.reassembly.complete {
                return Ok(PumpStatus::Backpressure);
            }
        }
        let mut value = [0u8; MAX_GATT_VALUE_LEN];
        let received = port
            .receive_notification(&mut value[..self.config.max_gatt_value_len])
            .map_err(BleTransportError::Port)?;
        let Some(len) = received else {
            return Ok(PumpStatus::Idle);
        };
        if len > self.config.max_gatt_value_len {
            return Err(BleTransportError::Adapter(BleError::PortBufferTooSmall));
        }
        let status = self
            .receive_fragment(now_us, &value[..len], authenticator)
            .map_err(BleTransportError::Adapter)?;
        match status {
            ReceiveStatus::FrameAcceptedBackpressure { .. } => Ok(PumpStatus::Backpressure),
            _ => Ok(PumpStatus::Progress),
        }
    }

    /// Accept one GATT fragment, authenticate completed frames, and track gaps.
    pub fn receive_fragment<A: FrameAuthenticator>(
        &mut self,
        now_us: u64,
        value: &[u8],
        authenticator: &mut A,
    ) -> Result<ReceiveStatus, BleError> {
        self.ensure_operational()?;
        if self.state == LinkState::Disconnected {
            return Err(BleError::NotConnected);
        }
        self.observe_time(now_us)?;
        if self.reassembly.complete {
            self.flush_completed();
            return Err(BleError::Backpressure);
        }
        if self.reassembly.active
            && now_us.saturating_sub(self.reassembly.started_at_us)
                >= self.config.reassembly_timeout_us
        {
            self.reassembly.reset();
            return Err(BleError::ReassemblyTimeout);
        }
        if value.len() <= FRAGMENT_HEADER_LEN
            || value.len() > self.config.max_gatt_value_len
        {
            self.reassembly.reset();
            return Err(BleError::MalformedFragment);
        }
        let frame_id = u32::from_be_bytes([value[0], value[1], value[2], value[3]]);
        let fragment_index = value[4];
        let fragment_count = value[5];
        let total_len = u16::from_be_bytes([value[6], value[7]]) as usize;
        let payload = &value[FRAGMENT_HEADER_LEN..];
        let payload_capacity = self.config.max_gatt_value_len - FRAGMENT_HEADER_LEN;
        if frame_id == 0
            || total_len == 0
            || total_len > MAX_FRAME_LEN
            || fragment_count == 0
            || fragment_index >= fragment_count
        {
            self.reassembly.reset();
            return Err(BleError::MalformedFragment);
        }
        let expected_count = total_len.div_ceil(payload_capacity);
        if expected_count != fragment_count as usize || expected_count > u8::MAX as usize {
            self.reassembly.reset();
            return Err(BleError::MalformedFragment);
        }
        let expected_payload_len = if fragment_index + 1 < fragment_count {
            payload_capacity
        } else {
            total_len - payload_capacity * (fragment_count as usize - 1)
        };
        if payload.len() != expected_payload_len {
            self.reassembly.reset();
            return Err(BleError::MalformedFragment);
        }
        if !self.reassembly.active {
            if fragment_index != 0 {
                return Err(BleError::FragmentOutOfOrder);
            }
            self.reassembly.active = true;
            self.reassembly.started_at_us = now_us;
            self.reassembly.next_fragment = 0;
            self.reassembly.fragment_count = fragment_count;
            self.reassembly.total_len = total_len as u16;
            self.reassembly.slot = FrameSlot::empty();
            self.reassembly.slot.frame_id = frame_id;
            self.reassembly.slot.len = total_len as u16;
            self.reassembly.slot.fragment_count = fragment_count;
        } else if self.reassembly.slot.frame_id != frame_id
            || self.reassembly.fragment_count != fragment_count
            || self.reassembly.total_len != total_len as u16
            || self.reassembly.next_fragment != fragment_index
        {
            self.reassembly.reset();
            return Err(BleError::FragmentOutOfOrder);
        }
        let offset = fragment_index as usize * payload_capacity;
        self.reassembly.slot.bytes[offset..offset + payload.len()].copy_from_slice(payload);
        self.reassembly.next_fragment += 1;
        self.reassembly.slot.next_fragment = self.reassembly.next_fragment;
        if self.reassembly.next_fragment < fragment_count {
            return Ok(ReceiveStatus::FragmentAccepted);
        }

        let mut completed = self.reassembly.slot;
        let authenticated = match authenticator.authenticate(&completed.bytes[..total_len]) {
            Some(authenticated) => authenticated,
            None => {
                self.reassembly.reset();
                return Err(BleError::AuthenticationFailed);
            }
        };
        if authenticated.device_id != self.config.expected_device_id {
            self.reassembly.reset();
            return Err(BleError::WrongDevice);
        }
        if authenticated.key_epoch == 0 || authenticated.sequence == 0 {
            self.reassembly.reset();
            return Err(BleError::AuthenticationFailed);
        }
        let missing_sequences = match self.record_sequence(authenticated) {
            Ok(missing) => missing,
            Err(error) => {
                self.reassembly.reset();
                return Err(error);
            }
        };
        completed.authenticated = Some(authenticated);
        completed.missing_sequences = missing_sequences;
        self.reassembly.slot = completed;
        self.reassembly.complete = true;
        self.state = LinkState::ConnectedAuthenticated;
        if self.flush_completed() {
            Ok(ReceiveStatus::FrameAccepted {
                frame_id,
                missing_sequences,
            })
        } else {
            Ok(ReceiveStatus::FrameAcceptedBackpressure {
                frame_id,
                missing_sequences,
            })
        }
    }

    /// Dequeue one authenticated complete frame into caller-owned storage.
    pub fn dequeue_rx(
        &mut self,
        output: &mut [u8],
    ) -> Result<Option<ReceivedFrame>, BleError> {
        let slot = match self.rx_queue.front().copied() {
            Some(slot) => slot,
            None => return Ok(None),
        };
        let len = slot.len as usize;
        if output.len() < len {
            return Err(BleError::OutputBufferTooSmall);
        }
        let slot = self.rx_queue.pop().ok_or(BleError::AuthenticationFailed)?;
        let authenticated = slot.authenticated.ok_or(BleError::AuthenticationFailed)?;
        output[..len].copy_from_slice(&slot.bytes[..len]);
        let result = ReceivedFrame {
            frame_id: slot.frame_id,
            authenticated,
            missing_sequences: slot.missing_sequences,
            len,
        };
        self.flush_completed();
        Ok(Some(result))
    }

    fn ensure_operational(&self) -> Result<(), BleError> {
        match self.power_state {
            PowerState::Available => Ok(()),
            PowerState::Suspended => Err(BleError::PowerSuspended),
            PowerState::Fault => Err(BleError::PowerFault),
        }
    }

    fn observe_time(&mut self, now_us: u64) -> Result<(), BleError> {
        if let Some(last) = self.last_now_us {
            if now_us < last {
                self.reassembly.reset();
                return Err(BleError::ClockRegression);
            }
        }
        self.last_now_us = Some(now_us);
        Ok(())
    }

    fn record_sequence(&mut self, authenticated: AuthenticatedFrame) -> Result<u64, BleError> {
        let missing = match self.last_key_epoch {
            None => 0,
            Some(epoch) if authenticated.key_epoch < epoch => return Err(BleError::ReplayRejected),
            Some(epoch) if authenticated.key_epoch == epoch => {
                if authenticated.sequence <= self.last_sequence {
                    return Err(BleError::ReplayRejected);
                }
                authenticated.sequence - self.last_sequence - 1
            }
            Some(_) => 0,
        };
        self.last_key_epoch = Some(authenticated.key_epoch);
        self.last_sequence = authenticated.sequence;
        Ok(missing)
    }

    fn flush_completed(&mut self) -> bool {
        if !self.reassembly.complete {
            return false;
        }
        let slot = self.reassembly.slot;
        if self.rx_queue.push(slot).is_ok() {
            self.reassembly.reset();
            true
        } else {
            false
        }
    }
}

#[cfg(test)]
extern crate std;

#[cfg(test)]
mod tests;
