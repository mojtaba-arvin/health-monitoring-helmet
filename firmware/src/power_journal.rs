//! Power-fail-safe, two-slot journal and deterministic boot recovery.
//!
//! The algorithm is hardware-neutral. A commit marker is programmed last in
//! the inactive slot, so an interrupted update cannot replace the last valid
//! committed record. This proves behavior against the PowerStorage contract;
//! it does not prove a specific flash device's atomicity or electrical behavior.

use crate::power::FirmwarePowerCoordinator;
use helmet_core::power::{PowerEvent, PowerState};
use helmet_hal::power_storage::{
    PowerStorage, POWER_JOURNAL_SLOT_BYTES, POWER_JOURNAL_SLOT_COUNT,
};

const MAGIC: [u8; 4] = *b"HPJ1";
const VERSION: u8 = 1;
const FLAG_SESSION_BOUNDARY: u8 = 1;
const HEADER_BYTES: usize = 20;
const PAYLOAD_MAX_BYTES: usize = POWER_JOURNAL_SLOT_BYTES - HEADER_BYTES - 4;
const COMMIT_OFFSET: usize = POWER_JOURNAL_SLOT_BYTES - 4;
const COMMIT_MARKER: [u8; 4] = *b"CMIT";

/// Fail-closed journal errors. Storage adapter errors are preserved unchanged.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum JournalError<E> {
    /// Underlying storage read, erase, or program failed.
    Storage(E),
    /// A valid record has an unknown schema version.
    UnknownVersion,
    /// Two valid slots contain the same sequence number.
    DuplicateSequence,
    /// Sequence number space is exhausted; wraparound is forbidden.
    SequenceExhausted,
    /// Payload exceeds the fixed record capacity.
    PayloadTooLarge,
    /// Persistent writes are not permitted in the current power state.
    PowerNotSafe,
    /// A record is malformed or has an unsupported flag combination.
    InvalidRecord,
}

/// Recovered record and boot/session boundary information.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Recovery<'a> {
    /// Latest fully committed sequence, or None for an empty journal.
    pub sequence: Option<u64>,
    /// Borrowed payload of the latest valid record.
    pub payload: &'a [u8],
    /// True when boot found a previous record without a committed session boundary.
    pub interrupted_session: bool,
    /// True when the latest record explicitly marks the previous session boundary.
    pub session_boundary_recorded: bool,
}

#[derive(Clone, Copy)]
struct RecordView<'a> {
    sequence: u64,
    payload: &'a [u8],
    session_boundary: bool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum SlotParse {
    EmptyOrInvalid,
    UnknownVersion,
}

/// Stateful journal cursor. The authoritative record always remains in storage.
pub struct PowerJournal {
    active_slot: Option<u8>,
    sequence: Option<u64>,
    record: [u8; POWER_JOURNAL_SLOT_BYTES],
    payload_len: usize,
    session_boundary: bool,
}

impl PowerJournal {
    /// Create an uninitialized journal cursor. Call recover before appending
    /// when storage may already contain committed records.
    pub const fn new() -> Self {
        Self {
            active_slot: None,
            sequence: None,
            record: [0; POWER_JOURNAL_SLOT_BYTES],
            payload_len: 0,
            session_boundary: false,
        }
    }

