//! Bounded, hardware-independent IrDA SIR pulse engine.
//!
//! The module models UART-style 8N1 bit cells as SIR pulses. It deliberately
//! contains no GPIO, TIMER, GPIOTE, PPI, UARTE, clock, or transceiver access.
//! Platform code supplies captured pulse edges and consumes scheduled pulses.
//! A successful receive returns one complete byte frame; partial frames never
//! escape this module.

/// Candidate 115.2 kbit/s profile on a 16 MHz timer (62.5 ns/tick).
///
/// The 139-tick cell is 8.6875 us and the 26-tick TX pulse is 1.625 us.
/// These are software timing parameters derived from ADR 0011, not measured
/// hardware conformance or a selected-transceiver guarantee.
pub const SIR_115200_16MHZ: TimingProfile = TimingProfile {
    timer_frequency_hz: 16_000_000,
    bit_ticks: 139,
    pulse_offset_ticks: 61,
    tx_pulse_width_ticks: 26,
    rx_window_early_ticks: 6,
    rx_window_late_ticks: 6,
    rx_pulse_min_ticks: 28,
    rx_pulse_max_ticks: 48,
    frame_timeout_ticks: 1_000_000,
};

/// Explicit integer timing parameters for one SIR profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TimingProfile {
    /// Required hardware timer counter frequency in ticks per second.
    pub timer_frequency_hz: u32,
    /// Duration of one encoded UART bit cell.
    pub bit_ticks: u16,
    /// TX pulse offset from the beginning of a zero bit cell.
    pub pulse_offset_ticks: u16,
    /// TX pulse width.
    pub tx_pulse_width_ticks: u16,
    /// Allowed RX leading-edge error before the nominal pulse position.
    pub rx_window_early_ticks: u16,
    /// Allowed RX leading-edge error after the nominal pulse position.
    pub rx_window_late_ticks: u16,
    /// Minimum accepted RX pulse width in timer ticks.
    pub rx_pulse_min_ticks: u16,
    /// Maximum accepted RX pulse width in timer ticks.
    pub rx_pulse_max_ticks: u16,
    /// Maximum allowed elapsed ticks for one bounded receive frame.
    pub frame_timeout_ticks: u32,
}

impl TimingProfile {
    /// Reject profiles that could overflow, place pulses outside a cell, or
    /// accept impossible pulse-width ranges.
    pub const fn validate(self) -> Result<(), SirError> {
        if self.timer_frequency_hz == 0
            || self.bit_ticks == 0
            || self.tx_pulse_width_ticks == 0
            || self.rx_pulse_min_ticks == 0
            || self.rx_pulse_min_ticks > self.rx_pulse_max_ticks
            || self.frame_timeout_ticks == 0
            || self.pulse_offset_ticks as u32 + self.tx_pulse_width_ticks as u32
                > self.bit_ticks as u32
            || self.pulse_offset_ticks < self.rx_window_early_ticks
            || self.pulse_offset_ticks as u32 + self.rx_window_late_ticks as u32
                >= self.bit_ticks as u32
        {
            return Err(SirError::InvalidTiming);
        }
        Ok(())
    }
}

/// One captured or scheduled optical pulse, relative to the frame start.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Pulse {
    /// Leading-edge timestamp relative to the frame start.
    pub offset_ticks: u32,
    /// Pulse width measured by the capture adapter.
    pub width_ticks: u16,
}

/// Link state enforcing half-duplex operation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LinkState {
    /// No TX or RX frame is active.
    Idle,
    /// The transmitter owns the optical channel.
    Transmitting,
    /// The receiver is collecting one bounded frame.
    Receiving,
}

/// Fail-closed errors from timing, buffering, and frame handling.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SirError {
    /// Timing profile is internally inconsistent.
    InvalidTiming,
    /// Operation is not valid in the current half-duplex state.
    InvalidState,
    /// Fixed-capacity capture or output storage was exhausted.
    BufferOverflow,
    /// Pulse ordering, width, position, framing, or count is invalid.
    MalformedFrame,
    /// The receive deadline expired before frame completion.
    Timeout,
    /// Expected frame length is zero or exceeds fixed output capacity.
    InvalidFrameLength,
}

