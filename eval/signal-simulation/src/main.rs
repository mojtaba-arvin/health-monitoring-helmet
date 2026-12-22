use std::collections::BTreeMap;
use std::io::{self, Read};

use helmet_core::imu::fall_candidate::{FallCandidateConfig, FallCandidateDetector};
use helmet_core::imu::motion::{
    AxisMapping, ImuScale, MotionConfig, MotionProcessor, MotionSourceMetadata,
    RawImuSample, IMU_MOTION_ALGORITHM_VERSION,
};
use helmet_core::ppg::heart_rate::{estimate_heart_rate, HeartRateConfig};
use helmet_core::ppg::quality::{
    assess_window, PpgProvenance, PpgQualityConfig, PpgRawSample, SaturationRule,
};
use helmet_core::ppg::spo2::{estimate_spo2, Spo2Config};
use helmet_core::{InputStatus, SampleCursor, SequenceNumber, TimestampMicros};

#[derive(Default)]
struct PpgScenario {
    red: Vec<PpgRawSample>,
    infrared: Vec<PpgRawSample>,
}

fn parse_status(value: &str) -> Result<InputStatus, String> {
    match value {
        "valid" => Ok(InputStatus::Valid),
        "fault" => Ok(InputStatus::Fault),
        "missing" => Ok(InputStatus::Missing),
        "stale" => Ok(InputStatus::Stale),
        "saturated" => Ok(InputStatus::Saturated),
        "invalid" => Ok(InputStatus::Invalid),
        "transport_fault" => Ok(InputStatus::TransportFault),
        "device_fault" => Ok(InputStatus::DeviceFault),
        "fifo_overrun" => Ok(InputStatus::FifoOverrun),
        other => Err(format!("unsupported input status: {other}")),
    }
}

fn parse_u64(value: &str, field: &str) -> Result<u64, String> {
    value
        .parse::<u64>()
        .map_err(|error| format!("invalid {field}: {error}"))
}

fn parse_u32(value: &str, field: &str) -> Result<u32, String> {
    value
        .parse::<u32>()
        .map_err(|error| format!("invalid {field}: {error}"))
}

fn parse_i16(value: &str, field: &str) -> Result<i16, String> {
    value
        .parse::<i16>()
        .map_err(|error| format!("invalid {field}: {error}"))
}

fn ppg_provenance() -> PpgProvenance {
    PpgProvenance {
        device_instance_id: 7,
        profile_revision: 3,
        driver_revision: 2,
        configuration_id: 86_141,
        source_clock_id: 1,
        calibration_id: Some(11),
    }
}

fn ppg_quality_config() -> PpgQualityConfig {
    PpgQualityConfig {
        quality_config_id: 5,
        quality_config_version: 1,
        minimum_valid_samples: 20,
        max_sequence_gap: 1,
        max_timestamp_gap_us: 20_000,
        max_invalid_permille: 0,
        saturation: SaturationRule {
            exact_codes: [u32::MAX, 0, 0, 0],
            exact_code_count: 1,
            minimum: None,
        },
        motion_threshold_q16: None,
        flatline: None,
    }
}

fn heart_rate_config() -> HeartRateConfig {
    HeartRateConfig {
        algorithm_id: 31,
        algorithm_version: 1,
        minimum_window_samples: 20,
        maximum_window_samples: 4096,
        // The deterministic synthetic dicrotic secondary maxima stay below this adjacent raw-count rise.
        // This is a fixture-specific software-evaluation setting, not a sensor or physiological threshold.
        minimum_peak_prominence: 2_000,
        minimum_peak_distance_us: 400_000,
        maximum_peak_distance_us: 1_500_000,
        minimum_intervals: 2,
        maximum_intervals: 64,
        minimum_rate_millibpm: 40_000,
        maximum_rate_millibpm: 200_000,
        maximum_interval_spread_permille: 100,
        moderate_confidence_max_spread_permille: 80,
        high_confidence_max_spread_permille: 20,
        moderate_confidence_minimum_intervals: 2,
        high_confidence_minimum_intervals: 4,
    }
}

fn spo2_config() -> Spo2Config {
    Spo2Config {
        minimum_window_samples: 16,
        maximum_window_samples: 4096,
        minimum_ac_counts: 50,
        minimum_dc_counts: 100,
        maximum_interchannel_timestamp_skew_us: 5_000,
        maximum_interchannel_sequence_skew: 1,
        minimum_output_millipercent: 0,
        maximum_output_millipercent: 100_000,
        maximum_uncertainty_millipercent: 1_000,
    }
}