    /// Recover the newest fully committed record from both logical slots.
    ///
    /// Incomplete, corrupt, and torn records are ignored. Unknown schema is
    /// surfaced if no supported committed record can be recovered. Read errors
    /// are never treated as empty slots.
    pub fn recover<'a, S: PowerStorage>(
        &'a mut self,
        storage: &S,
    ) -> Result<Recovery<'a>, JournalError<S::Error>> {
        let mut slot0 = [0u8; POWER_JOURNAL_SLOT_BYTES];
        let mut slot1 = [0u8; POWER_JOURNAL_SLOT_BYTES];
        storage.read_slot(0, &mut slot0).map_err(JournalError::Storage)?;
        storage.read_slot(1, &mut slot1).map_err(JournalError::Storage)?;

        let parsed0 = parse_record(&slot0);
        let parsed1 = parse_record(&slot1);
        let view0 = parsed0.ok();
        let view1 = parsed1.ok();

        let selected = match (view0, view1) {
            (Some(a), Some(b)) if a.sequence == b.sequence => {
                return Err(JournalError::DuplicateSequence);
            }
            (Some(a), Some(b)) if a.sequence > b.sequence => Some((0, a, &slot0)),
            (Some(_), Some(b)) => Some((1, b, &slot1)),
            (Some(a), None) => Some((0, a, &slot0)),
            (None, Some(b)) => Some((1, b, &slot1)),
            (None, None) => {
                if matches!(parsed0, Err(SlotParse::UnknownVersion))
                    || matches!(parsed1, Err(SlotParse::UnknownVersion))
                {
                    return Err(JournalError::UnknownVersion);
                }
                self.active_slot = None;
                self.sequence = None;
                self.record = [0; POWER_JOURNAL_SLOT_BYTES];
                self.payload_len = 0;
                self.session_boundary = false;
                return Ok(Recovery {
                    sequence: None,
                    payload: &self.record[..0],
                    interrupted_session: false,
                    session_boundary_recorded: false,
                });
            }
        };

        if let Some((slot, view, bytes)) = selected {
            self.active_slot = Some(slot);
            self.sequence = Some(view.sequence);
            self.record.copy_from_slice(bytes);
            self.payload_len = view.payload.len();
            self.session_boundary = view.session_boundary;
            Ok(Recovery {
                sequence: Some(view.sequence),
                payload: &self.record[HEADER_BYTES..HEADER_BYTES + self.payload_len],
                interrupted_session: !view.session_boundary,
                session_boundary_recorded: view.session_boundary,
            })
        } else {
            Err(JournalError::InvalidRecord)
        }
    }

    /// Append one fully committed record to the inactive slot.
    ///
    /// Only Normal and EnergyDegraded states permit persistence. The method
    /// performs no storage operation after POWER_FAIL_WARNING or in any
    /// recovery/unpowered/unknown state. Commit validity is programmed last.
    pub fn append<S: PowerStorage>(
        &mut self,
        storage: &mut S,
        power: &FirmwarePowerCoordinator,
        payload: &[u8],
    ) -> Result<u64, JournalError<S::Error>> {
        self.append_record(storage, power, payload, false)
    }

    /// Commit an explicit interrupted-session boundary before starting a new
    /// sample session. The boundary record has an empty payload.
    pub fn append_session_boundary<S: PowerStorage>(
        &mut self,
        storage: &mut S,
        power: &FirmwarePowerCoordinator,
    ) -> Result<u64, JournalError<S::Error>> {
        self.append_record(storage, power, &[], true)
    }

    fn append_record<S: PowerStorage>(
        &mut self,
        storage: &mut S,
        power: &FirmwarePowerCoordinator,
        payload: &[u8],
        session_boundary: bool,
    ) -> Result<u64, JournalError<S::Error>> {
        match power.state() {
            PowerState::Normal | PowerState::EnergyDegraded => {}
            _ => return Err(JournalError::PowerNotSafe),
        }
        if payload.len() > PAYLOAD_MAX_BYTES {
            return Err(JournalError::PayloadTooLarge);
        }
        let next_sequence = match self.sequence {
            Some(u64::MAX) => return Err(JournalError::SequenceExhausted),
            Some(value) => value + 1,
            None => 1,
        };
        let target = match self.active_slot {
            Some(0) => 1,
            Some(1) => 0,
            Some(_) => return Err(JournalError::InvalidRecord),
            None => 0,
        };

        let mut encoded = [0xffu8; POWER_JOURNAL_SLOT_BYTES];
        encoded[0..4].copy_from_slice(&MAGIC);
        encoded[4] = VERSION;
        encoded[5] = if session_boundary { FLAG_SESSION_BOUNDARY } else { 0 };
        encoded[6..8].copy_from_slice(&(payload.len() as u16).to_be_bytes());
        encoded[8..16].copy_from_slice(&next_sequence.to_be_bytes());
        encoded[HEADER_BYTES..HEADER_BYTES + payload.len()].copy_from_slice(payload);
        let checksum = crc32c_parts(&encoded[..16], &encoded[HEADER_BYTES..HEADER_BYTES + payload.len()]);
        encoded[16..20].copy_from_slice(&checksum.to_be_bytes());

        storage.erase_slot(target).map_err(JournalError::Storage)?;
        let record_len = HEADER_BYTES + payload.len();
        storage
            .program(target, 0, &encoded[..record_len])
            .map_err(JournalError::Storage)?;
        storage
            .program(target, COMMIT_OFFSET as u16, &COMMIT_MARKER)
            .map_err(JournalError::Storage)?;

        // Update RAM state only after the commit marker write succeeds.
        self.record = encoded;
        self.active_slot = Some(target);
        self.sequence = Some(next_sequence);
        self.payload_len = payload.len();
        self.session_boundary = session_boundary;
        Ok(next_sequence)
    }

    /// Current committed sequence known to this cursor.
    pub const fn sequence(&self) -> Option<u64> {
        self.sequence
    }
}