/// Fixed-capacity pulse capture buffer. Overflow invalidates the entire frame.
pub struct PulseBuffer<const N: usize> {
    pulses: [Option<Pulse>; N],
    len: usize,
    overflowed: bool,
}

impl<const N: usize> PulseBuffer<N> {
    /// Create an empty capture buffer.
    pub const fn new() -> Self {
        Self {
            pulses: [None; N],
            len: 0,
            overflowed: false,
        }
    }

    /// Append a pulse in timestamp order. On overflow, discard all captured
    /// pulses and latch the overflow until clear is called.
    pub fn push(&mut self, pulse: Pulse) -> Result<(), SirError> {
        if self.overflowed {
            return Err(SirError::BufferOverflow);
        }
        if self.len > 0 {
            let previous = self.pulses[self.len - 1].ok_or(SirError::MalformedFrame)?;
            if pulse.offset_ticks <= previous.offset_ticks {
                self.clear();
                self.overflowed = true;
                return Err(SirError::MalformedFrame);
            }
        }
        if self.len == N {
            self.clear();
            self.overflowed = true;
            return Err(SirError::BufferOverflow);
        }
        self.pulses[self.len] = Some(pulse);
        self.len += 1;
        Ok(())
    }

    /// Borrow the captured pulses, or fail if overflow invalidated the frame.
    pub fn as_slice(&self) -> Result<&[Option<Pulse>; N], SirError> {
        if self.overflowed {
            return Err(SirError::BufferOverflow);
        }
        Ok(&self.pulses)
    }

    /// Number of captured pulses.
    pub const fn len(&self) -> usize {
        self.len
    }

    /// Whether no pulses are currently buffered.
    pub const fn is_empty(&self) -> bool {
        self.len == 0
    }

    /// Clear all capture state, including a latched overflow.
    pub fn clear(&mut self) {
        self.pulses = [None; N];
        self.len = 0;
        self.overflowed = false;
    }
}

impl<const N: usize> Default for PulseBuffer<N> {
    fn default() -> Self {
        Self::new()
    }
}

/// Fixed-capacity completed frame storage.
pub struct FrameBuffer<const N: usize> {
    bytes: [u8; N],
    len: usize,
}

impl<const N: usize> FrameBuffer<N> {
    /// Create an empty frame buffer.
    pub const fn new() -> Self {
        Self {
            bytes: [0; N],
            len: 0,
        }
    }

    /// Clear the buffer so no partial or stale frame can be observed.
    pub fn clear(&mut self) {
        self.bytes.fill(0);
        self.len = 0;
    }

    /// Borrow only the bytes in the last successfully completed frame.
    pub fn as_slice(&self) -> &[u8] {
        &self.bytes[..self.len]
    }
}

impl<const N: usize> Default for FrameBuffer<N> {
    fn default() -> Self {
        Self::new()
    }
}

/// Counters for observable link faults and suppressed transmit echo.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct SirCounters {
    /// Malformed or out-of-window pulse/frame observations.
    pub malformed_frames: u32,
    /// Receive-buffer overflows.
    pub capture_overruns: u32,
    /// Receive deadline expirations.
    pub timeouts: u32,
    /// RX pulses ignored while TX owns the half-duplex channel.
    pub suppressed_echo_pulses: u32,
    /// Frames successfully decoded and made available to the caller.
    pub completed_frames: u32,
}

/// Encode one byte as an 8N1 SIR bit-cell sequence.
///
/// A zero bit produces one pulse at the configured position; a one bit
/// produces no pulse. The start bit is zero and the stop bit is one.
pub fn encode_byte(
    byte: u8,
    frame_offset_ticks: u32,
    profile: TimingProfile,
    output: &mut [Pulse; 10],
) -> Result<usize, SirError> {
    profile.validate()?;
    let mut count = 0;
    for bit_index in 0..10u32 {
        let is_zero = if bit_index == 0 {
            true
        } else if bit_index == 9 {
            false
        } else {
            byte & (1 << (bit_index - 1)) == 0
        };
        if is_zero {
            let offset = frame_offset_ticks
                .checked_add(bit_index * profile.bit_ticks as u32)
                .and_then(|v| v.checked_add(profile.pulse_offset_ticks as u32))
                .ok_or(SirError::InvalidTiming)?;
            output[count] = Pulse {
                offset_ticks: offset,
                width_ticks: profile.tx_pulse_width_ticks,
            };
            count += 1;
        }
    }
    Ok(count)
}

