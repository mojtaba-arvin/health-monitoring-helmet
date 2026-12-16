#![no_std]

//! Optional profile-declared IrDA SIR timer/controller adapter.
//!
//! The crate bridges the existing bounded pulse engine to a controller that
//! owns timer capture/compare and hardware-timed output routing (for example,
//! GPIOTE/PPI). It deliberately does not bit-bang pulses in a software loop or
//! per-edge ISR, select a transceiver, or claim physical optical-link support.

#[cfg(test)]
extern crate std;

use helmet_hal::bus::OperationBounds;
use helmet_hal::peripherals::{
    CapturedEdge, DigitalLevel, InterruptEdge, PinId, TimerChannel, TimerId,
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
    ///
    /// If elapsed_ticks exceeds the profile frame timeout, discard all partial
    /// receive state and return a timeout error.
    fn finish_receive(
        &mut self,
        expected_bytes: usize,
        elapsed_ticks: u32,
        timing: Self::Timing,
    ) -> Result<&[u8], Self::Error>;
    /// Discard all partial state after a line, timing, power, or hardware fault.
    fn reset(&mut self);
}

/// One pulse in a bounded hardware-timed transmit schedule.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct ScheduledPulse {
    /// Pulse start relative to the frame start.
    pub offset_ticks: u32,
    /// Active pulse width in timer ticks.
    pub width_ticks: u16,
}

/** One bounded, profile-routed hardware transmit schedule. */
pub struct TxFrameSchedule<'a> {
    /// Selected hardware timer.
    pub timer: TimerId,
    /// Timer output-compare channel.
    pub compare_channel: TimerChannel,
    /// Profile-local TX output pin.
    pub tx_pin: PinId,
    /// Logical level that emits a pulse.
    pub active_level: DigitalLevel,
    /// Absolute frame start on the shared timer counter.
    pub frame_start_ticks: u64,
    /// Absolute frame end on the shared timer counter.
    pub frame_end_ticks: u64,
    /// Bounded pulse sequence; controllers copy it before returning.
    pub pulses: &'a [ScheduledPulse],
    /// Maximum work budget for arming the schedule.
    pub bounds: OperationBounds,
}

/// Profile-declared physical controller/timer interface.
///
/// Implementations must arm the complete bounded pulse schedule using timer
/// compare and hardware event routing (GPIOTE/PPI or an equivalent controller).
/// They must not generate timing-critical edges in a software loop or per-edge
/// interrupt. RX capture must use the selected hardware timer counter.
pub trait IrdaSirController {
    /// Controller-specific error.
    type Error;

