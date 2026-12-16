#![no_std]
//! Optional profile-declared IrDA SIR timer/GPIO adapter.
//!
//! The crate bridges a hardware-independent pulse engine to explicit timer
//! capture/compare and GPIO HAL contracts. It does not select a transceiver,
//! configure a vendor stack, or claim physical optical-link support. The caller
//! must construct the hardware configuration from the selected profile.

use helmet_hal::bus::OperationBounds;
use helmet_hal::peripherals::{
    CapturedEdge, DigitalInput, DigitalLevel, DigitalOutput, InterruptEdge, MonotonicClock,
    PeripheralError, PinId, TimerCapture, TimerChannel, TimerCompare, TimerId,
};
use helmet_hal::platform::{
    validate_profile, CapabilitySet, HardwareProfile, PlatformCapability, ProfileRequirements,
    ProfileValidationError,
};

/// Profile-local device role required by this adapter.
pub const IRDA_SIR_DEVICE_ROLE: &str = "irda-link";

/// Pulse type understood by the existing hardware-independent SIR engine.
pub trait SirPulse: Copy {
    /// Empty value used only to initialize a fixed-capacity temporary array.
    fn empty() -> Self;
    /// Construct a pulse from a timer-captured active interval.
    fn from_capture(offset_ticks: u32, width_ticks: u16) -> Self;
    /// Pulse start relative to the frame start.
    fn offset_ticks(self) -> u32;
    /// Pulse width in timer ticks.
    fn width_ticks(self) -> u16;
}

/// Timing information needed by the hardware adapter.
pub trait SirTimingProfile: Copy {
    /// Whether all timing windows and pulse positions are internally valid.
    fn is_valid(self) -> bool;
    /// Counter frequency required by this timing profile.
    fn timer_frequency_hz(self) -> u32;
    /// Timer ticks in one encoded UART bit cell.
    fn bit_ticks(self) -> u16;
    /// Nominal pulse offset from the beginning of a zero bit cell.
    fn pulse_offset_ticks(self) -> u16;
    /// Maximum receive-frame duration in timer ticks.
    fn frame_timeout_ticks(self) -> u32;
}

/// Contract implemented by the existing bounded pulse engine.
pub trait SirPulseEngine {
    /// Pulse type used by the engine.
    type Pulse: SirPulse;
    /// Timing profile type used by the engine.
    type Timing: SirTimingProfile;
    /// Engine-specific error.
    type Error;

    /// Enter bounded transmit mode.
    fn begin_transmit(&mut self) -> Result<(), Self::Error>;
    /// Encode one byte into at most ten 8N1 SIR pulses.
    fn encode_byte(
        &self,
        byte: u8,
        frame_offset_ticks: u32,
        timing: Self::Timing,
        output: &mut [Self::Pulse; 10],
    ) -> Result<usize, Self::Error>;
    /// Complete transmit and return the engine to idle.
    fn finish_transmit(&mut self) -> Result<(), Self::Error>;
    /// Enter bounded receive mode.
    fn begin_receive(&mut self) -> Result<(), Self::Error>;
    /// Supply one complete captured optical pulse.
    fn capture_rx(&mut self, pulse: Self::Pulse) -> Result<(), Self::Error>;
    /// Complete receive and expose only a fully decoded frame.
    fn finish_receive<'a>(
        &'a mut self,
        expected_bytes: usize,
        elapsed_ticks: u32,
        timing: Self::Timing,
    ) -> Result<&'a [u8], Self::Error>;
    /// Discard all partial state after a line, timing, power, or hardware fault.
    fn reset(&mut self);
}

/// Explicit controller/timer route selected from the active hardware profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct IrdaSirHardwareConfig<'a, T: SirTimingProfile> {
    /// Exact profile-local IrDA device instance.
    pub device_instance_id: &'a str,
    /// Hardware timer shared by the capture and compare channels.
    pub timer: TimerId,
    /// Input-capture channel connected to the transceiver receive output.
    pub rx_capture_channel: TimerChannel,
    /// Output-compare channel used to schedule transmit pulses.
    pub tx_compare_channel: TimerChannel,
    /// Profile-local receive pin used to check the idle line before RX.
    pub rx_pin: PinId,
    /// Profile-local transmit pin controlled by the adapter.
    pub tx_pin: PinId,
    /// Counter frequency of the timer and supplied monotonic clock.
    pub timer_frequency_hz: u32,
    /// Logical output level that emits an optical pulse.
    pub tx_active_level: DigitalLevel,
    /// Input edge that begins an active receive pulse.
    pub rx_active_edge: InterruptEdge,
    /// Timing profile selected by the hardware profile and ADR.
    pub timing: T,
}

