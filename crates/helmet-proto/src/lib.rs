#![no_std]
//! Bounded, transport-independent telemetry protocol v1.0 codec.

#[cfg(test)]
extern crate std;

use chacha20poly1305::{
    aead::{AeadInPlace, KeyInit},
    ChaCha20Poly1305, Nonce, Tag,
};

/// Fixed v1.0 header length in bytes.
pub const HEADER_LEN: usize = 36;
/// Maximum complete frame length, including header, tag, and CRC.
pub const MAX_FRAME_LEN: usize = 512;
/// Maximum encrypted CBOR payload length.
pub const MAX_PAYLOAD_LEN: usize = 456;
/// ChaCha20-Poly1305 authentication tag length.
pub const TAG_LEN: usize = 16;
/// CRC-32C trailer length.
pub const CRC_LEN: usize = 4;
/// Protocol major version.
pub const PROTOCOL_MAJOR: u8 = 1;
/// Protocol minor version.
pub const PROTOCOL_MINOR: u8 = 0;
/// Authenticated-encryption security profile identifier.
pub const SECURITY_PROFILE: u8 = 1;

/// Fixed v1.0 header metadata.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FrameHeader {
    /// Non-zero stable device identifier.
    pub device_id: u64,
    /// Non-zero, monotonically increasing per-device key epoch.
    pub key_epoch: u32,
    /// Non-zero sequence number, strictly increasing within a key epoch.
    pub sequence: u64,
    /// Device monotonic timestamp in microseconds.
    pub monotonic_timestamp_us: u64,
}

/// Authenticated frame metadata and borrowed plaintext.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DecodedFrame<'a> {
    /// Authenticated fixed-header metadata.
    pub header: FrameHeader,
    /// Validated application message type from the CBOR envelope.
    pub message_type: u8,
    /// Borrowed authenticated, deterministic-CBOR plaintext.
    pub payload: &'a [u8],
}

/// Fail-closed, bounded codec errors.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CodecError {
    /// Frame is shorter than the minimum complete frame size.
    Truncated,
    /// Encoded payload length does not match the complete frame length.
    LengthMismatch,
    /// Header fields, version, security profile, or reserved bytes are invalid.
    InvalidHeader,
    /// Payload is empty or exceeds the v1.0 maximum.
    PayloadTooLarge,
    /// CRC-32C trailer does not match the received frame bytes.
    CrcMismatch,
    /// ChaCha20-Poly1305 authentication failed.
    AuthenticationFailed,
    /// Payload is not a valid deterministic-CBOR v1.0 envelope.
    InvalidPayload,
    /// Sequence is zero, duplicated, stale, or persisted state is inconsistent.
    ReplayRejected,
}

/// Encode a deterministic-CBOR payload into caller-owned fixed storage.
pub fn encode_frame(
    key: &[u8; 32],
    header: FrameHeader,
    payload: &[u8],
    output: &mut [u8; MAX_FRAME_LEN],
) -> Result<usize, CodecError> {
    if header.device_id == 0 || header.key_epoch == 0 || header.sequence == 0 {
        return Err(CodecError::InvalidHeader);
    }
    if payload.is_empty() || payload.len() > MAX_PAYLOAD_LEN {
        return Err(CodecError::PayloadTooLarge);
    }
    let message_type = validate_payload(payload)?;
    let frame_view = DecodedFrame {
        header,
        message_type,
        payload,
    };
    let _ = decode_fall_confirmation_extension(&frame_view)?;
    let len = payload.len();
    let total = HEADER_LEN + len + TAG_LEN + CRC_LEN;

    output[..HEADER_LEN].fill(0);
    output[0] = PROTOCOL_MAJOR;
    output[1] = PROTOCOL_MINOR;
    output[2] = SECURITY_PROFILE;
    output[4..12].copy_from_slice(&header.device_id.to_be_bytes());
    output[12..16].copy_from_slice(&header.key_epoch.to_be_bytes());
    output[16..24].copy_from_slice(&header.sequence.to_be_bytes());
    output[24..32].copy_from_slice(&header.monotonic_timestamp_us.to_be_bytes());
    output[32..34].copy_from_slice(&(len as u16).to_be_bytes());

    {
        let (header_bytes, tail) = output.split_at_mut(HEADER_LEN);
        let ciphertext = &mut tail[..len];
        ciphertext.copy_from_slice(payload);
        let nonce = nonce_bytes(header.key_epoch, header.sequence);
        let cipher =
            ChaCha20Poly1305::new_from_slice(key).map_err(|_| CodecError::AuthenticationFailed)?;
        let tag = cipher
            .encrypt_in_place_detached(Nonce::from_slice(&nonce), header_bytes, ciphertext)
            .map_err(|_| CodecError::AuthenticationFailed)?;
        tail[len..len + TAG_LEN].copy_from_slice(tag.as_slice());
    }

    let crc_end = total - CRC_LEN;
    let crc = crc32c(&output[..crc_end]);
    output[crc_end..total].copy_from_slice(&crc.to_be_bytes());
    Ok(total)
}

