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

fn main() {
    let stdin = io::stdin();
    for line in stdin.lock().lines() {
        match line {
            Ok(line) => {
                let result = evaluate_line(&line);
                println!("{result}");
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