impl<T: SirTimingProfile> IrdaSirHardwareConfig<'_, T> {
    /// Logical TX idle level opposite to the configured active pulse level.
    pub const fn tx_idle_level(self) -> DigitalLevel {
        match self.tx_active_level {
            DigitalLevel::Low => DigitalLevel::High,
            DigitalLevel::High => DigitalLevel::Low,
        }
    }

    /// Expected RX idle level for the configured active edge.
    pub const fn rx_idle_level(self) -> Option<DigitalLevel> {
        match self.rx_active_edge {
            InterruptEdge::Falling => Some(DigitalLevel::High),
            InterruptEdge::Rising => Some(DigitalLevel::Low),
            InterruptEdge::Both => None,
        }
    }
}

/// Half-duplex controller state.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum IrdaSirLinkState {
    /// No TX or RX operation is active.
    Idle,
    /// A bounded transmit schedule is active.
    Transmitting,
    /// A bounded receive frame is active.
    Receiving,
    /// Power management suspended the controller and discarded partial state.
    Suspended,
    /// A hardware or line fault requires explicit recovery.
    Fault,
}

/// Evidence level exposed by this software adapter.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum IrdaSirSupportClaim {
    /// Profile-declared software adapter only; physical optical support is unverified.
    ProfileDeclaredSoftwareOnly,
}

/// Fail-closed errors from profile validation, the pulse engine, or HAL adapters.
#[derive(Debug, Eq, PartialEq)]
pub enum IrdaSirError<EE, CE, TE, IE, OE> {
    /// The hardware profile failed declarative validation.
    Profile(ProfileValidationError),
    /// The selected profile has no matching IrDA SIR device instance.
    DeviceInstanceMissing,
    /// The device instance does not declare all required timer/GPIO capabilities.
    DeviceCapabilitiesMissing,
    /// Timer, pin, edge, timing, or fixed-capacity configuration is invalid.
    InvalidConfig,
    /// The selected timer frequency differs from the monotonic counter frequency.
    TimerFrequencyMismatch,
    /// The requested operation is invalid in the current half-duplex/power state.
    InvalidState,
    /// The receive line is not idle when a new frame is requested.
    LineBusy,
    /// A timer counter moved backwards or an edge arrived out of order.
    CounterRegression,
    /// A timer offset, frame duration, or pulse width exceeds the fixed representation.
    CounterOverflow,
    /// The transmit pulse schedule exceeded its compile-time capacity.
    PulseCapacityExceeded,
    /// RX edge polarity, order, width, or pulse pairing is malformed.
    MalformedCapture,
    /// The transmit frame is empty or too large for the bounded pulse schedule.
    FrameTooLarge,
    /// The existing pulse engine rejected the operation or frame.
    Engine(EE),
    /// Timer input-capture operation failed.
    Capture(PeripheralError<CE>),
    /// Timer output-compare operation failed.
    Compare(PeripheralError<TE>),
    /// GPIO input operation failed.
    Input(PeripheralError<IE>),
    /// GPIO output operation failed.
    Output(PeripheralError<OE>),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum TxEvent {
    PulseStart,
    PulseEnd,
    FrameComplete,
}

/// Bounded hardware adapter for an existing SIR pulse engine.
///
/// Capture and compare use the same profile-declared timer counter as the
/// supplied monotonic clock. The platform ISR calls on_compare_interrupt;
/// the receive task calls poll_receive_edge or forwards captured edges.
pub struct IrdaSirHardwareAdapter<'a, E, TC, TM, DI, DO, C, const TX_PULSES: usize>
where
    E: SirPulseEngine,
    TC: TimerCapture,
    TM: TimerCompare,
    DI: DigitalInput,
    DO: DigitalOutput,
    C: MonotonicClock,
{
    engine: E,
    capture: TC,
    compare: TM,
    input: DI,
    output: DO,
    clock: C,
    config: IrdaSirHardwareConfig<'a, E::Timing>,
    state: IrdaSirLinkState,
    tx_pulses: [Option<E::Pulse>; TX_PULSES],
    tx_len: usize,
    tx_index: usize,
    tx_event: Option<TxEvent>,
    tx_frame_start: u64,
    tx_frame_end: u64,
    rx_frame_start: Option<u64>,
    rx_pending_start: Option<u64>,
}

impl<'a, E, TC, TM, DI, DO, C, const TX_PULSES: usize>
    IrdaSirHardwareAdapter<'a, E, TC, TM, DI, DO, C, TX_PULSES>
where
    E: SirPulseEngine,
    TC: TimerCapture,
    TM: TimerCompare,
    DI: DigitalInput,
    DO: DigitalOutput,
    C: MonotonicClock,
{
    /// Validate profile capabilities, exact device instance, timer frequency,
    /// and timing before constructing the hardware adapter.
    pub fn new(
        profile: &HardwareProfile<'_>,
        config: IrdaSirHardwareConfig<'a, E::Timing>,
        engine: E,
        capture: TC,
        compare: TM,
        input: DI,
        output: DO,
        clock: C,
    ) -> Result<Self, IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        let required = CapabilitySet::EMPTY
            .with(PlatformCapability::IrdaSir)
            .with(PlatformCapability::TimerCapture)
            .with(PlatformCapability::TimerOutput)
            .with(PlatformCapability::GpioInput)
            .with(PlatformCapability::GpioOutput)
            .with(PlatformCapability::MonotonicClock);
        let roles = [IRDA_SIR_DEVICE_ROLE];
        let requirements = ProfileRequirements {
            platform_capabilities: required,
            device_roles: &roles,
        };
        validate_profile(profile, &requirements).map_err(IrdaSirError::Profile)?;
        let device = profile
            .devices
            .iter()
            .find(|device| {
                device.instance_id == config.device_instance_id
                    && device.role == IRDA_SIR_DEVICE_ROLE
            })
            .ok_or(IrdaSirError::DeviceInstanceMissing)?;
        if !device.required_capabilities.contains(required) {
            return Err(IrdaSirError::DeviceCapabilitiesMissing);
        }
        if config.timer_frequency_hz != clock.frequency_hz()
            || config.timer_frequency_hz != config.timing.timer_frequency_hz()
        {
            return Err(IrdaSirError::TimerFrequencyMismatch);
        }
        if config.device_instance_id.is_empty()
            || config.timer_frequency_hz == 0
            || config.rx_active_edge == InterruptEdge::Both
            || config.rx_pin == config.tx_pin
            || config.rx_capture_channel == config.tx_compare_channel
            || !config.timing.is_valid()
            || config.timing.bit_ticks() == 0
            || config.timing.frame_timeout_ticks() == 0
            || TX_PULSES == 0
        {
            return Err(IrdaSirError::InvalidConfig);
        }
        Ok(Self {
            engine,
            capture,
            compare,
            input,
            output,
            clock,
            config,
            state: IrdaSirLinkState::Idle,
            tx_pulses: [None; TX_PULSES],
            tx_len: 0,
            tx_index: 0,
            tx_event: None,
            tx_frame_start: 0,
            tx_frame_end: 0,
            rx_frame_start: None,
            rx_pending_start: None,
        })
    }