/// Verify CRC, authenticate, then validate and return one complete frame.
pub fn decode_frame<'a>(
    key: &[u8; 32],
    frame: &[u8],
    plaintext: &'a mut [u8; MAX_PAYLOAD_LEN],
) -> Result<DecodedFrame<'a>, CodecError> {
    if frame.len() < HEADER_LEN + TAG_LEN + CRC_LEN {
        return Err(CodecError::Truncated);
    }
    let device_id = u64::from_be_bytes(
        frame[4..12]
            .try_into()
            .map_err(|_| CodecError::InvalidHeader)?,
    );
    let key_epoch = u32::from_be_bytes(
        frame[12..16]
            .try_into()
            .map_err(|_| CodecError::InvalidHeader)?,
    );
    let sequence = u64::from_be_bytes(
        frame[16..24]
            .try_into()
            .map_err(|_| CodecError::InvalidHeader)?,
    );
    let timestamp = u64::from_be_bytes(
        frame[24..32]
            .try_into()
            .map_err(|_| CodecError::InvalidHeader)?,
    );
    let payload_len = u16::from_be_bytes(
        frame[32..34]
            .try_into()
            .map_err(|_| CodecError::InvalidHeader)?,
    ) as usize;

    if frame[0] != PROTOCOL_MAJOR
        || frame[1] != PROTOCOL_MINOR
        || frame[2] != SECURITY_PROFILE
        || frame[3] != 0
        || frame[34] != 0
        || frame[35] != 0
        || device_id == 0
        || key_epoch == 0
        || sequence == 0
    {
        return Err(CodecError::InvalidHeader);
    }
    if payload_len > MAX_PAYLOAD_LEN {
        return Err(CodecError::PayloadTooLarge);
    }
    let expected = HEADER_LEN + payload_len + TAG_LEN + CRC_LEN;
    if frame.len() != expected {
        return Err(CodecError::LengthMismatch);
    }
    let crc_offset = expected - CRC_LEN;
    let received = u32::from_be_bytes(
        frame[crc_offset..expected]
            .try_into()
            .map_err(|_| CodecError::LengthMismatch)?,
    );
    if crc32c(&frame[..crc_offset]) != received {
        return Err(CodecError::CrcMismatch);
    }

    let tag_offset = HEADER_LEN + payload_len;
    plaintext[..payload_len].copy_from_slice(&frame[HEADER_LEN..tag_offset]);
    let nonce = nonce_bytes(key_epoch, sequence);
    let cipher =
        ChaCha20Poly1305::new_from_slice(key).map_err(|_| CodecError::AuthenticationFailed)?;
    cipher
        .decrypt_in_place_detached(
            Nonce::from_slice(&nonce),
            &frame[..HEADER_LEN],
            &mut plaintext[..payload_len],
            Tag::from_slice(&frame[tag_offset..tag_offset + TAG_LEN]),
        )
        .map_err(|_| CodecError::AuthenticationFailed)?;

    let message_type = validate_payload(&plaintext[..payload_len])?;
    let decoded = DecodedFrame {
        header: FrameHeader {
            device_id,
            key_epoch,
            sequence,
            monotonic_timestamp_us: timestamp,
        },
        message_type,
        payload: &plaintext[..payload_len],
    };
    let _ = decode_fall_confirmation_extension(&decoded)?;
    Ok(decoded)
}

/// CRC-32C Castagnoli; check value for ASCII 123456789 is E3069283.
pub fn crc32c(bytes: &[u8]) -> u32 {
    let mut crc = 0xffff_ffffu32;
    for byte in bytes {
        crc ^= *byte as u32;
        for _ in 0..8 {
            let mask = 0u32.wrapping_sub(crc & 1);
            crc = (crc >> 1) ^ (0x82f6_3b78 & mask);
        }
    }
    !crc
}

fn nonce_bytes(epoch: u32, sequence: u64) -> [u8; 12] {
    let mut nonce = [0; 12];
    nonce[..4].copy_from_slice(&epoch.to_be_bytes());
    nonce[4..].copy_from_slice(&sequence.to_be_bytes());
    nonce
}

/// Authenticated 64-frame replay window. Persist before calling commit.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
/// A replay window scoped to exactly one key epoch.
///
/// The caller MUST persist a per-device key-epoch high-water mark, reject
/// epoch reuse or rollback, and commit epoch/replay state atomically with
/// the accepted telemetry record. This type does not manage keys or epochs.
pub struct ReplayWindow {
    initialized: bool,
    highest: u64,
    bitmap: u64,
}

impl ReplayWindow {
    /// Check eligibility without changing state.
    pub const fn would_accept(&self, sequence: u64) -> bool {
        if sequence == 0 {
            return false;
        }
        if !self.initialized || sequence > self.highest {
            return true;
        }
        let distance = self.highest - sequence;
        distance < 64 && (self.bitmap & (1u64 << distance)) == 0
    }

    /// Commit only after the telemetry record and replay state are durable.
    pub fn commit(&mut self, sequence: u64) -> Result<(), CodecError> {
        if !self.would_accept(sequence) {
            return Err(CodecError::ReplayRejected);
        }
        if !self.initialized {
            self.initialized = true;
            self.highest = sequence;
            self.bitmap = 1;
        } else if sequence > self.highest {
            let shift = sequence - self.highest;
            self.bitmap = if shift >= 64 {
                1
            } else {
                (self.bitmap << shift) | 1
            };
            self.highest = sequence;
        } else {
            self.bitmap |= 1u64 << (self.highest - sequence);
        }
        Ok(())
    }

    /// High-water sequence, if initialized.
    pub const fn highest(&self) -> Option<u64> {
        if self.initialized {
            Some(self.highest)
        } else {
            None
        }
    }

    /// Durable bitmap snapshot.
    pub const fn bitmap(&self) -> u64 {
        self.bitmap
    }

    /// Restore a previously persisted, internally consistent window.
    pub const fn restore(initialized: bool, highest: u64, bitmap: u64) -> Result<Self, CodecError> {
        let valid_bits = if highest < 64 {
            (1u64 << highest).wrapping_sub(1)
        } else {
            u64::MAX
        };
        if (!initialized && (highest != 0 || bitmap != 0))
            || (initialized && (highest == 0 || bitmap & 1 == 0 || bitmap & !valid_bits != 0))
        {
            return Err(CodecError::ReplayRejected);
        }
        Ok(Self {
            initialized,
            highest,
            bitmap,
        })
    }
}

fn validate_payload(data: &[u8]) -> Result<u8, CodecError> {
    let mut at = 0;
    let (major, count, _) = head(data, &mut at)?;
    if major != 5 || count < 2 || count > data.len() as u64 {
        return Err(CodecError::InvalidPayload);
    }
    let mut previous: Option<(usize, usize)> = None;
    let mut message_type = None;
    let mut body_seen = false;

    for _ in 0..count {
        let start = at;
        let key = uint(data, &mut at)?;
        let end = at;
        if let Some((a, b)) = previous {
            if canonical_cmp(&data[a..b], &data[start..end]) != core::cmp::Ordering::Less {
                return Err(CodecError::InvalidPayload);
            }
        }
        previous = Some((start, end));
        match key {
            0 => {
                let value = uint(data, &mut at)?;
                if !(1..=4).contains(&value) || message_type.is_some() {
                    return Err(CodecError::InvalidPayload);
                }
                message_type = Some(value as u8);
            }
            1 => {
                if body_seen {
                    return Err(CodecError::InvalidPayload);
                }
                uint_map(data, &mut at)?;
                body_seen = true;
            }
            2..=127 => return Err(CodecError::InvalidPayload),
            128..=65_535 => {
                if key == FALL_CONFIRMATION_EXTENSION_KEY && message_type != Some(4) {
                    return Err(CodecError::InvalidPayload);
                }
                item(data, &mut at, 0)?;
            }
            _ => return Err(CodecError::InvalidPayload),
        }
    }
    if at != data.len() || !body_seen {
        return Err(CodecError::InvalidPayload);
    }
    message_type.ok_or(CodecError::InvalidPayload)
}

