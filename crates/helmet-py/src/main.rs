//! Command bridge for the shared Rust core validator and protocol codec.

use std::fmt::Write as _;
use std::io::{self, BufRead};

use helmet_core::{
    validate_observation, validate_sequence, validate_timestamp, InputStatus, SampleCursor,
    SequenceNumber, TimestampMicros,
};
use helmet_proto::{decode_frame, encode_frame, FrameHeader, MAX_FRAME_LEN, MAX_PAYLOAD_LEN};

fn input_status(code: u8) -> Option<InputStatus> {
    match code {
        0 => Some(InputStatus::Valid),
        1 => Some(InputStatus::Fault),
        2 => Some(InputStatus::Missing),
        3 => Some(InputStatus::Stale),
        4 => Some(InputStatus::Saturated),
        5 => Some(InputStatus::Invalid),
        6 => Some(InputStatus::TransportFault),
        7 => Some(InputStatus::DeviceFault),
        8 => Some(InputStatus::FifoOverrun),
        _ => None,
    }
}

fn error_code(error: helmet_core::ProcessingError) -> i32 {
    match error {
        helmet_core::ProcessingError::InputFault(status) => {
            let code = match status {
                InputStatus::Valid => 0,
                InputStatus::Fault => 1,
                InputStatus::Missing => 2,
                InputStatus::Stale => 3,
                InputStatus::Saturated => 4,
                InputStatus::Invalid => 5,
                InputStatus::TransportFault => 6,
                InputStatus::DeviceFault => 7,
                InputStatus::FifoOverrun => 8,
            };
            100 + code
        }
        helmet_core::ProcessingError::NonMonotonicTimestamp => 20,
        helmet_core::ProcessingError::NonIncreasingSequence => 21,
    }
}

fn evaluate_line(line: &str) -> i32 {
    let mut fields = line.split_ascii_whitespace();

    let mode = match fields.next() {
        Some("v1") => false,
        Some("t1") => true,
        _ => return -1,
    };

    let has_previous = match fields.next().and_then(|value| value.parse::<u8>().ok()) {
        Some(value @ 0..=1) => value == 1,
        _ => return -1,
    };
    let previous_timestamp = match fields.next().and_then(|value| value.parse::<u64>().ok()) {
        Some(value) => value,
        None => return -1,
    };
    let previous_sequence = match fields.next().and_then(|value| value.parse::<u64>().ok()) {
        Some(value) => value,
        None => return -1,
    };
    let current_timestamp = match fields.next().and_then(|value| value.parse::<u64>().ok()) {
        Some(value) => value,
        None => return -1,
    };
    let current_sequence = match fields.next().and_then(|value| value.parse::<u64>().ok()) {
        Some(value) => value,
        None => return -1,
    };
    let status_code = match fields.next().and_then(|value| value.parse::<u8>().ok()) {
        Some(value) => value,
        None => return -1,
    };

    if fields.next().is_some() {
        return -1;
    }

    let status = match input_status(status_code) {
        Some(status) => status,
        None => return -1,
    };
    let previous = if has_previous {
        Some(SampleCursor {
            timestamp: TimestampMicros(previous_timestamp),
            sequence: SequenceNumber(previous_sequence),
        })
    } else {
        None
    };
    let current = SampleCursor {
        timestamp: TimestampMicros(current_timestamp),
        sequence: SequenceNumber(current_sequence),
    };

    // Trace replay validates ordering for every row, including rows whose
    // InputStatus is non-valid. The existing v1 command retains its historical
    // fault-first behavior for compatibility.
    if mode {
        if let Some(previous) = previous {
            if validate_timestamp(previous.timestamp, current.timestamp).is_err() {
                return 20;
            }
            if validate_sequence(previous.sequence, current.sequence).is_err() {
                return 21;
            }
        }
    }

    match validate_observation(previous, current, status) {
        Ok(()) => 0,
        Err(error) => error_code(error),
    }
}

fn parse_hex(value: &str, max_bytes: usize) -> Option<Vec<u8>> {
    if value.is_empty() || value.len() % 2 != 0 || value.len() / 2 > max_bytes {
        return None;
    }
    let mut bytes = Vec::with_capacity(value.len() / 2);
    for pair in value.as_bytes().chunks_exact(2) {
        let pair = core::str::from_utf8(pair).ok()?;
        bytes.push(u8::from_str_radix(pair, 16).ok()?);
    }
    Some(bytes)
}