    /// Current half-duplex/power state.
    pub const fn state(&self) -> IrdaSirLinkState {
        self.state
    }

    /// This adapter never promotes a profile declaration or simulator to physical support.
    pub const fn support_claim(&self) -> IrdaSirSupportClaim {
        IrdaSirSupportClaim::ProfileDeclaredSoftwareOnly
    }

    /// Start a bounded transmit frame and schedule its first optical pulse.
    pub fn start_transmit(
        &mut self,
        frame: &[u8],
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        if self.state != IrdaSirLinkState::Idle {
            return Err(IrdaSirError::InvalidState);
        }
        if frame.is_empty() || frame.len() > TX_PULSES {
            return Err(IrdaSirError::FrameTooLarge);
        }
        let rx_idle = self.config.rx_idle_level().ok_or(IrdaSirError::InvalidConfig)?;
        let rx_level = self
            .input
            .read(self.config.rx_pin, bounds)
            .map_err(IrdaSirError::Input)?;
        if rx_level != rx_idle {
            return Err(IrdaSirError::LineBusy);
        }
        let bit_ticks = self.config.timing.bit_ticks() as u64;
        let frame_ticks = (frame.len() as u64)
            .checked_mul(10)
            .and_then(|bits| bits.checked_mul(bit_ticks))
            .ok_or(IrdaSirError::CounterOverflow)?;
        let frame_start = self.clock.now_ticks();
        let frame_end = frame_start
            .checked_add(frame_ticks)
            .ok_or(IrdaSirError::CounterOverflow)?;

        self.engine.begin_transmit().map_err(IrdaSirError::Engine)?;
        self.tx_pulses = [None; TX_PULSES];
        self.tx_len = 0;
        self.tx_index = 0;
        for (byte_index, byte) in frame.iter().copied().enumerate() {
            let frame_offset = (byte_index as u32)
                .checked_mul(10)
                .and_then(|bits| bits.checked_mul(self.config.timing.bit_ticks() as u32));
            let frame_offset = match frame_offset {
                Some(offset) => offset,
                None => {
                    self.engine.reset();
                    self.clear_tx();
                    return Err(IrdaSirError::CounterOverflow);
                }
            };
            let mut encoded = [E::Pulse::empty(); 10];
            let count = match self.engine.encode_byte(
                byte,
                frame_offset,
                self.config.timing,
                &mut encoded,
            ) {
                Ok(count) => count,
                Err(error) => {
                    self.engine.reset();
                    self.clear_tx();
                    return Err(IrdaSirError::Engine(error));
                }
            };
            if count > encoded.len() || self.tx_len + count > TX_PULSES {
                self.engine.reset();
                self.clear_tx();
                return Err(IrdaSirError::PulseCapacityExceeded);
            }
            for pulse in encoded.iter().take(count).copied() {
                let previous_offset = if self.tx_len == 0 {
                    None
                } else {
                    self.tx_pulses[self.tx_len - 1].map(|value| value.offset_ticks())
                };
                if pulse.width_ticks() == 0
                    || pulse.offset_ticks() as u64 >= frame_ticks
                    || previous_offset.is_some_and(|previous| pulse.offset_ticks() <= previous)
                {
                    self.engine.reset();
                    self.clear_tx();
                    return Err(IrdaSirError::MalformedCapture);
                }
                self.tx_pulses[self.tx_len] = Some(pulse);
                self.tx_len += 1;
            }
        }
        if let Err(error) = self.output.write(
            self.config.tx_pin,
            self.config.tx_idle_level(),
            bounds,
        ) {
            self.engine.reset();
            self.clear_tx();
            return Err(IrdaSirError::Output(error));
        }
        self.tx_frame_start = frame_start;
        self.tx_frame_end = frame_end;
        self.state = IrdaSirLinkState::Transmitting;
        let event = if self.tx_len == 0 {
            self.schedule_event(TxEvent::FrameComplete, frame_end, bounds)
        } else {
            let pulse = self.tx_pulses[0].ok_or(IrdaSirError::PulseCapacityExceeded)?;
            let target = frame_start
                .checked_add(pulse.offset_ticks() as u64)
                .ok_or(IrdaSirError::CounterOverflow)?;
            self.schedule_event(TxEvent::PulseStart, target, bounds)
        };
        if let Err(error) = event {
            self.fail_tx(bounds);
            return Err(error);
        }
        Ok(())
    }