/// Decode a complete fixed-length byte frame from sorted RX pulse edges.
///
/// The caller supplies the expected byte count from its bounded framing
/// context. Pulses outside a bit-cell window, duplicate edges, invalid widths,
/// a missing start pulse, or a pulse in a stop/one bit reject the whole frame.
pub fn decode_frame<'a, const N: usize>(
    frame_start_ticks: u32,
    expected_bytes: usize,
    pulses: &[Pulse],
    profile: TimingProfile,
    output: &'a mut FrameBuffer<N>,
) -> Result<&'a [u8], SirError> {
    output.clear();
    profile.validate()?;
    if expected_bytes == 0 || expected_bytes > N {
        return Err(SirError::InvalidFrameLength);
    }
    let bit_ticks = profile.bit_ticks as u32;
    let frame_bits = expected_bytes
        .checked_mul(10)
        .ok_or(SirError::InvalidFrameLength)?;
    let mut cursor = 0usize;

    for byte_index in 0..expected_bytes {
        let mut byte = 0u8;
        for bit_index in 0..10usize {
            let absolute_bit = byte_index * 10 + bit_index;
            let nominal = (absolute_bit as u32)
                .checked_mul(bit_ticks)
                .and_then(|v| v.checked_add(profile.pulse_offset_ticks as u32))
                .and_then(|v| v.checked_add(frame_start_ticks))
                .ok_or(SirError::InvalidTiming)?;
            let lower = nominal.saturating_sub(profile.rx_window_early_ticks as u32);
            let upper = nominal.saturating_add(profile.rx_window_late_ticks as u32);

            if cursor < pulses.len() && pulses[cursor].offset_ticks < lower {
                output.clear();
                return Err(SirError::MalformedFrame);
            }
            let present = if cursor < pulses.len() && pulses[cursor].offset_ticks <= upper {
                let pulse = pulses[cursor];
                if pulse.width_ticks < profile.rx_pulse_min_ticks
                    || pulse.width_ticks > profile.rx_pulse_max_ticks
                {
                    output.clear();
                    return Err(SirError::MalformedFrame);
                }
                cursor += 1;
                if cursor < pulses.len() && pulses[cursor].offset_ticks <= upper {
                    output.clear();
                    return Err(SirError::MalformedFrame);
                }
                true
            } else {
                false
            };

            if bit_index == 0 {
                if !present {
                    output.clear();
                    return Err(SirError::MalformedFrame);
                }
            } else if bit_index == 9 {
                if present {
                    output.clear();
                    return Err(SirError::MalformedFrame);
                }
            } else if !present {
                byte |= 1 << (bit_index - 1);
            }
        }
        output.bytes[byte_index] = byte;
    }

    if cursor != pulses.len() || frame_bits == 0 {
        output.clear();
        return Err(SirError::MalformedFrame);
    }
    output.len = expected_bytes;
    Ok(output.as_slice())
}

/// Hardware-independent SIR adapter with bounded RX capture and half-duplex
/// state. Platform code owns timer/GPIO scheduling and supplies pulse captures.
pub struct IrdaSirAdapter<const CAPTURE: usize, const FRAME: usize> {
    state: LinkState,
    capture: PulseBuffer<CAPTURE>,
    frame: FrameBuffer<FRAME>,
    counters: SirCounters,
}