fn uint_map(data: &[u8], at: &mut usize) -> Result<(), CodecError> {
    let (major, count, _) = head(data, at)?;
    if major != 5 || count > data.len() as u64 {
        return Err(CodecError::InvalidPayload);
    }
    let mut previous: Option<(usize, usize)> = None;
    for _ in 0..count {
        let start = *at;
        uint(data, at)?;
        let end = *at;
        if let Some((a, b)) = previous {
            if canonical_cmp(&data[a..b], &data[start..end]) != core::cmp::Ordering::Less {
                return Err(CodecError::InvalidPayload);
            }
        }
        previous = Some((start, end));
        item(data, at, 0)?;
    }
    Ok(())
}

fn item(data: &[u8], at: &mut usize, depth: u8) -> Result<(), CodecError> {
    if depth > 8 {
        return Err(CodecError::InvalidPayload);
    }
    let (major, value, additional) = head(data, at)?;
    match major {
        0 | 1 => Ok(()),
        2 | 3 => {
            let len = usize::try_from(value).map_err(|_| CodecError::InvalidPayload)?;
            let end = (*at).checked_add(len).ok_or(CodecError::InvalidPayload)?;
            if end > data.len() {
                return Err(CodecError::InvalidPayload);
            }
            if major == 3 && core::str::from_utf8(&data[*at..end]).is_err() {
                return Err(CodecError::InvalidPayload);
            }
            *at = end;
            Ok(())
        }
        4 => {
            if value > data.len() as u64 {
                return Err(CodecError::InvalidPayload);
            }
            for _ in 0..value {
                item(data, at, depth + 1)?;
            }
            Ok(())
        }
        5 => {
            if value > data.len() as u64 {
                return Err(CodecError::InvalidPayload);
            }
            let mut previous: Option<(usize, usize)> = None;
            for _ in 0..value {
                let start = *at;
                item(data, at, depth + 1)?;
                let end = *at;
                if let Some((a, b)) = previous {
                    if canonical_cmp(&data[a..b], &data[start..end]) != core::cmp::Ordering::Less {
                        return Err(CodecError::InvalidPayload);
                    }
                }
                previous = Some((start, end));
                item(data, at, depth + 1)?;
            }
            Ok(())
        }
        6 => Err(CodecError::InvalidPayload),
        7 => simple_or_float(value, additional),
        _ => Err(CodecError::InvalidPayload),
    }
}

fn uint(data: &[u8], at: &mut usize) -> Result<u64, CodecError> {
    let (major, value, _) = head(data, at)?;
    if major != 0 {
        return Err(CodecError::InvalidPayload);
    }
    Ok(value)
}

fn head(data: &[u8], at: &mut usize) -> Result<(u8, u64, u8), CodecError> {
    let first = *data.get(*at).ok_or(CodecError::InvalidPayload)?;
    *at += 1;
    let major = first >> 5;
    let ai = first & 31;
    let value = match ai {
        n @ 0..=23 => n as u64,
        24 => {
            let v = *data.get(*at).ok_or(CodecError::InvalidPayload)? as u64;
            *at += 1;
            if (major == 7 && v < 32) || (major != 7 && v < 24) {
                return Err(CodecError::InvalidPayload);
            }
            v
        }
        25 => {
            let end = (*at).checked_add(2).ok_or(CodecError::InvalidPayload)?;
            let b = data.get(*at..end).ok_or(CodecError::InvalidPayload)?;
            *at = end;
            let v = u16::from_be_bytes([b[0], b[1]]) as u64;
            if major != 7 && v <= 0xff {
                return Err(CodecError::InvalidPayload);
            }
            v
        }
        26 => {
            let end = (*at).checked_add(4).ok_or(CodecError::InvalidPayload)?;
            let b = data.get(*at..end).ok_or(CodecError::InvalidPayload)?;
            *at = end;
            let v = u32::from_be_bytes([b[0], b[1], b[2], b[3]]) as u64;
            if major != 7 && v <= 0xffff {
                return Err(CodecError::InvalidPayload);
            }
            v
        }
        27 => {
            let end = (*at).checked_add(8).ok_or(CodecError::InvalidPayload)?;
            let b = data.get(*at..end).ok_or(CodecError::InvalidPayload)?;
            *at = end;
            let v = u64::from_be_bytes([b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7]]);
            if major != 7 && v <= 0xffff_ffff {
                return Err(CodecError::InvalidPayload);
            }
            v
        }
        _ => return Err(CodecError::InvalidPayload),
    };
    Ok((major, value, ai))
}

fn simple_or_float(value: u64, ai: u8) -> Result<(), CodecError> {
    match ai {
        0..=23 => Ok(()),
        24 => {
            if value >= 32 {
                Ok(())
            } else {
                Err(CodecError::InvalidPayload)
            }
        }
        25 => {
            let bits = value as u16;
            if bits & 0x7c00 == 0x7c00 && bits & 0x03ff != 0 && bits != 0x7e00 {
                Err(CodecError::InvalidPayload)
            } else {
                Ok(())
            }
        }
        26 => {
            let f = f32::from_bits(value as u32);
            if f.is_nan() || half_to_f32(f32_to_half(f)) == f {
                Err(CodecError::InvalidPayload)
            } else {
                Ok(())
            }
        }
        27 => {
            let f = f64::from_bits(value);
            if f.is_nan() || (f as f32) as f64 == f {
                Err(CodecError::InvalidPayload)
            } else {
                Ok(())
            }
        }
        _ => Err(CodecError::InvalidPayload),
    }
}

fn canonical_cmp(a: &[u8], b: &[u8]) -> core::cmp::Ordering {
    a.len().cmp(&b.len()).then_with(|| a.cmp(b))
}