    /// Called by the platform compare ISR when the scheduled timer event fires.
    pub fn on_compare_interrupt(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        if self.state != IrdaSirLinkState::Transmitting {
            return Err(IrdaSirError::InvalidState);
        }
        let event = self.tx_event.ok_or(IrdaSirError::InvalidState)?;
        match event {
            TxEvent::PulseStart => {
                let pulse = self.tx_pulses[self.tx_index].ok_or(IrdaSirError::PulseCapacityExceeded)?;
                if let Err(error) = self.output.write(
                    self.config.tx_pin,
                    self.config.tx_active_level,
                    bounds,
                ) {
                    self.fail_tx(bounds);
                    return Err(IrdaSirError::Output(error));
                }
                let target = self
                    .tx_frame_start
                    .checked_add(pulse.offset_ticks() as u64)
                    .and_then(|start| start.checked_add(pulse.width_ticks() as u64))
                    .ok_or(IrdaSirError::CounterOverflow)?;
                if let Err(error) = self.schedule_event(TxEvent::PulseEnd, target, bounds) {
                    self.fail_tx(bounds);
                    return Err(error);
                }
            }
            TxEvent::PulseEnd => {
                if let Err(error) = self.output.write(
                    self.config.tx_pin,
                    self.config.tx_idle_level(),
                    bounds,
                ) {
                    self.fail_tx(bounds);
                    return Err(IrdaSirError::Output(error));
                }
                self.tx_index += 1;
                if self.tx_index < self.tx_len {
                    let pulse = self.tx_pulses[self.tx_index]
                        .ok_or(IrdaSirError::PulseCapacityExceeded)?;
                    let target = self
                        .tx_frame_start
                        .checked_add(pulse.offset_ticks() as u64)
                        .ok_or(IrdaSirError::CounterOverflow)?;
                    if let Err(error) = self.schedule_event(TxEvent::PulseStart, target, bounds) {
                        self.fail_tx(bounds);
                        return Err(error);
                    }
                } else if let Err(error) =
                    self.schedule_event(TxEvent::FrameComplete, self.tx_frame_end, bounds)
                {
                    self.fail_tx(bounds);
                    return Err(error);
                }
            }
            TxEvent::FrameComplete => {
                if let Err(error) = self.output.write(
                    self.config.tx_pin,
                    self.config.tx_idle_level(),
                    bounds,
                ) {
                    self.fail_tx(bounds);
                    return Err(IrdaSirError::Output(error));
                }
                if let Err(error) = self.engine.finish_transmit() {
                    self.fail_tx(bounds);
                    return Err(IrdaSirError::Engine(error));
                }
                self.clear_tx();
                self.state = IrdaSirLinkState::Idle;
            }
        }
        Ok(())
    }