impl Default for PowerJournal {
    fn default() -> Self {
        Self::new()
    }
}

fn parse_record(bytes: &[u8; POWER_JOURNAL_SLOT_BYTES]) -> Result<RecordView<'_>, SlotParse> {
    if bytes[0..4] != MAGIC || bytes[COMMIT_OFFSET..] != COMMIT_MARKER {
        return Err(SlotParse::EmptyOrInvalid);
    }
    if bytes[4] != VERSION {
        return Err(SlotParse::UnknownVersion);
    }
    if bytes[5] & !FLAG_SESSION_BOUNDARY != 0 {
        return Err(SlotParse::EmptyOrInvalid);
    }
    let payload_len = u16::from_be_bytes([bytes[6], bytes[7]]) as usize;
    if payload_len > PAYLOAD_MAX_BYTES {
        return Err(SlotParse::EmptyOrInvalid);
    }
    let sequence = u64::from_be_bytes([
        bytes[8], bytes[9], bytes[10], bytes[11], bytes[12], bytes[13], bytes[14], bytes[15],
    ]);
    if sequence == 0 {
        return Err(SlotParse::EmptyOrInvalid);
    }
    let stored_crc = u32::from_be_bytes([bytes[16], bytes[17], bytes[18], bytes[19]]);
    let actual_crc = crc32c_parts(&bytes[..16], &bytes[HEADER_BYTES..HEADER_BYTES + payload_len]);
    if stored_crc != actual_crc {
        return Err(SlotParse::EmptyOrInvalid);
    }
    Ok(RecordView {
        sequence,
        payload: &bytes[HEADER_BYTES..HEADER_BYTES + payload_len],
        session_boundary: bytes[5] & FLAG_SESSION_BOUNDARY != 0,
    })
}

fn crc32c_parts(first: &[u8], second: &[u8]) -> u32 {
    let mut crc = 0xffff_ffffu32;
    for byte in first.iter().chain(second.iter()) {
        crc ^= *byte as u32;
        for _ in 0..8 {
            let mask = 0u32.wrapping_sub(crc & 1);
            crc = (crc >> 1) ^ (0x82f6_3b78 & mask);
        }
    }
    !crc
}

#[cfg(test)]
mod tests {
    use super::*;
    use helmet_core::power::PowerEvent;

    #[derive(Clone, Copy, Debug, Eq, PartialEq)]
    enum FakeError {
        Io,
        ReadOnly,
        Full,
        InvalidSlot,
    }

    #[derive(Clone)]
    struct FakeStorage {
        slots: [[u8; POWER_JOURNAL_SLOT_BYTES]; POWER_JOURNAL_SLOT_COUNT as usize],
        operations: usize,
        fail_at: Option<usize>,
        read_only: bool,
        full: bool,
    }

