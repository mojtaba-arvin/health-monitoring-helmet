//! Hardware-neutral, bounded storage operations for the firmware power journal.
//!
//! The interface exposes two logical recoverable slots and byte programming.
//! It deliberately does not expose a flash part, page size, erase geometry,
//! voltage, timing, or atomicity guarantee. Those remain adapter/device facts.

/// Fixed capacity of one logical journal slot.
pub const POWER_JOURNAL_SLOT_BYTES: usize = 256;
/// Number of independently recoverable journal slots.
pub const POWER_JOURNAL_SLOT_COUNT: u8 = 2;

/// Minimal storage contract required by the power journal.
///
/// Implementations must reject invalid slot indices and out-of-range writes.
/// Program may only clear bits if the underlying medium requires that rule;
/// the journal itself makes no flash-specific assumption.
pub trait PowerStorage {
    /// Adapter-specific I/O error.
    type Error;

    /// Read one complete logical slot into caller-owned fixed storage.
    fn read_slot(
        &self,
        slot: u8,
        output: &mut [u8; POWER_JOURNAL_SLOT_BYTES],
    ) -> Result<(), Self::Error>;

    /// Erase one logical slot before reusing it.
    fn erase_slot(&mut self, slot: u8) -> Result<(), Self::Error>;

    /// Program a bounded byte range within one logical slot.
    fn program(
        &mut self,
        slot: u8,
        offset: u16,
        bytes: &[u8],
    ) -> Result<(), Self::Error>;
}