    /// Begin receive only when the configured physical input is at its idle level.
    pub fn begin_receive(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        if self.state != IrdaSirLinkState::Idle {
            return Err(IrdaSirError::InvalidState);
        }
        let idle = self.config.rx_idle_level().ok_or(IrdaSirError::InvalidConfig)?;
        let level = self
            .input
            .read(self.config.rx_pin, bounds)
            .map_err(IrdaSirError::Input)?;
        if level != idle {
            return Err(IrdaSirError::LineBusy);
        }
        self.engine.begin_receive().map_err(IrdaSirError::Engine)?;
        self.rx_frame_start = None;
        self.rx_pending_start = None;
        self.state = IrdaSirLinkState::Receiving;
        Ok(())
    }

    /// Capture one hardware timer edge and add a complete pulse to the engine.
    pub fn poll_receive_edge(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        if self.state != IrdaSirLinkState::Receiving {
            return Err(IrdaSirError::InvalidState);
        }
        let edge = self
            .capture
            .capture(self.config.timer, self.config.rx_capture_channel, bounds)
            .map_err(IrdaSirError::Capture)?;
        self.capture_receive_edge(edge)
    }

    /// Accept an edge delivered by an ISR or a timer-capture poll.
    pub fn capture_receive_edge(
        &mut self,
        edge: CapturedEdge,
    ) -> Result<(), IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        if self.state != IrdaSirLinkState::Receiving {
            return Err(IrdaSirError::InvalidState);
        }
        let inactive_edge = match self.config.rx_active_edge {
            InterruptEdge::Falling => InterruptEdge::Rising,
            InterruptEdge::Rising => InterruptEdge::Falling,
            InterruptEdge::Both => {
                self.abort_receive();
                return Err(IrdaSirError::InvalidConfig);
            }
        };
        if edge.edge == self.config.rx_active_edge {
            if self.rx_pending_start.is_some() {
                self.abort_receive();
                return Err(IrdaSirError::MalformedCapture);
            }
            if self.rx_frame_start.is_none() {
                let pulse_offset = self.config.timing.pulse_offset_ticks() as u64;
                if edge.counter_ticks < pulse_offset {
                    self.abort_receive();
                    return Err(IrdaSirError::CounterRegression);
                }
                self.rx_frame_start = Some(edge.counter_ticks - pulse_offset);
            }
            self.rx_pending_start = Some(edge.counter_ticks);
            return Ok(());
        }
        if edge.edge != inactive_edge {
            self.abort_receive();
            return Err(IrdaSirError::MalformedCapture);
        }
        let start = match self.rx_pending_start.take() {
            Some(start) => start,
            None => {
                self.abort_receive();
                return Err(IrdaSirError::MalformedCapture);
            }
        };
        let frame_start = match self.rx_frame_start {
            Some(value) => value,
            None => {
                self.abort_receive();
                return Err(IrdaSirError::MalformedCapture);
            }
        };
        if edge.counter_ticks <= start || start < frame_start {
            self.abort_receive();
            return Err(IrdaSirError::CounterRegression);
        }
        let offset = start - frame_start;
        let width = edge.counter_ticks - start;
        if offset > u32::MAX as u64 || width == 0 || width > u16::MAX as u64 {
            self.abort_receive();
            return Err(IrdaSirError::CounterOverflow);
        }
        let pulse = E::Pulse::from_capture(offset as u32, width as u16);
        if let Err(error) = self.engine.capture_rx(pulse) {
            self.abort_receive();
            return Err(IrdaSirError::Engine(error));
        }
        Ok(())
    }

    /// Finish a bounded receive frame. The engine exposes no partial bytes.
    pub fn finish_receive<'b>(
        &'b mut self,
        expected_bytes: usize,
    ) -> Result<&'b [u8], IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        if self.state != IrdaSirLinkState::Receiving || self.rx_pending_start.is_some() {
            self.abort_receive();
            return Err(IrdaSirError::InvalidState);
        }
        let frame_start = match self.rx_frame_start {
            Some(value) => value,
            None => {
                self.abort_receive();
                return Err(IrdaSirError::MalformedCapture);
            }
        };
        let now = self.clock.now_ticks();
        if now < frame_start {
            self.abort_receive();
            return Err(IrdaSirError::CounterRegression);
        }
        let elapsed = now - frame_start;
        if elapsed > u32::MAX as u64 {
            self.abort_receive();
            return Err(IrdaSirError::CounterOverflow);
        }
        let result = self.engine.finish_receive(
            expected_bytes,
            elapsed as u32,
            self.config.timing,
        );
        self.rx_frame_start = None;
        self.rx_pending_start = None;
        self.state = IrdaSirLinkState::Idle;
        result.map_err(IrdaSirError::Engine)
    }

    /// Suspend transport and discard any partial TX/RX state.
    pub fn suspend(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        self.engine.reset();
        self.clear_tx();
        self.rx_frame_start = None;
        self.rx_pending_start = None;
        if let Err(error) = self.output.write(
            self.config.tx_pin,
            self.config.tx_idle_level(),
            bounds,
        ) {
            self.state = IrdaSirLinkState::Fault;
            return Err(IrdaSirError::Output(error));
        }
        self.state = IrdaSirLinkState::Suspended;
        Ok(())
    }

    /// Resume from suspend with a fresh idle half-duplex session.
    pub fn resume(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        if self.state != IrdaSirLinkState::Suspended {
            return Err(IrdaSirError::InvalidState);
        }
        self.output
            .write(self.config.tx_pin, self.config.tx_idle_level(), bounds)
            .map_err(IrdaSirError::Output)?;
        self.engine.reset();
        self.state = IrdaSirLinkState::Idle;
        Ok(())
    }

    /// Latch a hardware fault, reset the pulse engine, and drive TX to idle.
    pub fn fault(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        self.engine.reset();
        self.clear_tx();
        self.rx_frame_start = None;
        self.rx_pending_start = None;
        if let Err(error) = self.output.write(
            self.config.tx_pin,
            self.config.tx_idle_level(),
            bounds,
        ) {
            self.state = IrdaSirLinkState::Fault;
            return Err(IrdaSirError::Output(error));
        }
        self.state = IrdaSirLinkState::Fault;
        Ok(())
    }

    /// Recover from a latched fault into a fresh idle session.
    pub fn recover_from_fault(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        if self.state != IrdaSirLinkState::Fault {
            return Err(IrdaSirError::InvalidState);
        }
        self.output
            .write(self.config.tx_pin, self.config.tx_idle_level(), bounds)
            .map_err(IrdaSirError::Output)?;
        self.engine.reset();
        self.state = IrdaSirLinkState::Idle;
        Ok(())
    }

    fn schedule_event(
        &mut self,
        event: TxEvent,
        target_ticks: u64,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, TC::Error, TM::Error, DI::Error, DO::Error>> {
        if target_ticks <= self.clock.now_ticks() {
            return Err(IrdaSirError::CounterRegression);
        }
        self.compare
            .schedule(
                self.config.timer,
                self.config.tx_compare_channel,
                target_ticks,
                bounds,
            )
            .map_err(IrdaSirError::Compare)?;
        self.tx_event = Some(event);
        Ok(())
    }

    fn fail_tx(&mut self, bounds: OperationBounds) {
        self.engine.reset();
        let _ = self.output.write(
            self.config.tx_pin,
            self.config.tx_idle_level(),
            bounds,
        );
        self.clear_tx();
        self.state = IrdaSirLinkState::Fault;
    }

    fn abort_receive(&mut self) {
        self.engine.reset();
        self.rx_frame_start = None;
        self.rx_pending_start = None;
        self.state = IrdaSirLinkState::Idle;
    }

    fn clear_tx(&mut self) {
        self.tx_pulses = [None; TX_PULSES];
        self.tx_len = 0;
        self.tx_index = 0;
        self.tx_event = None;
        self.tx_frame_start = 0;
        self.tx_frame_end = 0;
    }
}