fn encode_hex(bytes: &[u8]) -> String {
    let mut output = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        let _ = write!(&mut output, "{byte:02x}");
    }
    output
}

fn protocol_line(line: &str) -> Option<String> {
    let mut fields = line.split_ascii_whitespace();
    match fields.next()? {
        "encode" => {
            let key: [u8; 32] = parse_hex(fields.next()?, 32)?.try_into().ok()?;
            let device_id = fields.next()?.parse::<u64>().ok()?;
            let key_epoch = fields.next()?.parse::<u32>().ok()?;
            let sequence = fields.next()?.parse::<u64>().ok()?;
            let monotonic_timestamp_us = fields.next()?.parse::<u64>().ok()?;
            let payload = parse_hex(fields.next()?, MAX_PAYLOAD_LEN)?;
            if fields.next().is_some() {
                return None;
            }
            let header = FrameHeader {
                device_id,
                key_epoch,
                sequence,
                monotonic_timestamp_us,
            };
            let mut frame = [0u8; MAX_FRAME_LEN];
            let length = encode_frame(&key, header, &payload, &mut frame).ok()?;
            Some(format!("ok:{}", encode_hex(&frame[..length])))
        }
        "decode" => {
            let key: [u8; 32] = parse_hex(fields.next()?, 32)?.try_into().ok()?;
            let frame = parse_hex(fields.next()?, MAX_FRAME_LEN)?;
            if fields.next().is_some() {
                return None;
            }
            let mut plaintext = [0u8; MAX_PAYLOAD_LEN];
            let decoded = decode_frame(&key, &frame, &mut plaintext).ok()?;
            Some(format!(
                "ok:{}:{}:{}:{}:{}:{}",
                decoded.header.device_id,
                decoded.header.key_epoch,
                decoded.header.sequence,
                decoded.header.monotonic_timestamp_us,
                decoded.message_type,
                encode_hex(decoded.payload),
            ))
        }
        _ => None,
    }
}

fn main() {
    let stdin = io::stdin();
    for line in stdin.lock().lines() {
        match line {
            Ok(line) if line.starts_with("encode ") || line.starts_with("decode ") => {
                println!(
                    "{}",
                    protocol_line(&line).unwrap_or_else(|| "-1".to_owned())
                );
            }
            Ok(line) => println!("{}", evaluate_line(&line)),
            Err(_) => {
                println!("-1");
                break;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const KEY: [u8; 32] = [
        0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
        25, 26, 27, 28, 29, 30, 31,
    ];
    const PAYLOAD: &str = "a2000101a100187b";

    #[test]
    fn accepts_valid_observations() {
        assert_eq!(evaluate_line("v1 0 0 0 1 1 0"), 0);
        assert_eq!(evaluate_line("v1 1 10 10 11 11 0"), 0);
    }

    #[test]
    fn preserves_core_error_codes() {
        assert_eq!(evaluate_line("v1 1 10 10 11 11 3"), 103);
        assert_eq!(evaluate_line("v1 1 10 10 10 11 0"), 20);
        assert_eq!(evaluate_line("v1 1 10 10 11 10 0"), 21);
    }

    #[test]
    fn rejects_malformed_or_unknown_protocol_values() {
        assert_eq!(evaluate_line("v2 0 0 0 1 1 0"), -1);
        assert_eq!(evaluate_line("v1 2 0 0 1 1 0"), -1);
        assert_eq!(evaluate_line("v1 0 0 0 1 1 9"), -1);
        assert_eq!(evaluate_line("v1 0 0 0 1 1 0 extra"), -1);
    }

    #[test]
    fn protocol_cli_round_trips_one_authenticated_frame() {
        let encoded = protocol_line(&format!(
            "encode {} 72623859790382856 1 1 123456789 {PAYLOAD}",
            encode_hex(&KEY)
        ))
        .unwrap();
        assert!(encoded.starts_with("ok:"));
        let decoded =
            protocol_line(&format!("decode {} {}", encode_hex(&KEY), &encoded[3..])).unwrap();
        assert_eq!(
            decoded,
            "ok:72623859790382856:1:1:123456789:1:a2000101a100187b"
        );
    }

    #[test]
    fn protocol_cli_rejects_oversized_and_malformed_input() {
        assert!(protocol_line("encode 00 1 1 1 1 00").is_none());
        assert!(protocol_line("decode 0000 00").is_none());
        assert!(protocol_line("encode 0000 1 1 1 1 00 extra").is_none());
    }
}