fn f32_to_half(f: f32) -> u16 {
    let bits = f.to_bits();
    let sign = ((bits >> 16) & 0x8000) as u16;
    let exp = ((bits >> 23) & 0xff) as i32;
    let mant = bits & 0x7f_ffff;
    if exp == 0xff {
        return if mant == 0 {
            sign | 0x7c00
        } else {
            sign | 0x7e00
        };
    }
    let mut he = exp - 127 + 15;
    if he >= 31 {
        return sign | 0x7c00;
    }
    if he <= 0 {
        if he < -10 {
            return sign;
        }
        let sig = mant | 0x80_0000;
        let shift = (14 - he) as u32;
        let mut hm = (sig >> shift) as u16;
        let rem = sig & ((1u32 << shift) - 1);
        let half = 1u32 << (shift - 1);
        if rem > half || (rem == half && hm & 1 != 0) {
            hm += 1;
        }
        return sign | hm;
    }
    let mut hm = (mant >> 13) as u16;
    let rem = mant & 0x1fff;
    if rem > 0x1000 || (rem == 0x1000 && hm & 1 != 0) {
        hm += 1;
        if hm == 0x400 {
            hm = 0;
            he += 1;
            if he >= 31 {
                return sign | 0x7c00;
            }
        }
    }
    sign | ((he as u16) << 10) | hm
}

fn half_to_f32(bits: u16) -> f32 {
    let sign = ((bits & 0x8000) as u32) << 16;
    let exp = (bits >> 10) & 0x1f;
    let mant = (bits & 0x03ff) as u32;
    let raw = match exp {
        0 if mant == 0 => sign,
        0 => {
            let mut m = mant;
            let mut e = -14i32;
            while m & 0x400 == 0 {
                m <<= 1;
                e -= 1;
            }
            m &= 0x3ff;
            sign | (((e + 127) as u32) << 23) | (m << 13)
        }
        0x1f => sign | 0x7f80_0000 | (mant << 13),
        _ => sign | (((exp as u32 - 15 + 127) << 23) | (mant << 13)),
    };
    f32::from_bits(raw)
}

/// Top-level CBOR map key carrying the optional fall-confirmation extension.
pub const FALL_CONFIRMATION_EXTENSION_KEY: u64 = 128;
/// Maximum number of corroborating evidence sources represented in one extension.
pub const MAX_FALL_CORROBORATION_SOURCES: usize = 4;

/// Policy state attached to a fall candidate.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallConfirmationState {
    /// A candidate exists but has not satisfied confirmation policy.
    CandidateNeedsReview,
    /// The configured policy accepted the candidate and its required corroboration.
    ConfirmedByPolicy,
}

/// Reason why a candidate remains unconfirmed.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallConfirmationReason {
    /// No rejection reason; required for a policy-confirmed state.
    None,
    /// Candidate timestamp is later than the common evaluation time.
    CandidateFromFuture,
    /// Candidate is outside the configured freshness window.
    CandidateStale,
    /// Candidate policy version does not match the evaluated policy.
    CandidatePolicyVersionMismatch,
    /// Evidence uses a different clock domain from the candidate.
    ClockDomainMismatch,
    /// Required independent corroboration was not available.
    InsufficientCorroboration,
}

/// Validity state reported by the motion evidence source.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallMotionStatus {
    /// Motion data passed source validity checks.
    Valid,
    /// The source reported a fault.
    Fault,
    /// No motion sample was available.
    Missing,
    /// The sample exceeded its freshness bound.
    Stale,
    /// The source reported a saturated measurement.
    Saturated,
    /// The sample failed validation.
    Invalid,
    /// A transport-level failure prevented reliable acquisition.
    TransportFault,
    /// The sensor device reported an internal fault.
    DeviceFault,
    /// The sensor FIFO overran before the sample was consumed.
    FifoOverrun,
}

/// Quality classification for motion evidence.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallMotionQuality {
    /// Evidence is valid and suitable for policy evaluation.
    Valid,
    /// The sensor or algorithm is still in its warm-up period.
    Warmup,
    /// Evidence quality is unavailable.
    Unavailable,
}

/// Provenance category for a corroborating evidence source.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FallCorroborationSourceKind {
    /// A distinct independent sensor source.
    IndependentSensor,
    /// A review action from an authorized operator.
    AuthorizedReview,
}

/// Identifies one accepted corroboration source.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FallCorroborationSource {
    /// Provenance category of this source.
    pub kind: FallCorroborationSourceKind,
    /// Stable nonzero identifier for the source within its configured domain.
    pub source_id: u32,
}

/// Stable identity and time window for the source fall candidate.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FallCandidateIdentity {
    /// Identifier of the active signal-processing profile.
    pub profile_id: u32,
    /// Revision of the active signal-processing profile.
    pub profile_revision: u32,
    /// Identifier of the sensor driver.
    pub driver_id: u32,
    /// Version of the sensor driver.
    pub driver_version: u32,
    /// Identifier of the effective sensor configuration.
    pub configuration_id: u32,
    /// First sequence number included in the candidate window.
    pub start_sequence: u64,
    /// Last sequence number included in the candidate window.
    pub end_sequence: u64,
    /// Candidate-window start time in the declared clock domain, in microseconds.
    pub start_timestamp_us: u64,
    /// Candidate-window end time in the declared clock domain, in microseconds.
    pub end_timestamp_us: u64,
}

/// Motion-source quality and quantization provenance for the candidate.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FallMotionEvidence {
    /// Source validity state.
    pub status: FallMotionStatus,
    /// Motion evidence quality classification.
    pub quality: FallMotionQuality,
    /// Acceleration quantization step in micro-metres per second squared.
    pub acceleration_lsb_micro_m_s2: u32,
    /// Angular-rate quantization step in micro-radians per second.
    pub angular_rate_lsb_micro_rad_s: u32,
    /// Version of the algorithm that produced the motion evidence.
    pub algorithm_version: u16,
}

/// Optional policy-confirmation evidence attached to a v1 alert-event.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct FallConfirmationExtension {
    /// Candidate or policy-confirmed state.
    pub state: FallConfirmationState,
    /// Reason code explaining a candidate-needs-review state.
    pub reason: FallConfirmationReason,
    /// Identity and time window of the source candidate.
    pub candidate: FallCandidateIdentity,
    /// Motion validity, quality and quantization evidence.
    pub motion: FallMotionEvidence,
    /// Version of the policy that admitted the candidate.
    pub candidate_policy_version: u16,
    /// Version of the policy that evaluated corroboration.
    pub confirmation_policy_version: u16,
    /// Bounded set of accepted corroboration sources.
    pub accepted_sources: [Option<FallCorroborationSource>; MAX_FALL_CORROBORATION_SOURCES],
    /// Number of populated accepted-source entries.
    pub accepted_source_count: u8,
    /// Number of independent sources required by confirmation policy.
    pub required_independent_sources: u8,
    /// Number of rejected evidence items considered by the policy.
    pub rejected_evidence_count: u8,
    /// Common evaluation timestamp in microseconds.
    pub common_timestamp_us: u64,
    /// Identifier of the clock domain used by the candidate and evidence.
    pub clock_domain_id: u32,
}