impl<const CAPTURE: usize, const FRAME: usize> IrdaSirAdapter<CAPTURE, FRAME> {
    /// Create an idle adapter with empty bounded buffers.
    pub const fn new() -> Self {
        Self {
            state: LinkState::Idle,
            capture: PulseBuffer::new(),
            frame: FrameBuffer::new(),
            counters: SirCounters {
                malformed_frames: 0,
                capture_overruns: 0,
                timeouts: 0,
                suppressed_echo_pulses: 0,
                completed_frames: 0,
            },
        }
    }

    /// Current half-duplex state.
    pub const fn state(&self) -> LinkState {
        self.state
    }

    /// Current fault/echo counters.
    pub const fn counters(&self) -> SirCounters {
        self.counters
    }

    /// Enter transmit mode; RX cannot run concurrently.
    pub fn begin_transmit(&mut self) -> Result<(), SirError> {
        if self.state != LinkState::Idle {
            return Err(SirError::InvalidState);
        }
        self.capture.clear();
        self.frame.clear();
        self.state = LinkState::Transmitting;
        Ok(())
    }

    /// Complete transmit and return to idle.
    pub fn finish_transmit(&mut self) -> Result<(), SirError> {
        if self.state != LinkState::Transmitting {
            return Err(SirError::InvalidState);
        }
        self.state = LinkState::Idle;
        Ok(())
    }

    /// Begin a fresh receive frame.
    pub fn begin_receive(&mut self) -> Result<(), SirError> {
        if self.state != LinkState::Idle {
            return Err(SirError::InvalidState);
        }
        self.capture.clear();
        self.frame.clear();
        self.state = LinkState::Receiving;
        Ok(())
    }

    /// Supply one captured RX pulse. Transmit echo is counted and discarded.
    pub fn capture_rx(&mut self, pulse: Pulse) -> Result<(), SirError> {
        if self.state == LinkState::Transmitting {
            self.counters.suppressed_echo_pulses =
                self.counters.suppressed_echo_pulses.saturating_add(1);
            return Ok(());
        }
        if self.state != LinkState::Receiving {
            return Err(SirError::InvalidState);
        }
        if let Err(error) = self.capture.push(pulse) {
            if error == SirError::BufferOverflow {
                self.counters.capture_overruns = self.counters.capture_overruns.saturating_add(1);
            } else {
                self.counters.malformed_frames = self.counters.malformed_frames.saturating_add(1);
            }
            self.capture.clear();
            self.frame.clear();
            self.state = LinkState::Idle;
            return Err(error);
        }
        Ok(())
    }

    /// Finish RX. Only a fully decoded frame is exposed; every failure clears
    /// partial output and returns the adapter to idle for resynchronization.
    pub fn finish_receive(
        &mut self,
        expected_bytes: usize,
        elapsed_ticks: u32,
        profile: TimingProfile,
    ) -> Result<&[u8], SirError> {
        if self.state != LinkState::Receiving {
            return Err(SirError::InvalidState);
        }
        if elapsed_ticks > profile.frame_timeout_ticks {
            self.counters.timeouts = self.counters.timeouts.saturating_add(1);
            self.capture.clear();
            self.frame.clear();
            self.state = LinkState::Idle;
            return Err(SirError::Timeout);
        }
        let minimum_frame_ticks = (expected_bytes as u32)
            .checked_mul(10)
            .and_then(|bits| bits.checked_mul(profile.bit_ticks as u32))
            .ok_or(SirError::InvalidFrameLength)?;
        if elapsed_ticks < minimum_frame_ticks {
            self.counters.malformed_frames = self.counters.malformed_frames.saturating_add(1);
            self.capture.clear();
            self.frame.clear();
            self.state = LinkState::Idle;
            return Err(SirError::MalformedFrame);
        }
        let mut pulses = [Pulse {
            offset_ticks: 0,
            width_ticks: 0,
        }; CAPTURE];
        let count = self.capture.len();
        let captured = self.capture.as_slice()?;
        for index in 0..count {
            pulses[index] = captured[index].ok_or(SirError::MalformedFrame)?;
        }
        let result = decode_frame(
            0,
            expected_bytes,
            &pulses[..count],
            profile,
            &mut self.frame,
        );
        self.capture.clear();
        self.state = LinkState::Idle;
        match result {
            Ok(frame) => {
                self.counters.completed_frames = self.counters.completed_frames.saturating_add(1);
                Ok(frame)
            }
            Err(error) => {
                self.counters.malformed_frames = self.counters.malformed_frames.saturating_add(1);
                // decode_frame clears the output on every failure before returning.
                Err(error)
            }
        }
    }