    /// Counter frequency used by capture, compare, and now_ticks.
    fn timer_frequency_hz(&self) -> u32;
    /// Current value of the shared hardware timer counter.
    fn now_ticks(&self) -> u64;
    /// Whether the receive line is at its configured idle level.
    fn line_idle(
        &mut self,
        timer: TimerId,
        rx_channel: TimerChannel,
        rx_pin: PinId,
        idle_level: DigitalLevel,
        bounds: OperationBounds,
    ) -> Result<bool, Self::Error>;
    /// Drive the TX line to its inactive level.
    fn set_tx_idle(
        &mut self,
        timer: TimerId,
        tx_pin: PinId,
        idle_level: DigitalLevel,
        bounds: OperationBounds,
    ) -> Result<(), Self::Error>;
    /// Atomically arm all pulses and the frame-complete event in hardware.
    ///
    /// The controller must copy the schedule into controller-owned storage
    /// before returning; it must not retain this borrowed slice or a pointer
    /// to the adapter's buffer. It must return TX to its inactive level at
    /// frame_end_ticks.
    fn schedule_tx_frame(&mut self, schedule: TxFrameSchedule<'_>) -> Result<(), Self::Error>;
    /// Report whether the hardware-timed transmit sequence has completed.
    fn tx_complete(
        &mut self,
        timer: TimerId,
        compare_channel: TimerChannel,
    ) -> Result<bool, Self::Error>;
    /// Capture one receive edge from the configured timer channel.
    ///
    /// Copy peripheral captures into a bounded controller-owned queue before
    /// the next edge can overwrite the capture register. Return Ok(None) when
    /// the bounded poll expires without an edge; return an explicit error on
    /// queue overflow rather than silently dropping or replacing an edge.
    fn capture_rx_edge(
        &mut self,
        timer: TimerId,
        capture_channel: TimerChannel,
        bounds: OperationBounds,
    ) -> Result<Option<CapturedEdge>, Self::Error>;
    /// Cancel all pending capture/compare work and leave TX at idle.
    fn abort(
        &mut self,
        timer: TimerId,
        capture_channel: TimerChannel,
        compare_channel: TimerChannel,
        tx_pin: PinId,
        idle_level: DigitalLevel,
        bounds: OperationBounds,
    ) -> Result<(), Self::Error>;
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
    /// Profile-local receive pin connected to the capture channel.
    pub rx_pin: PinId,
    /// Profile-local transmit pin controlled by the hardware route.
    pub tx_pin: PinId,
    /// Counter frequency of the selected hardware timer.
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

/// Fail-closed errors from profile validation, the pulse engine, or controller.
#[derive(Debug, Eq, PartialEq)]
pub enum IrdaSirError<EE, CE> {
    /// The hardware profile failed declarative validation.
    Profile(ProfileValidationError),
    /// The selected profile has no matching IrDA SIR device instance.
    DeviceInstanceMissing,
    /// The device instance does not declare all required timer/GPIO capabilities.
    DeviceCapabilitiesMissing,
    /// Timer, pin, edge, timing, or fixed-capacity configuration is invalid.
    InvalidConfig,
    /// The selected timer frequency differs from the timing profile.
    TimerFrequencyMismatch,
    /// The requested operation is invalid in the current half-duplex/power state.
    InvalidState,
    /// The receive line is not idle when a new frame or transmit is requested.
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
    /// The selected physical timer/controller rejected the operation.
    Controller(CE),
}

/// Bounded adapter joining the existing SIR engine to a profile-declared controller.
pub struct IrdaSirHardwareAdapter<'a, E, C, const TX_PULSES: usize>
where
    E: SirPulseEngine,
    C: IrdaSirController,
{
    engine: E,
    controller: C,
    config: IrdaSirHardwareConfig<'a, E::Timing>,
    state: IrdaSirLinkState,
    tx_pulses: [ScheduledPulse; TX_PULSES],
    tx_len: usize,
    rx_frame_start: Option<u64>,
    rx_pending_start: Option<u64>,
    error_count: u32,
}

impl<'a, E, C, const TX_PULSES: usize> IrdaSirHardwareAdapter<'a, E, C, TX_PULSES>
where
    E: SirPulseEngine,
    C: IrdaSirController,
{
    /// Validate profile capabilities, exact device instance, timer frequency,
    /// and timing before constructing the hardware adapter.
    pub fn new(
        profile: &HardwareProfile<'_>,
        config: IrdaSirHardwareConfig<'a, E::Timing>,
        engine: E,
        controller: C,
    ) -> Result<Self, IrdaSirError<E::Error, C::Error>> {
        let required = CapabilitySet::EMPTY
            .with(PlatformCapability::IrdaSir)
            .with(PlatformCapability::TimerCapture)
            .with(PlatformCapability::TimerOutput)
            .with(PlatformCapability::GpioOutput);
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
        if config.timer_frequency_hz != controller.timer_frequency_hz()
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
            || config.timing.pulse_offset_ticks() == 0
            || config.timing.frame_timeout_ticks() == 0
            || TX_PULSES == 0
        {
            return Err(IrdaSirError::InvalidConfig);
        }
        Ok(Self {
            engine,
            controller,
            config,
            state: IrdaSirLinkState::Idle,
            tx_pulses: [ScheduledPulse::default(); TX_PULSES],
            tx_len: 0,
            rx_frame_start: None,
            rx_pending_start: None,
            error_count: 0,
        })
    }

    /// Current half-duplex/power state.
    pub const fn state(&self) -> IrdaSirLinkState {
        self.state
    }

    /// Saturating count of fail-closed transport errors since construction.
    ///
    /// Caller misuse and a busy line do not increment this counter; malformed
    /// captures, controller faults, and receive-engine failures do.
    pub const fn error_count(&self) -> u32 {
        self.error_count
    }

    fn record_error(&mut self) {
        self.error_count = self.error_count.saturating_add(1);
    }

    /// This adapter never promotes a profile declaration or simulator to physical support.
    pub const fn support_claim(&self) -> IrdaSirSupportClaim {
        IrdaSirSupportClaim::ProfileDeclaredSoftwareOnly
    }

    /// Start a bounded transmit frame and atomically arm its hardware pulse schedule.
    pub fn start_transmit(
        &mut self,
        frame: &[u8],
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, C::Error>> {
        if self.state != IrdaSirLinkState::Idle {
            return Err(IrdaSirError::InvalidState);
        }
        if frame.is_empty() || frame.len() > TX_PULSES {
            return Err(IrdaSirError::FrameTooLarge);
        }
        let rx_idle = self
            .config
            .rx_idle_level()
            .ok_or(IrdaSirError::InvalidConfig)?;
        let line_idle = self
            .controller
            .line_idle(
                self.config.timer,
                self.config.rx_capture_channel,
                self.config.rx_pin,
                rx_idle,
                bounds,
            )
            .map_err(IrdaSirError::Controller)?;
        if !line_idle {
            return Err(IrdaSirError::LineBusy);
        }
        let bit_ticks = self.config.timing.bit_ticks() as u64;
        let frame_ticks = (frame.len() as u64)
            .checked_mul(10)
            .and_then(|bits| bits.checked_mul(bit_ticks))
            .ok_or(IrdaSirError::CounterOverflow)?;
        let frame_start = self.controller.now_ticks();
        let frame_end = frame_start
            .checked_add(frame_ticks)
            .ok_or(IrdaSirError::CounterOverflow)?;
        self.engine.begin_transmit().map_err(IrdaSirError::Engine)?;
        self.tx_len = 0;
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
            let count =
                match self
                    .engine
                    .encode_byte(byte, frame_offset, self.config.timing, &mut encoded)
                {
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
                let previous_end = self.tx_len.checked_sub(1).map(|index| {
                    self.tx_pulses[index].offset_ticks as u64
                        + self.tx_pulses[index].width_ticks as u64
                });
                let pulse_end = pulse.offset_ticks() as u64 + pulse.width_ticks() as u64;
                if pulse.width_ticks() == 0
                    || pulse.offset_ticks() as u64 >= frame_ticks
                    || pulse_end > frame_ticks
                    || previous_end.is_some_and(|end| (pulse.offset_ticks() as u64) < end)
                {
                    self.engine.reset();
                    self.clear_tx();
                    return Err(IrdaSirError::MalformedCapture);
                }
                self.tx_pulses[self.tx_len] = ScheduledPulse {
                    offset_ticks: pulse.offset_ticks(),
                    width_ticks: pulse.width_ticks(),
                };
                self.tx_len += 1;
            }
        }
        if self.tx_len == 0 {
            self.engine.reset();
            self.clear_tx();
            return Err(IrdaSirError::MalformedCapture);
        }
        if let Err(error) = self.controller.set_tx_idle(
            self.config.timer,
            self.config.tx_pin,
            self.config.tx_idle_level(),
            bounds,
        ) {
            self.engine.reset();
            self.clear_tx();
            let _ = self.controller.abort(
                self.config.timer,
                self.config.rx_capture_channel,
                self.config.tx_compare_channel,
                self.config.tx_pin,
                self.config.tx_idle_level(),
                bounds,
            );
            self.state = IrdaSirLinkState::Fault;
            return Err(IrdaSirError::Controller(error));
        }
        if let Err(error) = self.controller.schedule_tx_frame(TxFrameSchedule {
            timer: self.config.timer,
            compare_channel: self.config.tx_compare_channel,
            tx_pin: self.config.tx_pin,
            active_level: self.config.tx_active_level,
            frame_start_ticks: frame_start,
            frame_end_ticks: frame_end,
            pulses: &self.tx_pulses[..self.tx_len],
            bounds,
        }) {
            self.engine.reset();
            self.clear_tx();
            let _ = self.controller.abort(
                self.config.timer,
                self.config.rx_capture_channel,
                self.config.tx_compare_channel,
                self.config.tx_pin,
                self.config.tx_idle_level(),
                bounds,
            );
            self.state = IrdaSirLinkState::Fault;
            return Err(IrdaSirError::Controller(error));
        }
        self.state = IrdaSirLinkState::Transmitting;
        Ok(())
    }

    /// Poll the hardware completion flag and return the engine to idle after TX.
    pub fn poll_transmit(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<bool, IrdaSirError<E::Error, C::Error>> {
        if self.state != IrdaSirLinkState::Transmitting {
            return Err(IrdaSirError::InvalidState);
        }
        let complete = match self
            .controller
            .tx_complete(self.config.timer, self.config.tx_compare_channel)
        {
            Ok(complete) => complete,
            Err(error) => {
                let _ = self.fault(bounds);
                return Err(IrdaSirError::Controller(error));
            }
        };
        if !complete {
            return Ok(false);
        }
        if let Err(error) = self.engine.finish_transmit() {
            let _ = self.fault(bounds);
            return Err(IrdaSirError::Engine(error));
        }
        self.clear_tx();
        self.state = IrdaSirLinkState::Idle;
        Ok(true)
    }

    /// Begin receive only when the configured physical input is at its idle level.
    pub fn begin_receive(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, C::Error>> {
        if self.state != IrdaSirLinkState::Idle {
            return Err(IrdaSirError::InvalidState);
        }
        let idle = self
            .config
            .rx_idle_level()
            .ok_or(IrdaSirError::InvalidConfig)?;
        let line_idle = self
            .controller
            .line_idle(
                self.config.timer,
                self.config.rx_capture_channel,
                self.config.rx_pin,
                idle,
                bounds,
            )
            .map_err(IrdaSirError::Controller)?;
        if !line_idle {
            return Err(IrdaSirError::LineBusy);
        }
        self.engine.begin_receive().map_err(IrdaSirError::Engine)?;
        self.rx_frame_start = None;
        self.rx_pending_start = None;
        self.state = IrdaSirLinkState::Receiving;
        Ok(())
    }

    /// Poll one hardware timer edge; return false when the bounded poll has no edge.
    pub fn poll_receive_edge(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<bool, IrdaSirError<E::Error, C::Error>> {
        if self.state != IrdaSirLinkState::Receiving {
            return Err(IrdaSirError::InvalidState);
        }
        let edge = match self.controller.capture_rx_edge(
            self.config.timer,
            self.config.rx_capture_channel,
            bounds,
        ) {
            Ok(Some(edge)) => edge,
            Ok(None) => return Ok(false),
            Err(error) => {
                let _ = self.fault(bounds);
                return Err(IrdaSirError::Controller(error));
            }
        };
        self.capture_receive_edge(edge, bounds).map(|()| true)
    }

    /// Accept an edge delivered by an ISR or a timer-capture poll.
    pub fn capture_receive_edge(
        &mut self,
        edge: CapturedEdge,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, C::Error>> {
        if self.state != IrdaSirLinkState::Receiving {
            return Err(IrdaSirError::InvalidState);
        }
        let inactive_edge = match self.config.rx_active_edge {
            InterruptEdge::Falling => InterruptEdge::Rising,
            InterruptEdge::Rising => InterruptEdge::Falling,
            InterruptEdge::Both => {
                let _ = self.fault(bounds);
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
    pub fn finish_receive(
        &mut self,
        expected_bytes: usize,
    ) -> Result<&[u8], IrdaSirError<E::Error, C::Error>> {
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
        let now = self.controller.now_ticks();
        if now < frame_start {
            self.abort_receive();
            return Err(IrdaSirError::CounterRegression);
        }
        let elapsed = now - frame_start;
        if elapsed > u32::MAX as u64 {
            self.abort_receive();
            return Err(IrdaSirError::CounterOverflow);
        }
        let result = self
            .engine
            .finish_receive(expected_bytes, elapsed as u32, self.config.timing);
        if result.is_err() {
            self.error_count = self.error_count.saturating_add(1);
        }
        self.rx_frame_start = None;
        self.rx_pending_start = None;
        self.state = IrdaSirLinkState::Idle;
        result.map_err(IrdaSirError::Engine)
    }

    /// Suspend transport, cancel hardware work, and discard partial TX/RX state.
    pub fn suspend(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, C::Error>> {
        self.engine.reset();
        self.clear_tx();
        self.rx_frame_start = None;
        self.rx_pending_start = None;
        if let Err(error) = self.controller.abort(
            self.config.timer,
            self.config.rx_capture_channel,
            self.config.tx_compare_channel,
            self.config.tx_pin,
            self.config.tx_idle_level(),
            bounds,
        ) {
            self.record_error();
            self.state = IrdaSirLinkState::Fault;
            return Err(IrdaSirError::Controller(error));
        }
        self.state = IrdaSirLinkState::Suspended;
        Ok(())
    }

    /// Resume from suspend with a fresh idle half-duplex session.
    pub fn resume(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, C::Error>> {
        if self.state != IrdaSirLinkState::Suspended {
            return Err(IrdaSirError::InvalidState);
        }
        self.controller
            .set_tx_idle(
                self.config.timer,
                self.config.tx_pin,
                self.config.tx_idle_level(),
                bounds,
            )
            .map_err(IrdaSirError::Controller)?;
        self.engine.reset();
        self.state = IrdaSirLinkState::Idle;
        Ok(())
    }

    /// Latch a hardware fault, reset the pulse engine, and cancel timer work.
    pub fn fault(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, C::Error>> {
        self.record_error();
        self.engine.reset();
        self.clear_tx();
        self.rx_frame_start = None;
        self.rx_pending_start = None;
        if let Err(error) = self.controller.abort(
            self.config.timer,
            self.config.rx_capture_channel,
            self.config.tx_compare_channel,
            self.config.tx_pin,
            self.config.tx_idle_level(),
            bounds,
        ) {
            self.state = IrdaSirLinkState::Fault;
            return Err(IrdaSirError::Controller(error));
        }
        self.state = IrdaSirLinkState::Fault;
        Ok(())
    }

    /// Recover from a latched fault into a fresh idle session.
    pub fn recover_from_fault(
        &mut self,
        bounds: OperationBounds,
    ) -> Result<(), IrdaSirError<E::Error, C::Error>> {
        if self.state != IrdaSirLinkState::Fault {
            return Err(IrdaSirError::InvalidState);
        }
        if let Err(error) = self.controller.set_tx_idle(
            self.config.timer,
            self.config.tx_pin,
            self.config.tx_idle_level(),
            bounds,
        ) {
            self.record_error();
            return Err(IrdaSirError::Controller(error));
        }
        self.engine.reset();
        self.state = IrdaSirLinkState::Idle;
        Ok(())
    }

    fn abort_receive(&mut self) {
        self.record_error();
        self.engine.reset();
        self.rx_frame_start = None;
        self.rx_pending_start = None;
        self.state = IrdaSirLinkState::Idle;
    }

    fn clear_tx(&mut self) {
        self.tx_pulses = [ScheduledPulse::default(); TX_PULSES];
        self.tx_len = 0;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use helmet_hal::platform::{
        ComponentIdentity, DeviceDescriptor, HARDWARE_PROFILE_SCHEMA_VERSION,
    };
    use std::vec;
    use std::vec::Vec;

    const REQUIRED: CapabilitySet = CapabilitySet::EMPTY
        .with(PlatformCapability::IrdaSir)
        .with(PlatformCapability::TimerCapture)
        .with(PlatformCapability::TimerOutput)
        .with(PlatformCapability::GpioOutput);

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    struct TestPulse {
        offset: u32,
        width: u16,
    }

    impl SirPulse for TestPulse {
        fn empty() -> Self {
            Self {
                offset: 0,
                width: 0,
            }
        }

        fn from_capture(offset_ticks: u32, width_ticks: u16) -> Self {
            Self {
                offset: offset_ticks,
                width: width_ticks,
            }
        }

        fn offset_ticks(self) -> u32 {
            self.offset
        }

        fn width_ticks(self) -> u16 {
            self.width
        }
    }

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    struct TestTiming {
        frequency: u32,
        bit: u16,
        pulse_offset: u16,
        timeout: u32,
    }

    impl SirTimingProfile for TestTiming {
        fn is_valid(self) -> bool {
            self.frequency > 0 && self.bit > 0 && self.pulse_offset > 0 && self.timeout > 0
        }

        fn timer_frequency_hz(self) -> u32 {
            self.frequency
        }

        fn bit_ticks(self) -> u16 {
            self.bit
        }

        fn pulse_offset_ticks(self) -> u16 {
            self.pulse_offset
        }

        fn frame_timeout_ticks(self) -> u32 {
            self.timeout
        }
    }

    #[derive(Debug, Eq, PartialEq)]
    enum TestEngineError {
        InvalidState,
        Timeout,
    }

    struct TestEngine {
        tx: bool,
        rx: bool,
        pulses: usize,
        last_pulse: Option<TestPulse>,
        frame: [u8; 2],
    }

    impl TestEngine {
        fn new() -> Self {
            Self {
                tx: false,
                rx: false,
                pulses: 0,
                last_pulse: None,
                frame: [0xA5, 0x5A],
            }
        }
    }

    impl SirPulseEngine for TestEngine {
        type Pulse = TestPulse;
        type Timing = TestTiming;
        type Error = TestEngineError;

        fn begin_transmit(&mut self) -> Result<(), Self::Error> {
            if self.tx || self.rx {
                return Err(TestEngineError::InvalidState);
            }
            self.tx = true;
            Ok(())
        }

        fn encode_byte(
            &self,
            _byte: u8,
            frame_offset_ticks: u32,
            timing: Self::Timing,
            output: &mut [Self::Pulse; 10],
        ) -> Result<usize, Self::Error> {
            output[0] = TestPulse {
                offset: frame_offset_ticks.saturating_add(u32::from(timing.pulse_offset_ticks())),
                width: 10,
            };
            Ok(1)
        }

        fn finish_transmit(&mut self) -> Result<(), Self::Error> {
            if !self.tx {
                return Err(TestEngineError::InvalidState);
            }
            self.tx = false;
            Ok(())
        }

        fn begin_receive(&mut self) -> Result<(), Self::Error> {
            if self.tx || self.rx {
                return Err(TestEngineError::InvalidState);
            }
            self.rx = true;
            self.pulses = 0;
            self.last_pulse = None;
            Ok(())
        }

        fn capture_rx(&mut self, pulse: Self::Pulse) -> Result<(), Self::Error> {
            if !self.rx {
                return Err(TestEngineError::InvalidState);
            }
            self.pulses += 1;
            self.last_pulse = Some(pulse);
            Ok(())
        }

        fn finish_receive(
            &mut self,
            expected_bytes: usize,
            elapsed_ticks: u32,
            timing: Self::Timing,
        ) -> Result<&[u8], Self::Error> {
            if !self.rx || expected_bytes > self.frame.len() {
                return Err(TestEngineError::InvalidState);
            }
            self.rx = false;
            if elapsed_ticks > timing.frame_timeout_ticks() {
                self.pulses = 0;
                self.last_pulse = None;
                return Err(TestEngineError::Timeout);
            }
            Ok(&self.frame[..expected_bytes])
        }

        fn reset(&mut self) {
            self.tx = false;
            self.rx = false;
            self.pulses = 0;
            self.last_pulse = None;
        }
    }

    #[derive(Debug, Eq, PartialEq)]
    enum TestControllerError {
        CaptureOverrun,
    }

    struct TestController {
        frequency: u32,
        now: u64,
        line_is_idle: bool,
        capture_overrun: bool,
        tx_is_complete: bool,
        scheduled: Vec<ScheduledPulse>,
        frame_start: u64,
        frame_end: u64,
        captured: Vec<CapturedEdge>,
        idle_writes: usize,
        aborts: usize,
    }

    impl TestController {
        fn new() -> Self {
            Self {
                frequency: 16_000_000,
                now: 1_000,
                line_is_idle: true,
                capture_overrun: false,
                tx_is_complete: false,
                scheduled: Vec::new(),
                frame_start: 0,
                frame_end: 0,
                captured: Vec::new(),
                idle_writes: 0,
                aborts: 0,
            }
        }
    }

    impl IrdaSirController for TestController {
        type Error = TestControllerError;

        fn timer_frequency_hz(&self) -> u32 {
            self.frequency
        }

        fn now_ticks(&self) -> u64 {
            self.now
        }

        fn line_idle(
            &mut self,
            _timer: TimerId,
            _rx_channel: TimerChannel,
            _rx_pin: PinId,
            _idle_level: DigitalLevel,
            _bounds: OperationBounds,
        ) -> Result<bool, Self::Error> {
            Ok(self.line_is_idle)
        }

        fn set_tx_idle(
            &mut self,
            _timer: TimerId,
            _tx_pin: PinId,
            _idle_level: DigitalLevel,
            _bounds: OperationBounds,
        ) -> Result<(), Self::Error> {
            self.idle_writes += 1;
            Ok(())
        }

        fn schedule_tx_frame(&mut self, schedule: TxFrameSchedule<'_>) -> Result<(), Self::Error> {
            self.frame_start = schedule.frame_start_ticks;
            self.frame_end = schedule.frame_end_ticks;
            self.scheduled = schedule.pulses.to_vec();
            Ok(())
        }

        fn tx_complete(
            &mut self,
            _timer: TimerId,
            _compare_channel: TimerChannel,
        ) -> Result<bool, Self::Error> {
            Ok(self.tx_is_complete)
        }

        fn capture_rx_edge(
            &mut self,
            _timer: TimerId,
            _capture_channel: TimerChannel,
            _bounds: OperationBounds,
        ) -> Result<Option<CapturedEdge>, Self::Error> {
            if self.capture_overrun {
                return Err(TestControllerError::CaptureOverrun);
            }
            if self.captured.is_empty() {
                return Ok(None);
            }
            Ok(Some(self.captured.remove(0)))
        }

        fn abort(
            &mut self,
            _timer: TimerId,
            _capture_channel: TimerChannel,
            _compare_channel: TimerChannel,
            _tx_pin: PinId,
            _idle_level: DigitalLevel,
            _bounds: OperationBounds,
        ) -> Result<(), Self::Error> {
            self.aborts += 1;
            Ok(())
        }
    }

    fn config() -> IrdaSirHardwareConfig<'static, TestTiming> {
        IrdaSirHardwareConfig {
            device_instance_id: "irda0",
            timer: TimerId(1),
            rx_capture_channel: TimerChannel(0),
            tx_compare_channel: TimerChannel(1),
            rx_pin: PinId(2),
            tx_pin: PinId(3),
            timer_frequency_hz: 16_000_000,
            tx_active_level: DigitalLevel::Low,
            rx_active_edge: InterruptEdge::Falling,
            timing: TestTiming {
                frequency: 16_000_000,
                bit: 139,
                pulse_offset: 61,
                timeout: 20_000,
            },
        }
    }

    fn make_adapter(
        controller: TestController,
    ) -> IrdaSirHardwareAdapter<'static, TestEngine, TestController, 32> {
        let device = DeviceDescriptor {
            instance_id: "irda0",
            role: IRDA_SIR_DEVICE_ROLE,
            identity: ComponentIdentity {
                vendor: "Example",
                model: "SIR controller",
                revision: Some("A"),
            },
            driver_id: "test-irda-sir",
            driver_version: "test",
            required_capabilities: REQUIRED,
        };
        let profile = HardwareProfile {
            schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
            profile_id: "test-profile",
            board: ComponentIdentity {
                vendor: "Example",
                model: "test-board",
                revision: Some("A"),
            },
            processor: ComponentIdentity {
                vendor: "Example",
                model: "test-mcu",
                revision: Some("A"),
            },
            capabilities: REQUIRED,
            devices: core::slice::from_ref(&device),
        };
        IrdaSirHardwareAdapter::new(&profile, config(), TestEngine::new(), controller)
            .expect("profile and timing are valid")
    }

    fn bounds() -> OperationBounds {
        OperationBounds::new(1, 100).expect("valid operation bounds")
    }

    #[test]
    fn adapter_schedules_complete_tx_in_hardware_and_never_claims_physical() {
        let mut adapter = make_adapter(TestController::new());
        assert_eq!(
            adapter.support_claim(),
            IrdaSirSupportClaim::ProfileDeclaredSoftwareOnly
        );
        adapter
            .start_transmit(&[0x55], bounds())
            .expect("TX starts");
        assert_eq!(adapter.state(), IrdaSirLinkState::Transmitting);
        assert_eq!(adapter.controller.scheduled.len(), 1);
        assert_eq!(adapter.controller.scheduled[0].offset_ticks, 61);
        assert_eq!(adapter.controller.scheduled[0].width_ticks, 10);
        adapter.controller.tx_is_complete = true;
        assert!(adapter.poll_transmit(bounds()).expect("TX completes"));
        assert_eq!(adapter.state(), IrdaSirLinkState::Idle);
    }

    #[test]
    fn selected_device_must_declare_the_exact_timer_route() {
        let device_capabilities = CapabilitySet::EMPTY
            .with(PlatformCapability::IrdaSir)
            .with(PlatformCapability::TimerCapture)
            .with(PlatformCapability::GpioOutput);
        let device = DeviceDescriptor {
            instance_id: "irda0",
            role: IRDA_SIR_DEVICE_ROLE,
            identity: ComponentIdentity {
                vendor: "Example",
                model: "SIR controller",
                revision: Some("A"),
            },
            driver_id: "test-irda-sir",
            driver_version: "test",
            required_capabilities: device_capabilities,
        };
        let profile = HardwareProfile {
            schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
            profile_id: "test-profile",
            board: ComponentIdentity {
                vendor: "Example",
                model: "test-board",
                revision: Some("A"),
            },
            processor: ComponentIdentity {
                vendor: "Example",
                model: "test-mcu",
                revision: Some("A"),
            },
            capabilities: REQUIRED,
            devices: core::slice::from_ref(&device),
        };
        let result = IrdaSirHardwareAdapter::<TestEngine, TestController, 32>::new(
            &profile,
            config(),
            TestEngine::new(),
            TestController::new(),
        );
        assert!(matches!(
            result,
            Err(IrdaSirError::DeviceCapabilitiesMissing)
        ));
    }

    #[test]
    fn timer_frequency_must_match_the_selected_timing_profile() {
        let device = DeviceDescriptor {
            instance_id: "irda0",
            role: IRDA_SIR_DEVICE_ROLE,
            identity: ComponentIdentity {
                vendor: "Example",
                model: "SIR controller",
                revision: Some("A"),
            },
            driver_id: "test-irda-sir",
            driver_version: "test",
            required_capabilities: REQUIRED,
        };
        let profile = HardwareProfile {
            schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
            profile_id: "test-profile",
            board: ComponentIdentity {
                vendor: "Example",
                model: "test-board",
                revision: Some("A"),
            },
            processor: ComponentIdentity {
                vendor: "Example",
                model: "test-mcu",
                revision: Some("A"),
            },
            capabilities: REQUIRED,
            devices: core::slice::from_ref(&device),
        };
        let mut controller = TestController::new();
        controller.frequency = 8_000_000;
        let result = IrdaSirHardwareAdapter::<TestEngine, TestController, 32>::new(
            &profile,
            config(),
            TestEngine::new(),
            controller,
        );
        assert!(matches!(result, Err(IrdaSirError::TimerFrequencyMismatch)));
    }

    #[test]
    fn receive_pulses_are_aligned_to_the_profile_frame_origin() {
        let mut controller = TestController::new();
        controller.captured = vec![
            CapturedEdge {
                counter_ticks: 1_061,
                edge: InterruptEdge::Falling,
            },
            CapturedEdge {
                counter_ticks: 1_071,
                edge: InterruptEdge::Rising,
            },
        ];
        controller.now = 2_390;
        let mut adapter = make_adapter(controller);
        adapter.begin_receive(bounds()).expect("RX begins");
        adapter.poll_receive_edge(bounds()).expect("active edge");
        adapter.poll_receive_edge(bounds()).expect("inactive edge");
        let frame = adapter.finish_receive(1).expect("complete frame");
        assert_eq!(frame, &[0xA5]);
        assert_eq!(
            adapter.engine.last_pulse,
            Some(TestPulse {
                offset: 61,
                width: 10,
            })
        );
    }

    #[test]
    fn malformed_edges_and_suspend_discard_partial_receive_state() {
        let mut adapter = make_adapter(TestController::new());
        adapter.begin_receive(bounds()).expect("RX begins");
        adapter
            .capture_receive_edge(
                CapturedEdge {
                    counter_ticks: 1_061,
                    edge: InterruptEdge::Falling,
                },
                bounds(),
            )
            .expect("first edge");
        assert_eq!(
            adapter.capture_receive_edge(
                CapturedEdge {
                    counter_ticks: 1_071,
                    edge: InterruptEdge::Falling,
                },
                bounds()
            ),
            Err(IrdaSirError::MalformedCapture)
        );
        assert_eq!(adapter.state(), IrdaSirLinkState::Idle);
        assert_eq!(adapter.error_count(), 1);
        assert_eq!(adapter.rx_frame_start, None);
        assert_eq!(adapter.rx_pending_start, None);
        assert!(!adapter.engine.rx);
        assert_eq!(adapter.engine.pulses, 0);
        adapter
            .begin_receive(bounds())
            .expect("RX restarts after malformed frame");
        adapter.suspend(bounds()).expect("suspend cancels capture");
        assert_eq!(adapter.state(), IrdaSirLinkState::Suspended);
        adapter.resume(bounds()).expect("resume starts fresh");
        assert_eq!(adapter.state(), IrdaSirLinkState::Idle);
    }

    #[test]
    fn frame_timeout_discards_partial_receive_state() {
        let mut adapter = make_adapter(TestController::new());
        adapter.begin_receive(bounds()).expect("RX begins");
        adapter
            .capture_receive_edge(
                CapturedEdge {
                    counter_ticks: 1_061,
                    edge: InterruptEdge::Falling,
                },
                bounds(),
            )
            .expect("frame start edge");
        adapter
            .capture_receive_edge(
                CapturedEdge {
                    counter_ticks: 1_087,
                    edge: InterruptEdge::Rising,
                },
                bounds(),
            )
            .expect("complete the captured pulse");
        adapter.controller.now = 21_001;

        assert_eq!(
            adapter.finish_receive(1),
            Err(IrdaSirError::Engine(TestEngineError::Timeout))
        );
        assert_eq!(adapter.state(), IrdaSirLinkState::Idle);
        assert_eq!(adapter.error_count(), 1);
        assert!(!adapter.engine.rx);
        assert_eq!(adapter.engine.pulses, 0);
        assert_eq!(adapter.engine.last_pulse, None);
    }

    #[test]
    fn controller_capture_overrun_faults_and_aborts_partial_frame() {
        let mut controller = TestController::new();
        controller.capture_overrun = true;
        let mut adapter = make_adapter(controller);
        adapter.begin_receive(bounds()).expect("RX begins");

        assert_eq!(
            adapter.poll_receive_edge(bounds()),
            Err(IrdaSirError::Controller(
                TestControllerError::CaptureOverrun
            ))
        );
        assert_eq!(adapter.state(), IrdaSirLinkState::Fault);
        assert_eq!(adapter.controller.aborts, 1);
        assert_eq!(adapter.error_count(), 1);
    }

    #[test]
    fn busy_line_blocks_tx_and_rx() {
        let mut controller = TestController::new();
        controller.line_is_idle = false;
        let mut adapter = make_adapter(controller);
        assert_eq!(
            adapter.start_transmit(&[0x55], bounds()),
            Err(IrdaSirError::LineBusy)
        );
        assert_eq!(adapter.begin_receive(bounds()), Err(IrdaSirError::LineBusy));
        assert_eq!(adapter.state(), IrdaSirLinkState::Idle);
    }
}