fn fall_extension_error() -> CodecError {
    CodecError::InvalidPayload
}

fn read_fall_map_len(data: &[u8], at: &mut usize, expected: usize) -> Result<(), CodecError> {
    let (major, len, _) = head(data, at)?;
    if major != 5 || len != expected as u64 {
        return Err(fall_extension_error());
    }
    Ok(())
}

fn read_fall_array_len(data: &[u8], at: &mut usize, maximum: usize) -> Result<usize, CodecError> {
    let (major, len, _) = head(data, at)?;
    if major != 4 || len > maximum as u64 {
        return Err(fall_extension_error());
    }
    Ok(len as usize)
}

fn read_fall_key(data: &[u8], at: &mut usize, expected: u64) -> Result<(), CodecError> {
    if uint(data, at)? != expected {
        return Err(fall_extension_error());
    }
    Ok(())
}

fn read_fall_u8(data: &[u8], at: &mut usize) -> Result<u8, CodecError> {
    let value = uint(data, at)?;
    if value > u8::MAX as u64 {
        return Err(fall_extension_error());
    }
    Ok(value as u8)
}

fn read_fall_u16_nonzero(data: &[u8], at: &mut usize) -> Result<u16, CodecError> {
    let value = uint(data, at)?;
    if value == 0 || value > u16::MAX as u64 {
        return Err(fall_extension_error());
    }
    Ok(value as u16)
}

fn read_fall_u32_nonzero(data: &[u8], at: &mut usize) -> Result<u32, CodecError> {
    let value = uint(data, at)?;
    if value == 0 || value > u32::MAX as u64 {
        return Err(fall_extension_error());
    }
    Ok(value as u32)
}

fn parse_fall_candidate_identity(
    data: &[u8],
    at: &mut usize,
) -> Result<FallCandidateIdentity, CodecError> {
    read_fall_map_len(data, at, 9)?;
    read_fall_key(data, at, 0)?;
    let profile_id = read_fall_u32_nonzero(data, at)?;
    read_fall_key(data, at, 1)?;
    let profile_revision = read_fall_u32_nonzero(data, at)?;
    read_fall_key(data, at, 2)?;
    let driver_id = read_fall_u32_nonzero(data, at)?;
    read_fall_key(data, at, 3)?;
    let driver_version = read_fall_u32_nonzero(data, at)?;
    read_fall_key(data, at, 4)?;
    let configuration_id = read_fall_u32_nonzero(data, at)?;
    read_fall_key(data, at, 5)?;
    let start_sequence = uint(data, at)?;
    read_fall_key(data, at, 6)?;
    let end_sequence = uint(data, at)?;
    read_fall_key(data, at, 7)?;
    let start_timestamp_us = uint(data, at)?;
    read_fall_key(data, at, 8)?;
    let end_timestamp_us = uint(data, at)?;
    if start_sequence >= end_sequence || start_timestamp_us > end_timestamp_us {
        return Err(fall_extension_error());
    }
    Ok(FallCandidateIdentity {
        profile_id,
        profile_revision,
        driver_id,
        driver_version,
        configuration_id,
        start_sequence,
        end_sequence,
        start_timestamp_us,
        end_timestamp_us,
    })
}

fn parse_fall_motion_evidence(
    data: &[u8],
    at: &mut usize,
) -> Result<FallMotionEvidence, CodecError> {
    read_fall_map_len(data, at, 5)?;
    read_fall_key(data, at, 0)?;
    let status = match read_fall_u8(data, at)? {
        0 => FallMotionStatus::Valid,
        1 => FallMotionStatus::Fault,
        2 => FallMotionStatus::Missing,
        3 => FallMotionStatus::Stale,
        4 => FallMotionStatus::Saturated,
        5 => FallMotionStatus::Invalid,
        6 => FallMotionStatus::TransportFault,
        7 => FallMotionStatus::DeviceFault,
        8 => FallMotionStatus::FifoOverrun,
        _ => return Err(fall_extension_error()),
    };
    read_fall_key(data, at, 1)?;
    let quality = match read_fall_u8(data, at)? {
        0 => FallMotionQuality::Valid,
        1 => FallMotionQuality::Warmup,
        2 => FallMotionQuality::Unavailable,
        _ => return Err(fall_extension_error()),
    };
    read_fall_key(data, at, 2)?;
    let acceleration_lsb_micro_m_s2 = read_fall_u32_nonzero(data, at)?;
    read_fall_key(data, at, 3)?;
    let angular_rate_lsb_micro_rad_s = read_fall_u32_nonzero(data, at)?;
    read_fall_key(data, at, 4)?;
    let algorithm_version = read_fall_u16_nonzero(data, at)?;
    Ok(FallMotionEvidence {
        status,
        quality,
        acceleration_lsb_micro_m_s2,
        angular_rate_lsb_micro_rad_s,
        algorithm_version,
    })
}

fn parse_fall_sources(
    data: &[u8],
    at: &mut usize,
) -> Result<
    (
        [Option<FallCorroborationSource>; MAX_FALL_CORROBORATION_SOURCES],
        usize,
    ),
    CodecError,
> {
    let count = read_fall_array_len(data, at, MAX_FALL_CORROBORATION_SOURCES)?;
    let mut sources = [None; MAX_FALL_CORROBORATION_SOURCES];
    for slot in sources.iter_mut().take(count) {
        read_fall_map_len(data, at, 2)?;
        read_fall_key(data, at, 0)?;
        let kind = match read_fall_u8(data, at)? {
            0 => FallCorroborationSourceKind::IndependentSensor,
            1 => FallCorroborationSourceKind::AuthorizedReview,
            _ => return Err(fall_extension_error()),
        };
        read_fall_key(data, at, 1)?;
        let source_id = read_fall_u32_nonzero(data, at)?;
        *slot = Some(FallCorroborationSource { kind, source_id });
    }
    for i in 0..count {
        for j in 0..i {
            if sources[i] == sources[j] {
                return Err(fall_extension_error());
            }
        }
    }
    Ok((sources, count))
}