    /// Reset the adapter after clock loss, malformed input, or platform reset.
    pub fn reset(&mut self) {
        self.capture.clear();
        self.frame.clear();
        self.state = LinkState::Idle;
    }
}

impl<const CAPTURE: usize, const FRAME: usize> Default for IrdaSirAdapter<CAPTURE, FRAME> {
    fn default() -> Self {
        Self::new()
    }
}

impl helmet_transport_irda_sir::SirPulse for Pulse {
    fn empty() -> Self {
        Self {
            offset_ticks: 0,
            width_ticks: 0,
        }
    }

    fn from_capture(offset_ticks: u32, width_ticks: u16) -> Self {
        Self {
            offset_ticks,
            width_ticks,
        }
    }

    fn offset_ticks(self) -> u32 {
        self.offset_ticks
    }

    fn width_ticks(self) -> u16 {
        self.width_ticks
    }
}

impl helmet_transport_irda_sir::SirTimingProfile for TimingProfile {
    fn is_valid(self) -> bool {
        self.validate().is_ok()
    }

    fn timer_frequency_hz(self) -> u32 {
        self.timer_frequency_hz
    }

    fn bit_ticks(self) -> u16 {
        self.bit_ticks
    }

    fn pulse_offset_ticks(self) -> u16 {
        self.pulse_offset_ticks
    }

    fn frame_timeout_ticks(self) -> u32 {
        self.frame_timeout_ticks
    }
}

