//! Vendor-neutral contracts for MCU peripherals and board services.
//!
//! Potentially blocking operations accept explicit timeout and transfer bounds.
//! These traits expose project-owned types only; a BSP adapts its vendor HAL at
//! this boundary and advertises only facilities it can actually provide.

use crate::bus::OperationBounds;

/// Explicit clock-domain conversion and strict monotonic timestamp observation.
#[path = "timebase.rs"]
pub mod timebase;

/// Failure returned by a peripheral adapter.
#[derive(Debug, Eq, PartialEq)]
pub enum PeripheralError<E> {
    /// The operation exceeded its supplied deadline.
    Timeout,
    /// The operation was cancelled by its caller or platform.
    Cancelled,
    /// The target does not implement the requested facility.
    Unsupported,
    /// The pin, channel, range, or operation parameters are invalid.
    InvalidArgument,
    /// The resource is already owned by another operation.
    Busy,
    /// The underlying target adapter reported an error.
    Adapter(E),
}

/// Stable identifier for a profile-local digital pin.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PinId(
    /// Profile-local pin number from the selected hardware profile.
    pub u16,
);

/// Logical digital level.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DigitalLevel {
    /// Logic low.
    Low,
    /// Logic high.
    High,
}

/// Digital input capability.
pub trait DigitalInput {
    /// Adapter-specific error.
    type Error;

    /// Read a pin within the supplied deadline.
    fn read(
        &mut self,
        pin: PinId,
        bounds: OperationBounds,
    ) -> Result<DigitalLevel, PeripheralError<Self::Error>>;
}

/// Digital output capability.
pub trait DigitalOutput {
    /// Adapter-specific error.
    type Error;

    /// Set a pin to a logical level within the supplied deadline.
    fn write(
        &mut self,
        pin: PinId,
        level: DigitalLevel,
        bounds: OperationBounds,
    ) -> Result<(), PeripheralError<Self::Error>>;
}

/// Edge selection for a hardware interrupt input.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InterruptEdge {
    /// Trigger on a low-to-high transition.
    Rising,
    /// Trigger on a high-to-low transition.
    Falling,
    /// Trigger on either transition.
    Both,
}

/// Hardware interrupt routing capability.
pub trait InterruptRouter {
    /// Adapter-specific error.
    type Error;

    /// Configure or disable one pin's interrupt route.
    fn configure(
        &mut self,
        pin: PinId,
        edge: InterruptEdge,
        enabled: bool,
        bounds: OperationBounds,
    ) -> Result<(), PeripheralError<Self::Error>>;
}

/// Stable timer identifier.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TimerId(
    /// Profile-local hardware timer number.
    pub u8,
);

/// Timer channel identifier.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TimerChannel(
    /// Channel number within the selected timer.
    pub u8,
);

/// Captured timer edge with the source counter value.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CapturedEdge {
    /// Counter value captured at the edge.
    pub counter_ticks: u64,
    /// Edge polarity.
    pub edge: InterruptEdge,
}

/// Hardware timer input-capture capability.
pub trait TimerCapture {
    /// Adapter-specific error.
    type Error;

    /// Read the next captured edge before the supplied deadline.
    fn capture(
        &mut self,
        timer: TimerId,
        channel: TimerChannel,
        bounds: OperationBounds,
    ) -> Result<CapturedEdge, PeripheralError<Self::Error>>;
}

/// Hardware timer output-compare capability.
pub trait TimerCompare {
    /// Adapter-specific error.
    type Error;

    /// Schedule one compare event at a target counter value.
    fn schedule(
        &mut self,
        timer: TimerId,
        channel: TimerChannel,
        counter_ticks: u64,
        bounds: OperationBounds,
    ) -> Result<(), PeripheralError<Self::Error>>;
}

/// Bounded DMA transfer capability.
///
/// Implementations must not retain either slice after this method returns.
/// A DMA adapter must report completion, timeout, cancellation, or an adapter
/// error; it must never silently truncate a transfer.
pub trait DmaTransfer {
    /// Adapter-specific error.
    type Error;

    /// Transfer the bounded TX/RX buffers and return completed RX bytes.
    fn transfer(
        &mut self,
        tx: &[u8],
        rx: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<usize, PeripheralError<Self::Error>>;
}

/// Monotonic target clock; it must never move backwards within one boot.
pub trait MonotonicClock {
    /// Return the current monotonic counter value.
    fn now_ticks(&self) -> u64;

    /// Return the counter frequency in ticks per second; zero is invalid.
    fn frequency_hz(&self) -> u32;
}

/// Hardware watchdog control.
pub trait Watchdog {
    /// Adapter-specific error.
    type Error;

    /// Feed or refresh the watchdog before its configured deadline.
    fn feed(&mut self, bounds: OperationBounds) -> Result<(), PeripheralError<Self::Error>>;
}

/// Nonvolatile storage access with explicit range and time bounds.
///
/// Flash geometry, erase polarity, page size and atomicity are target facts;
/// this trait does not invent or promise them.
pub trait NonvolatileStorage {
    /// Adapter-specific error.
    type Error;

    /// Return storage capacity in bytes.
    fn capacity_bytes(&self) -> u32;

    /// Read a bounded byte range.
    fn read(
        &self,
        offset: u32,
        output: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), PeripheralError<Self::Error>>;

    /// Program a bounded byte range.
    fn program(
        &mut self,
        offset: u32,
        bytes: &[u8],
        bounds: OperationBounds,
    ) -> Result<(), PeripheralError<Self::Error>>;

    /// Erase a target-defined aligned range.
    fn erase(
        &mut self,
        offset: u32,
        length: u32,
        bounds: OperationBounds,
    ) -> Result<(), PeripheralError<Self::Error>>;
}

/// Stable identifier for a profile-local controllable power rail.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PowerRailId(
    /// Profile-local controllable rail number.
    pub u8,
);

/// Power rail state requested by the domain/power manager.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RailState {
    /// Rail disabled.
    Off,
    /// Rail enabled.
    On,
}

/// Board-level power-control hooks; not a battery charger or cell-protection API.
pub trait PowerControl {
    /// Adapter-specific error.
    type Error;

    /// Request a rail transition within the supplied deadline.
    fn set_rail(
        &mut self,
        rail: PowerRailId,
        state: RailState,
        bounds: OperationBounds,
    ) -> Result<(), PeripheralError<Self::Error>>;
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Clock;

    impl MonotonicClock for Clock {
        fn now_ticks(&self) -> u64 {
            42
        }

        fn frequency_hz(&self) -> u32 {
            1_000_000
        }
    }

    #[test]
    fn monotonic_clock_exposes_units_without_vendor_types() {
        let clock = Clock;
        assert_eq!(clock.now_ticks(), 42);
        assert_eq!(clock.frequency_hz(), 1_000_000);
    }
}