fn parse_fall_confirmation_extension(
    data: &[u8],
    at: &mut usize,
) -> Result<FallConfirmationExtension, CodecError> {
    read_fall_map_len(data, at, 12)?;
    read_fall_key(data, at, 0)?;
    let state = match read_fall_u8(data, at)? {
        0 => FallConfirmationState::CandidateNeedsReview,
        1 => FallConfirmationState::ConfirmedByPolicy,
        _ => return Err(fall_extension_error()),
    };
    read_fall_key(data, at, 1)?;
    let reason = match read_fall_u8(data, at)? {
        0 => FallConfirmationReason::None,
        1 => FallConfirmationReason::CandidateFromFuture,
        2 => FallConfirmationReason::CandidateStale,
        3 => FallConfirmationReason::CandidatePolicyVersionMismatch,
        4 => FallConfirmationReason::ClockDomainMismatch,
        5 => FallConfirmationReason::InsufficientCorroboration,
        _ => return Err(fall_extension_error()),
    };
    read_fall_key(data, at, 2)?;
    let candidate = parse_fall_candidate_identity(data, at)?;
    read_fall_key(data, at, 3)?;
    let motion = parse_fall_motion_evidence(data, at)?;
    read_fall_key(data, at, 4)?;
    let candidate_policy_version = read_fall_u16_nonzero(data, at)?;
    read_fall_key(data, at, 5)?;
    let confirmation_policy_version = read_fall_u16_nonzero(data, at)?;
    read_fall_key(data, at, 6)?;
    let (accepted_sources, source_len) = parse_fall_sources(data, at)?;
    read_fall_key(data, at, 7)?;
    let accepted_source_count = read_fall_u8(data, at)?;
    read_fall_key(data, at, 8)?;
    let rejected_evidence_count = read_fall_u8(data, at)?;
    read_fall_key(data, at, 9)?;
    let common_timestamp_us = uint(data, at)?;
    read_fall_key(data, at, 10)?;
    let clock_domain_id = read_fall_u32_nonzero(data, at)?;
    read_fall_key(data, at, 11)?;
    let required_independent_sources = read_fall_u8(data, at)?;

    if accepted_source_count as usize != source_len
        || required_independent_sources == 0
        || required_independent_sources as usize > MAX_FALL_CORROBORATION_SOURCES
    {
        return Err(fall_extension_error());
    }

    match state {
        FallConfirmationState::ConfirmedByPolicy => {
            if reason != FallConfirmationReason::None
                || motion.status != FallMotionStatus::Valid
                || motion.quality != FallMotionQuality::Valid
                || accepted_source_count < required_independent_sources
            {
                return Err(fall_extension_error());
            }
        }
        FallConfirmationState::CandidateNeedsReview => {
            if reason == FallConfirmationReason::None {
                return Err(fall_extension_error());
            }
            if reason == FallConfirmationReason::InsufficientCorroboration
                && accepted_source_count >= required_independent_sources
            {
                return Err(fall_extension_error());
            }
        }
    }

    Ok(FallConfirmationExtension {
        state,
        reason,
        candidate,
        motion,
        candidate_policy_version,
        confirmation_policy_version,
        accepted_sources,
        accepted_source_count,
        required_independent_sources,
        rejected_evidence_count,
        common_timestamp_us,
        clock_domain_id,
    })
}

/// Decode the optional key-128 fall-confirmation extension from a validated
/// protocol-v1 alert-event payload. Existing type-4 payloads without key 128
/// remain valid and return None. Key 128 on another message type is rejected.
pub fn decode_fall_confirmation_extension(
    frame: &DecodedFrame<'_>,
) -> Result<Option<FallConfirmationExtension>, CodecError> {
    let message_type = validate_payload(frame.payload)?;
    if message_type != frame.message_type {
        return Err(fall_extension_error());
    }
    let mut at = 0;
    let (major, map_len, _) = head(frame.payload, &mut at)?;
    if major != 5 {
        return Err(fall_extension_error());
    }
    let mut extension = None;
    for _ in 0..map_len {
        let key = uint(frame.payload, &mut at)?;
        if key == FALL_CONFIRMATION_EXTENSION_KEY {
            if frame.message_type != 4 || extension.is_some() {
                return Err(fall_extension_error());
            }
            extension = Some(parse_fall_confirmation_extension(frame.payload, &mut at)?);
        } else {
            item(frame.payload, &mut at, 0)?;
        }
    }
    if at != frame.payload.len() {
        return Err(fall_extension_error());
    }
    Ok(extension)
}