impl<const CAPTURE: usize, const FRAME: usize> helmet_transport_irda_sir::SirPulseEngine
    for IrdaSirAdapter<CAPTURE, FRAME>
{
    type Pulse = Pulse;
    type Timing = TimingProfile;
    type Error = SirError;

    fn begin_transmit(&mut self) -> Result<(), Self::Error> {
        IrdaSirAdapter::begin_transmit(self)
    }

    fn encode_byte(
        &self,
        byte: u8,
        frame_offset_ticks: u32,
        timing: Self::Timing,
        output: &mut [Self::Pulse; 10],
    ) -> Result<usize, Self::Error> {
        encode_byte(byte, frame_offset_ticks, timing, output)
    }

    fn finish_transmit(&mut self) -> Result<(), Self::Error> {
        IrdaSirAdapter::finish_transmit(self)
    }

    fn begin_receive(&mut self) -> Result<(), Self::Error> {
        IrdaSirAdapter::begin_receive(self)
    }

    fn capture_rx(&mut self, pulse: Self::Pulse) -> Result<(), Self::Error> {
        IrdaSirAdapter::capture_rx(self, pulse)
    }

    fn finish_receive(
        &mut self,
        expected_bytes: usize,
        elapsed_ticks: u32,
        timing: Self::Timing,
    ) -> Result<&[u8], Self::Error> {
        IrdaSirAdapter::finish_receive(self, expected_bytes, elapsed_ticks, timing)
    }

    fn reset(&mut self) {
        IrdaSirAdapter::reset(self)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn encoded(byte: u8) -> ([Pulse; 10], usize) {
        let mut pulses = [Pulse {
            offset_ticks: 0,
            width_ticks: 0,
        }; 10];
        let count = encode_byte(byte, 0, SIR_115200_16MHZ, &mut pulses).unwrap();
        (pulses, count)
    }

    #[test]
    fn sir_tx_tick_schedule_is_deterministic_and_bounded() {
        let (pulses, count) = encoded(0x55);
        assert_eq!(count, 5);
        assert_eq!(
            pulses[0],
            Pulse {
                offset_ticks: 61,
                width_ticks: 26
            }
        );
        assert_eq!(pulses[1].offset_ticks, 61 + 2 * 139);
        assert_eq!(SIR_115200_16MHZ.validate(), Ok(()));
    }

    #[test]
    fn sir_rx_decode_accepts_declared_jitter_and_rejects_invalid_edges() {
        let (pulses, count) = encoded(0xA5);
        let mut shifted = pulses;
        for pulse in shifted.iter_mut().take(count) {
            pulse.offset_ticks += 3;
            pulse.width_ticks = 35;
        }
        let mut output = FrameBuffer::<2>::new();
        assert_eq!(
            decode_frame(0, 1, &shifted[..count], SIR_115200_16MHZ, &mut output),
            Ok(&[0xA5][..])
        );
        shifted[0].offset_ticks += 100;
        assert_eq!(
            decode_frame(0, 1, &shifted[..count], SIR_115200_16MHZ, &mut output),
            Err(SirError::MalformedFrame)
        );
        assert!(output.as_slice().is_empty());
    }

    #[test]
    fn sir_capture_and_frame_buffers_are_bounded_and_fail_closed() {
        let mut capture = PulseBuffer::<1>::new();
        capture
            .push(Pulse {
                offset_ticks: 1,
                width_ticks: 30,
            })
            .unwrap();
        assert_eq!(
            capture.push(Pulse {
                offset_ticks: 2,
                width_ticks: 30
            }),
            Err(SirError::BufferOverflow)
        );
        assert!(capture.is_empty());
        assert_eq!(capture.as_slice(), Err(SirError::BufferOverflow));
    }

    #[test]
    fn sir_timeout_reset_echo_and_resynchronization_are_deterministic() {
        let mut adapter = IrdaSirAdapter::<16, 4>::new();
        adapter.begin_transmit().unwrap();
        adapter
            .capture_rx(Pulse {
                offset_ticks: 1,
                width_ticks: 30,
            })
            .unwrap();
        assert_eq!(adapter.counters().suppressed_echo_pulses, 1);
        assert_eq!(adapter.begin_receive(), Err(SirError::InvalidState));
        adapter.finish_transmit().unwrap();
        adapter.begin_receive().unwrap();
        assert_eq!(
            adapter.finish_receive(
                1,
                SIR_115200_16MHZ.frame_timeout_ticks + 1,
                SIR_115200_16MHZ
            ),
            Err(SirError::Timeout)
        );
        assert_eq!(adapter.state(), LinkState::Idle);
        adapter.begin_receive().unwrap();
        adapter.reset();
        assert_eq!(adapter.state(), LinkState::Idle);
        adapter.begin_receive().unwrap();
        let (pulses, count) = encoded(0x3C);
        for pulse in pulses.iter().take(count) {
            let mut rx = *pulse;
            rx.width_ticks = 35;
            adapter.capture_rx(rx).unwrap();
        }
        assert_eq!(
            adapter.finish_receive(1, 2000, SIR_115200_16MHZ),
            Ok(&[0x3C][..])
        );
    }

    #[test]
    fn sir_handoff_emits_only_complete_protocol_frames() {
        let mut adapter = IrdaSirAdapter::<16, 4>::new();
        adapter.begin_receive().unwrap();
        let (pulses, count) = encoded(0x12);
        for pulse in pulses.iter().take(count - 1) {
            let mut rx = *pulse;
            rx.width_ticks = 35;
            adapter.capture_rx(rx).unwrap();
        }
        assert_eq!(
            adapter.finish_receive(1, 1000, SIR_115200_16MHZ),
            Err(SirError::MalformedFrame)
        );
        assert!(adapter.frame.as_slice().is_empty());
    }

    #[test]
    fn duplicate_and_out_of_order_edges_discard_the_frame() {
        let mut capture = PulseBuffer::<4>::new();
        capture
            .push(Pulse {
                offset_ticks: 10,
                width_ticks: 30,
            })
            .unwrap();
        assert_eq!(
            capture.push(Pulse {
                offset_ticks: 10,
                width_ticks: 30
            }),
            Err(SirError::MalformedFrame)
        );
        assert!(capture.is_empty());
    }
}