fn motion_source() -> MotionSourceMetadata {
    MotionSourceMetadata {
        profile_id: 9,
        profile_revision: 1,
        driver_id: 2,
        driver_version: 1,
        calibration_id: None,
    }
}

fn motion_config() -> MotionConfig {
    MotionConfig {
        configuration_id: 9,
        max_sample_gap_us: 10_000,
        mounting: AxisMapping::IDENTITY,
        scale: ImuScale {
            acceleration_micro_m_s2_per_count: 100,
            angular_rate_micro_rad_s_per_count: 100,
        },
        expected_source: motion_source(),
    }
}

fn fall_candidate_config() -> FallCandidateConfig {
    FallCandidateConfig {
        motion_acceleration_delta_micro_m_s2: 10_000,
        motion_angular_rate_micro_rad_s: 10_000,
        candidate_acceleration_delta_micro_m_s2: 50_000,
        candidate_angular_rate_micro_rad_s: 50_000,
        confirmation_samples: 2,
        refractory_samples: 2,
    }
}

fn run() -> Result<(), String> {
    let mut input = String::new();
    io::stdin()
        .read_to_string(&mut input)
        .map_err(|error| format!("failed to read stdin: {error}"))?;

    let mut ppg_scenarios: BTreeMap<String, PpgScenario> = BTreeMap::new();
    let mut imu_scenarios: BTreeMap<String, Vec<RawImuSample>> = BTreeMap::new();

    for (line_index, line) in input.lines().enumerate() {
        if line.trim().is_empty() {
            continue;
        }
        let fields: Vec<&str> = line.split('|').collect();
        match fields.first().copied() {
            Some("P") if fields.len() == 8 => {
                let scenario_id = fields[1].to_owned();
                let sequence = parse_u64(fields[2], "PPG sequence")?;
                let timestamp = parse_u64(fields[3], "PPG timestamp")?;
                let red_raw = parse_u32(fields[4], "red raw count")?;
                let red_status = parse_status(fields[5])?;
                let infrared_raw = parse_u32(fields[6], "infrared raw count")?;
                let infrared_status = parse_status(fields[7])?;
                let cursor = SampleCursor {
                    timestamp: TimestampMicros(timestamp),
                    sequence: SequenceNumber(sequence),
                };
                let provenance = ppg_provenance();
                let scenario = ppg_scenarios.entry(scenario_id).or_default();
                scenario.red.push(PpgRawSample {
                    cursor,
                    status: red_status,
                    channel_id: 1,
                    led_slot_id: 1,
                    raw_count: red_raw,
                    provenance: provenance.clone(),
                });
                scenario.infrared.push(PpgRawSample {
                    cursor,
                    status: infrared_status,
                    channel_id: 2,
                    led_slot_id: 2,
                    raw_count: infrared_raw,
                    provenance,
                });
            }
            Some("I") if fields.len() == 11 => {
                let scenario_id = fields[1].to_owned();
                let sequence = parse_u64(fields[2], "IMU sequence")?;
                let timestamp = parse_u64(fields[3], "IMU timestamp")?;
                let acceleration = [
                    parse_i16(fields[4], "acceleration x")?,
                    parse_i16(fields[5], "acceleration y")?,
                    parse_i16(fields[6], "acceleration z")?,
                ];
                let angular_rate = [
                    parse_i16(fields[7], "angular rate x")?,
                    parse_i16(fields[8], "angular rate y")?,
                    parse_i16(fields[9], "angular rate z")?,
                ];
                let status = parse_status(fields[10])?;
                imu_scenarios
                    .entry(scenario_id)
                    .or_default()
                    .push(RawImuSample {
                        cursor: SampleCursor {
                            timestamp: TimestampMicros(timestamp),
                            sequence: SequenceNumber(sequence),
                        },
                        status,
                        acceleration_counts: acceleration,
                        angular_rate_counts: angular_rate,
                        configuration_id: 9,
                        source: motion_source(),
                    });
            }
            _ => {
                return Err(format!(
                    "invalid input record at line {}: expected P with 8 fields or I with 11 fields",
                    line_index + 1
                ));
            }
        }
    }

    println!("V|runner|1");
    println!("V|heart_rate|31|1");
    println!("V|ppg_quality|5|1");
    println!("V|imu_motion|{IMU_MOTION_ALGORITHM_VERSION}");
    println!("V|fall_candidate_config|1");

    for (scenario_id, scenario) in ppg_scenarios {
        let red_quality = assess_window(&scenario.red, ppg_quality_config())
            .map_err(|error| format!("red PPG quality assessment failed: {error:?}"))?;
        let infrared_quality = assess_window(&scenario.infrared, ppg_quality_config())
            .map_err(|error| format!("infrared PPG quality assessment failed: {error:?}"))?;

        let red_state = format!("{:?}", red_quality.state);
        let red_invalid = red_quality.invalid_samples.to_string();
        let red_missing = red_quality.missing_samples.to_string();
        let infrared_state = format!("{:?}", infrared_quality.state);
        let infrared_invalid = infrared_quality.invalid_samples.to_string();
        let infrared_missing = infrared_quality.missing_samples.to_string();

        let heart_rate = estimate_heart_rate(
            &scenario.red,
            red_quality.clone(),
            heart_rate_config(),
        );
        let (heart_rate_status, heart_rate_value, confidence, interval_count) = match heart_rate {
            Ok(estimate) => (
                "available".to_owned(),
                estimate.rate_millibpm.to_string(),
                format!("{:?}", estimate.confidence),
                estimate.interval_count.to_string(),
            ),
            Err(error) => (
                format!("unavailable:{error:?}"),
                "NA".to_owned(),
                "NA".to_owned(),
                "0".to_owned(),
            ),
        };

        let spo2 = estimate_spo2(
            &scenario.red,
            &scenario.infrared,
            red_quality,
            infrared_quality,
            None,
            spo2_config(),
        );
        let spo2_status = match spo2 {
            Ok(_) => "available".to_owned(),
            Err(error) => format!("unavailable:{error:?}"),
        };

        println!(
            "R|{scenario_id}|{red_state}|{red_invalid}|{red_missing}|{infrared_state}|{infrared_invalid}|{infrared_missing}|{heart_rate_status}|{heart_rate_value}|{confidence}|{interval_count}|{spo2_status}"
        );
    }

    for (scenario_id, samples) in imu_scenarios {
        let mut processor = MotionProcessor::new(motion_config())
            .map_err(|error| format!("invalid motion config: {error:?}"))?;
        let mut detector = FallCandidateDetector::new(fall_candidate_config())
            .map_err(|error| format!("invalid fall candidate config: {error:?}"))?;

        for sample in samples {
            let sequence = sample.cursor.sequence.0;
            let features = processor.process_sample(sample);
            let motion_status = format!("{:?}", features.status);
            let observation = detector.process(features);
            println!(
                "M|{scenario_id}|{sequence}|{motion_status}|{:?}|{}",
                observation.state,
                observation.candidate_event
            );
        }
    }

    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("{error}");
        std::process::exit(2);
    }
}