impl<'a> DecodedFrame<'a> {
    /// Return the typed optional fall-confirmation evidence for this frame.
    pub fn fall_confirmation_extension(
        &self,
    ) -> Result<Option<FallConfirmationExtension>, CodecError> {
        decode_fall_confirmation_extension(self)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const KEY: [u8; 32] = [
        0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
        25, 26, 27, 28, 29, 30, 31,
    ];
    const PAYLOAD: [u8; 8] = [0xa2, 0x00, 0x01, 0x01, 0xa1, 0x00, 0x18, 0x7b];
    // Independently generated with Python cryptography 46.0.4 ChaCha20Poly1305;
    // CRC-32C was computed with a separate reflected Castagnoli reference routine.
    const EXPECTED: [u8; 64] = [
        0x01, 0x00, 0x01, 0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x00, 0x00, 0x00,
        0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x07, 0x5b,
        0xcd, 0x15, 0x00, 0x08, 0x00, 0x00, 0x43, 0x0a, 0xe4, 0x0e, 0x5e, 0xd4, 0x6f, 0x7f, 0x42,
        0xd2, 0x3a, 0x1b, 0x66, 0x4c, 0x48, 0x0c, 0xb4, 0x2f, 0xa8, 0xe8, 0xf5, 0x3b, 0x12, 0xa8,
        0x5d, 0xd4, 0x3e, 0xbc,
    ];

    #[test]
    fn test_codec_golden_vectors() {
        assert_eq!(crc32c(b"123456789"), 0xe306_9283);
        let h = FrameHeader {
            device_id: 0x0102_0304_0506_0708,
            key_epoch: 1,
            sequence: 1,
            monotonic_timestamp_us: 123_456_789,
        };
        let mut frame = [0u8; MAX_FRAME_LEN];
        let n = encode_frame(&KEY, h, &PAYLOAD, &mut frame).unwrap();
        assert_eq!(&frame[..n], &EXPECTED);
        let mut plain = [0u8; MAX_PAYLOAD_LEN];
        let decoded = decode_frame(&KEY, &EXPECTED, &mut plain).unwrap();
        assert_eq!(decoded.header, h);
        assert_eq!(decoded.message_type, 1);
        assert_eq!(decoded.payload, PAYLOAD);
    }

    #[test]
    fn test_malformed_frames() {
        let mut plain = [0u8; MAX_PAYLOAD_LEN];
        assert_eq!(
            decode_frame(&KEY, &EXPECTED[..63], &mut plain),
            Err(CodecError::LengthMismatch)
        );
        let mut bad = EXPECTED;
        bad[10] ^= 1;
        assert_eq!(
            decode_frame(&KEY, &bad, &mut plain),
            Err(CodecError::CrcMismatch)
        );
        let mut bad_header = EXPECTED;
        bad_header[3] = 1;
        let crc = crc32c(&bad_header[..60]);
        bad_header[60..64].copy_from_slice(&crc.to_be_bytes());
        assert_eq!(
            decode_frame(&KEY, &bad_header, &mut plain),
            Err(CodecError::InvalidHeader)
        );
        let mut wrong = KEY;
        wrong[0] ^= 0xff;
        assert_eq!(
            decode_frame(&wrong, &EXPECTED, &mut plain),
            Err(CodecError::AuthenticationFailed)
        );
        let mut appended = EXPECTED.to_vec();
        appended.push(0);
        assert_eq!(
            decode_frame(&KEY, &appended, &mut plain),
            Err(CodecError::LengthMismatch)
        );
    }

    #[test]
    fn test_rust_python_codec_parity() {
        let h = FrameHeader {
            device_id: 0x0102_0304_0506_0708,
            key_epoch: 1,
            sequence: 1,
            monotonic_timestamp_us: 123_456_789,
        };
        let mut frame = [0u8; MAX_FRAME_LEN];
        let n = encode_frame(&KEY, h, &PAYLOAD, &mut frame).unwrap();
        assert_eq!(&frame[..n], &EXPECTED);
    }

    #[test]
    fn replay_window_rejects_duplicate_and_stale_sequences() {
        let mut w = ReplayWindow::default();
        assert!(w.would_accept(10));
        w.commit(10).unwrap();
        w.commit(12).unwrap();
        assert!(w.would_accept(11));
        w.commit(11).unwrap();
        assert!(!w.would_accept(11));
        w.commit(100).unwrap();
        assert!(!w.would_accept(36));
        assert!(w.would_accept(37));
    }

    #[test]
    fn replay_window_restore_rejects_bits_beyond_sequence_zero() {
        assert!(ReplayWindow::restore(false, 0, 0).is_ok());
        assert!(ReplayWindow::restore(true, 1, 1).is_ok());
        assert_eq!(
            ReplayWindow::restore(true, 1, 3),
            Err(CodecError::ReplayRejected)
        );
        assert_eq!(
            ReplayWindow::restore(true, 63, 1u64 << 63),
            Err(CodecError::ReplayRejected)
        );
        assert!(ReplayWindow::restore(true, 64, (1u64 << 63) | 1).is_ok());
    }

    #[test]
    fn maximum_payload_produces_exactly_maximum_frame() {
        let mut payload = [0x55u8; MAX_PAYLOAD_LEN];
        payload[..8].copy_from_slice(&[0xa2, 0x00, 0x01, 0x01, 0xa1, 0x00, 0x59, 0x01]);
        payload[8] = 0xbf;
        let h = FrameHeader {
            device_id: 1,
            key_epoch: 1,
            sequence: 1,
            monotonic_timestamp_us: 1,
        };
        let mut frame = [0u8; MAX_FRAME_LEN];
        let length = encode_frame(&KEY, h, &payload, &mut frame).unwrap();
        assert_eq!(length, MAX_FRAME_LEN);
        let mut plain = [0u8; MAX_PAYLOAD_LEN];
        assert_eq!(
            decode_frame(&KEY, &frame, &mut plain).unwrap().payload,
            &payload
        );
    }

    #[test]
    fn deterministic_cbor_rejects_noncanonical_and_critical_keys() {
        let noncanonical = [0xa2, 0x00, 0x01, 0x01, 0xa1, 0x00, 0x18, 0x01];
        let critical = [0xa3, 0x00, 0x01, 0x01, 0xa0, 0x02, 0x00];
        let unsorted = [0xa2, 0x01, 0xa0, 0x00, 0x01];
        assert_eq!(
            validate_payload(&noncanonical),
            Err(CodecError::InvalidPayload)
        );
        assert_eq!(validate_payload(&critical), Err(CodecError::InvalidPayload));
        assert_eq!(validate_payload(&unsorted), Err(CodecError::InvalidPayload));
    }
}

#[cfg(test)]
mod fall_confirmation_extension_tests {
    use super::*;
    use std::vec::Vec;

    fn push_head(out: &mut Vec<u8>, major: u8, value: u64) {
        let prefix = major << 5;
        if value < 24 {
            out.push(prefix | value as u8);
        } else if value <= u8::MAX as u64 {
            out.push(prefix | 24);
            out.push(value as u8);
        } else if value <= u16::MAX as u64 {
            out.push(prefix | 25);
            out.extend_from_slice(&(value as u16).to_be_bytes());
        } else if value <= u32::MAX as u64 {
            out.push(prefix | 26);
            out.extend_from_slice(&(value as u32).to_be_bytes());
        } else {
            out.push(prefix | 27);
            out.extend_from_slice(&value.to_be_bytes());
        }
    }

    fn push_uint(out: &mut Vec<u8>, value: u64) {
        push_head(out, 0, value);
    }

    fn push_map(out: &mut Vec<u8>, length: usize) {
        push_head(out, 5, length as u64);
    }

    fn push_array(out: &mut Vec<u8>, length: usize) {
        push_head(out, 4, length as u64);
    }

    fn push_source(out: &mut Vec<u8>, kind: u8, source_id: u32) {
        push_map(out, 2);
        push_uint(out, 0);
        push_uint(out, kind as u64);
        push_uint(out, 1);
        push_uint(out, source_id as u64);
    }

