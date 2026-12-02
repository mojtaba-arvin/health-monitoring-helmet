//! Dependency-free batch command bridge to the shared Rust core validator.

use std::io::{self, BufRead};

use helmet_core::{
    validate_observation, InputStatus, SampleCursor, SequenceNumber, TimestampMicros,
};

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

    if fields.next() != Some("v1") {
        return -1;
    }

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

    match validate_observation(previous, current, status) {
        Ok(()) => 0,
        Err(error) => error_code(error),
    }
}

fn parse_hex(input: &str) -> Option<Vec<u8>> {
    if input.len() % 2 != 0 {
        return None;
    }
    let mut output = Vec::with_capacity(input.len() / 2);
    for pair in input.as_bytes().chunks_exact(2) {
        let hi = (pair[0] as char).to_digit(16)?;
        let lo = (pair[1] as char).to_digit(16)?;
        output.push(((hi << 4) | lo) as u8);
    }
    Some(output)
}

fn to_hex(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut output = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        output.push(HEX[(byte >> 4) as usize] as char);
        output.push(HEX[(byte & 0x0f) as usize] as char);
    }
    output
}

fn protocol_line(line: &str) -> Option<String> {
    let mut fields = line.split_ascii_whitespace();
    match fields.next()? {
        "encode" => {
            let key = parse_hex(fields.next()?)?;
            let device_id = fields.next()?.parse::<u64>().ok()?;
            let key_epoch = fields.next()?.parse::<u32>().ok()?;
            let sequence = fields.next()?.parse::<u64>().ok()?;
            let timestamp = fields.next()?.parse::<u64>().ok()?;
            let payload = parse_hex(fields.next()?)?;
            if fields.next().is_some()
                || key.len() != 32
                || payload.len() > helmet_proto::MAX_PAYLOAD_LEN
            {
                return Some("err:invalid-input".into());
            }
            let key: [u8; 32] = key.try_into().ok()?;
            let header = helmet_proto::FrameHeader {
                device_id,
                key_epoch,
                sequence,
                monotonic_timestamp_us: timestamp,
            };
            let mut output = [0u8; helmet_proto::MAX_FRAME_LEN];
            match helmet_proto::encode_frame(&key, header, &payload, &mut output) {
                Ok(length) => Some(format!("ok:{}", to_hex(&output[..length]))),
                Err(_) => Some("err:encode-rejected".into()),
            }
        }
        "decode" => {
            let key = parse_hex(fields.next()?)?;
            let frame = parse_hex(fields.next()?)?;
            if fields.next().is_some()
                || key.len() != 32
                || frame.len() > helmet_proto::MAX_FRAME_LEN
            {
                return Some("err:invalid-input".into());
            }
            let key: [u8; 32] = key.try_into().ok()?;
            let mut plaintext = [0u8; helmet_proto::MAX_PAYLOAD_LEN];
            match helmet_proto::decode_frame(&key, &frame, &mut plaintext) {
                Ok(decoded) => Some(format!(
                    "ok:{}:{}:{}:{}:{}:{}",
                    decoded.header.device_id,
                    decoded.header.key_epoch,
                    decoded.header.sequence,
                    decoded.header.monotonic_timestamp_us,
                    decoded.message_type,
                    to_hex(decoded.payload)
                )),
                Err(_) => Some("err:decode-rejected".into()),
            }
        }
        _ => None,
    }
}

fn main() {
    let stdin = io::stdin();
    for line in stdin.lock().lines() {
        match line {
            Ok(line) => {
                if let Some(result) = protocol_line(&line) {
                    println!("{result}");
                } else {
                    println!("{}", evaluate_line(&line));
                }
            }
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
}