    impl FakeStorage {
        fn new() -> Self {
            Self {
                slots: [[0xff; POWER_JOURNAL_SLOT_BYTES]; POWER_JOURNAL_SLOT_COUNT as usize],
                operations: 0,
                fail_at: None,
                read_only: false,
                full: false,
            }
        }

        fn should_fail(&mut self) -> bool {
            self.operations += 1;
            self.fail_at == Some(self.operations)
        }
    }

    impl PowerStorage for FakeStorage {
        type Error = FakeError;

        fn read_slot(
            &self,
            slot: u8,
            output: &mut [u8; POWER_JOURNAL_SLOT_BYTES],
        ) -> Result<(), Self::Error> {
            let source = self.slots.get(slot as usize).ok_or(FakeError::InvalidSlot)?;
            output.copy_from_slice(source);
            Ok(())
        }

        fn erase_slot(&mut self, slot: u8) -> Result<(), Self::Error> {
            if self.read_only { return Err(FakeError::ReadOnly); }
            if slot >= POWER_JOURNAL_SLOT_COUNT { return Err(FakeError::InvalidSlot); }
            let fail = self.should_fail();
            let target = &mut self.slots[slot as usize];
            if fail {
                target[..POWER_JOURNAL_SLOT_BYTES / 2].fill(0xff);
                return Err(FakeError::Io);
            }
            target.fill(0xff);
            Ok(())
        }

        fn program(&mut self, slot: u8, offset: u16, bytes: &[u8]) -> Result<(), Self::Error> {
            if self.read_only { return Err(FakeError::ReadOnly); }
            if self.full { return Err(FakeError::Full); }
            let start = offset as usize;
            let end = start.checked_add(bytes.len()).ok_or(FakeError::InvalidSlot)?;
            if end > POWER_JOURNAL_SLOT_BYTES { return Err(FakeError::InvalidSlot); }
            if slot >= POWER_JOURNAL_SLOT_COUNT { return Err(FakeError::InvalidSlot); }
            let fail = self.should_fail();
            let target = &mut self.slots[slot as usize];
            if fail {
                let partial = bytes.len() / 2;
                target[start..start + partial].copy_from_slice(&bytes[..partial]);
                return Err(FakeError::Io);
            }
            target[start..end].copy_from_slice(bytes);
            Ok(())
        }
    }

    fn ready_power() -> FirmwarePowerCoordinator {
        let mut power = FirmwarePowerCoordinator::new();
        power.apply(PowerEvent::RequiredMeasurementsRestored).unwrap();
        power
    }

    #[test]
    fn power_journal_preserves_last_committed_record_at_every_interruption_point() {
        let power = ready_power();
        let mut initial = FakeStorage::new();
        let mut writer = PowerJournal::new();
        writer.append(&mut initial, &power, b"record-one").unwrap();

        for fail_at in 1..=3 {
            let mut storage = initial.clone();
            let mut journal = PowerJournal::new();
            assert_eq!(journal.recover(&storage).unwrap().payload, b"record-one");
            storage.operations = 0;
            storage.fail_at = Some(fail_at);
            assert!(journal.append(&mut storage, &power, b"record-two").is_err());

            storage.fail_at = None;
            let mut recovered = PowerJournal::new();
            let result = recovered.recover(&storage).unwrap();
            assert_eq!(result.sequence, Some(1));
            assert_eq!(result.payload, b"record-one");
        }
    }