    fn alert_payload(
        state: u8,
        reason: u8,
        sources: &[(u8, u32)],
        accepted_source_count: u8,
        required_independent_sources: u8,
        common_timestamp_us: u64,
        end_sequence: u64,
    ) -> Vec<u8> {
        let mut out = Vec::new();
        push_map(&mut out, 3);
        push_uint(&mut out, 0);
        push_uint(&mut out, 4);
        push_uint(&mut out, 1);
        push_map(&mut out, 0);
        push_uint(&mut out, FALL_CONFIRMATION_EXTENSION_KEY);

        push_map(&mut out, 12);
        push_uint(&mut out, 0);
        push_uint(&mut out, state as u64);
        push_uint(&mut out, 1);
        push_uint(&mut out, reason as u64);

        push_uint(&mut out, 2);
        push_map(&mut out, 9);
        for (key, value) in [
            (0, 1),
            (1, 1),
            (2, 1),
            (3, 1),
            (4, 1),
            (5, 1),
            (6, end_sequence),
            (7, 10),
            (8, 20),
        ] {
            push_uint(&mut out, key);
            push_uint(&mut out, value);
        }

        push_uint(&mut out, 3);
        push_map(&mut out, 5);
        for (key, value) in [(0, 0), (1, 0), (2, 10), (3, 5), (4, 1)] {
            push_uint(&mut out, key);
            push_uint(&mut out, value);
        }

        push_uint(&mut out, 4);
        push_uint(&mut out, 1);
        push_uint(&mut out, 5);
        push_uint(&mut out, 1);
        push_uint(&mut out, 6);
        push_array(&mut out, sources.len());
        for (kind, source_id) in sources {
            push_source(&mut out, *kind, *source_id);
        }
        push_uint(&mut out, 7);
        push_uint(&mut out, accepted_source_count as u64);
        push_uint(&mut out, 8);
        push_uint(&mut out, 0);
        push_uint(&mut out, 9);
        push_uint(&mut out, common_timestamp_us);
        push_uint(&mut out, 10);
        push_uint(&mut out, 1);
        push_uint(&mut out, 11);
        push_uint(&mut out, required_independent_sources as u64);
        out
    }

    fn decoded_frame<'a>(payload: &'a [u8], message_type: u8) -> DecodedFrame<'a> {
        DecodedFrame {
            header: FrameHeader {
                device_id: 1,
                key_epoch: 1,
                sequence: 1,
                monotonic_timestamp_us: 0,
            },
            message_type,
            payload,
        }
    }

    #[test]
    fn legacy_alert_without_key_128_remains_valid() {
        let payload = [0xa2, 0x00, 0x04, 0x01, 0xa0];
        let frame = decoded_frame(&payload, 4);
        assert_eq!(decode_fall_confirmation_extension(&frame).unwrap(), None);
    }

    #[test]
    fn confirmed_alert_decodes_typed_policy_and_provenance() {
        let payload = alert_payload(1, 0, &[(0, 11), (1, 12)], 2, 2, 15, 2);
        let frame = decoded_frame(&payload, 4);
        let extension = decode_fall_confirmation_extension(&frame).unwrap().unwrap();
        assert_eq!(extension.state, FallConfirmationState::ConfirmedByPolicy);
        assert_eq!(extension.reason, FallConfirmationReason::None);
        assert_eq!(extension.candidate.profile_id, 1);
        assert_eq!(extension.candidate.driver_id, 1);
        assert_eq!(extension.candidate.start_sequence, 1);
        assert_eq!(extension.candidate.end_sequence, 2);
        assert_eq!(extension.motion.status, FallMotionStatus::Valid);
        assert_eq!(extension.motion.quality, FallMotionQuality::Valid);
        assert_eq!(extension.motion.algorithm_version, 1);
        assert_eq!(extension.accepted_source_count, 2);
        assert_eq!(extension.required_independent_sources, 2);
        assert_eq!(extension.common_timestamp_us, 15);
        assert_eq!(extension.clock_domain_id, 1);
    }

    #[test]
    fn candidate_needs_review_decodes_with_insufficient_corroboration() {
        let payload = alert_payload(0, 5, &[(0, 11)], 1, 2, 15, 2);
        let frame = decoded_frame(&payload, 4);
        let extension = decode_fall_confirmation_extension(&frame).unwrap().unwrap();
        assert_eq!(extension.state, FallConfirmationState::CandidateNeedsReview);
        assert_eq!(
            extension.reason,
            FallConfirmationReason::InsufficientCorroboration
        );
        assert_eq!(extension.accepted_source_count, 1);
    }

    #[test]
    fn key_128_is_rejected_on_non_alert_message_types() {
        let mut payload = alert_payload(1, 0, &[(0, 11), (1, 12)], 2, 2, 15, 2);
        payload[2] = 3;
        let frame = decoded_frame(&payload, 3);
        assert_eq!(
            decode_fall_confirmation_extension(&frame),
            Err(CodecError::InvalidPayload)
        );
    }

    #[test]
    fn accepted_source_count_must_match_unique_source_references() {
        let mismatch = alert_payload(0, 5, &[(0, 11)], 2, 2, 15, 2);
        let frame = decoded_frame(&mismatch, 4);
        assert_eq!(
            decode_fall_confirmation_extension(&frame),
            Err(CodecError::InvalidPayload)
        );

        let duplicate = alert_payload(1, 0, &[(0, 11), (0, 11)], 2, 2, 15, 2);
        let frame = decoded_frame(&duplicate, 4);
        assert_eq!(
            decode_fall_confirmation_extension(&frame),
            Err(CodecError::InvalidPayload)
        );
    }

    #[test]
    fn confirmation_requires_valid_motion_and_sufficient_sources() {
        let insufficient = alert_payload(1, 0, &[(0, 11)], 1, 2, 15, 2);
        let frame = decoded_frame(&insufficient, 4);
        assert_eq!(
            decode_fall_confirmation_extension(&frame),
            Err(CodecError::InvalidPayload)
        );

        let missing_reason = alert_payload(0, 0, &[], 0, 2, 15, 2);
        let frame = decoded_frame(&missing_reason, 4);
        assert_eq!(
            decode_fall_confirmation_extension(&frame),
            Err(CodecError::InvalidPayload)
        );
    }

    #[test]
    fn future_candidate_timestamp_is_preserved_for_review() {
        let payload = alert_payload(0, 1, &[], 0, 2, 30, 2);
        let frame = decoded_frame(&payload, 4);
        let extension = decode_fall_confirmation_extension(&frame).unwrap().unwrap();
        assert_eq!(extension.state, FallConfirmationState::CandidateNeedsReview);
        assert_eq!(
            extension.reason,
            FallConfirmationReason::CandidateFromFuture
        );
        assert_eq!(extension.common_timestamp_us, 30);
    }
}