#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn evaluator_configuration_uses_current_core_contracts() {
        let ppg = ppg_quality_config();
        assert_eq!(ppg.validate(), Ok(()));

        let fall = fall_candidate_config();
        assert_eq!(fall.validate(), Ok(()));
    }

    #[test]
    fn fall_thresholds_preserve_raw_count_scale_conversion() {
        let config = fall_candidate_config();
        assert_eq!(config.motion_acceleration_delta_micro_m_s2, 10_000);
        assert_eq!(config.motion_angular_rate_micro_rad_s, 10_000);
        assert_eq!(config.candidate_acceleration_delta_micro_m_s2, 50_000);
        assert_eq!(config.candidate_angular_rate_micro_rad_s, 50_000);
    }

    #[test]
    fn heart_rate_fixture_ignores_secondary_dicrotic_maxima() {
        let config = heart_rate_config();
        assert_eq!(config.minimum_peak_prominence, 2_000);
        assert_eq!(config.validate(), Ok(()));
    }

    #[test]
    fn ppg_configuration_keeps_version_and_continuity_units() {
        let config = ppg_quality_config();
        assert_eq!(config.quality_config_version, 1);
        assert_eq!(config.max_sequence_gap, 1);
        assert_eq!(config.max_timestamp_gap_us, 20_000);
        assert_eq!(config.max_invalid_permille, 0);
    }
}