    #[test]
    fn power_journal_rejects_torn_corrupt_and_unknown_records() {
        let power = ready_power();
        let mut storage = FakeStorage::new();
        let mut journal = PowerJournal::new();
        journal.append(&mut storage, &power, b"good").unwrap();

        let mut torn = storage.clone();
        torn.slots[1][..4].copy_from_slice(&MAGIC);
        torn.slots[1][4] = VERSION;
        assert_eq!(PowerJournal::new().recover(&torn).unwrap().payload, b"good");

        let mut corrupt = storage.clone();
        corrupt.slots[1] = corrupt.slots[0];
        corrupt.slots[1][20] ^= 0x80;
        assert_eq!(PowerJournal::new().recover(&corrupt).unwrap().payload, b"good");

        let mut unknown = FakeStorage::new();
        unknown.slots[0][..4].copy_from_slice(&MAGIC);
        unknown.slots[0][4] = VERSION + 1;
        unknown.slots[0][COMMIT_OFFSET..].copy_from_slice(&COMMIT_MARKER);
        assert_eq!(PowerJournal::new().recover(&unknown), Err(JournalError::UnknownVersion));
    }

    #[test]
    fn power_journal_sequence_ordering_and_exhaustion_fail_closed() {
        let power = ready_power();
        let mut storage = FakeStorage::new();
        let mut journal = PowerJournal::new();
        assert_eq!(journal.append(&mut storage, &power, b"a"), Ok(1));
        assert_eq!(journal.append(&mut storage, &power, b"b"), Ok(2));
        let mut recovered = PowerJournal::new();
        assert_eq!(recovered.recover(&storage).unwrap().sequence, Some(2));
        recovered.sequence = Some(u64::MAX);
        assert_eq!(recovered.append(&mut storage, &power, b"c"), Err(JournalError::SequenceExhausted));
    }

    #[test]
    fn power_warning_blocks_persistent_writes_without_final_flush() {
        let mut power = ready_power();
        power.apply(PowerEvent::PowerFailWarning).unwrap();
        let mut storage = FakeStorage::new();
        let operations = storage.operations;
        let mut journal = PowerJournal::new();
        assert_eq!(journal.append(&mut storage, &power, b"must-not-write"), Err(JournalError::PowerNotSafe));
        assert_eq!(storage.operations, operations);
        assert!(storage.slots.iter().all(|slot| slot.iter().all(|byte| *byte == 0xff)));
    }

    #[test]
    fn power_recovery_emits_interrupted_session_boundary() {
        let power = ready_power();
        let mut storage = FakeStorage::new();
        let mut writer = PowerJournal::new();
        writer.append(&mut storage, &power, b"previous-session").unwrap();

        let mut boot = PowerJournal::new();
        let recovered = boot.recover(&storage).unwrap();
        assert!(recovered.interrupted_session);
        assert_eq!(recovered.payload, b"previous-session");
        assert_eq!(boot.append_session_boundary(&mut storage, &power), Ok(2));

        let mut next_boot = PowerJournal::new();
        let boundary = next_boot.recover(&storage).unwrap();
        assert!(boundary.session_boundary_recorded);
        assert!(!boundary.interrupted_session);
        assert!(boundary.payload.is_empty());
    }

    #[test]
    fn storage_full_read_only_and_io_errors_are_observable() {
        let power = ready_power();
        let mut storage = FakeStorage::new();
        storage.read_only = true;
        let mut journal = PowerJournal::new();
        assert_eq!(journal.append(&mut storage, &power, b"x"), Err(JournalError::Storage(FakeError::ReadOnly)));

        storage.read_only = false;
        storage.full = true;
        assert_eq!(journal.append(&mut storage, &power, b"x"), Err(JournalError::Storage(FakeError::Full)));

        storage.full = false;
        storage.fail_at = Some(1);
        storage.operations = 0;
        assert_eq!(journal.append(&mut storage, &power, b"x"), Err(JournalError::Storage(FakeError::Io)));
    }

    #[test]
    fn duplicate_sequence_numbers_fail_closed() {
        let power = ready_power();
        let mut storage = FakeStorage::new();
        let mut journal = PowerJournal::new();
        journal.append(&mut storage, &power, b"same").unwrap();
        storage.slots[1] = storage.slots[0];
        assert_eq!(PowerJournal::new().recover(&storage), Err(JournalError::DuplicateSequence));
    }
}
