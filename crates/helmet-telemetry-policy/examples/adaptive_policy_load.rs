//! Reproducible synthetic load profile for the adaptive telemetry policy crate.
use helmet_telemetry_policy::{
    AlertLevel, ChannelRate, NonCriticalOverflowPolicy, P0DeliveryPolicy, P0OverflowPolicy,
    POLICY_VERSION, PolicyInput, ProfileBinding, RawPpgPolicy, RawPpgRequest, TelemetryChannel,
    TelemetryPolicy, evaluate,
};
use std::env;
use std::hint::black_box;
use std::time::Instant;

fn env_string(name: &str) -> String {
    env::var(name).unwrap_or_else(|_| panic!("missing required environment variable {name}"))
}

fn env_u32(name: &str) -> u32 {
    env_string(name)
        .parse()
        .unwrap_or_else(|error| panic!("invalid {name}: {error}"))
}

fn env_u64(name: &str) -> u64 {
    env_string(name)
        .parse()
        .unwrap_or_else(|error| panic!("invalid {name}: {error}"))
}

fn env_usize(name: &str) -> usize {
    env_string(name)
        .parse()
        .unwrap_or_else(|error| panic!("invalid {name}: {error}"))
}

fn env_u16(name: &str) -> u16 {
    env_string(name)
        .parse()
        .unwrap_or_else(|error| panic!("invalid {name}: {error}"))
}

fn read_rss_kib() -> Option<u64> {
    #[cfg(target_os = "linux")]
    {
        let status = std::fs::read_to_string("/proc/self/status").ok()?;
        let line = status.lines().find(|line| line.starts_with("VmRSS:"))?;
        return line
            .split_whitespace()
            .nth(1)
            .and_then(|value| value.parse::<u64>().ok());
    }
    #[cfg(not(target_os = "linux"))]
    {
        None
    }
}

fn percentile(sorted: &[u128], percent: usize) -> u128 {
    let index = ((sorted.len() - 1) * percent) / 100;
    sorted[index]
}

fn main() {
    let profile_id = env_string("PROFILE_ID");
    let profile_revision = env_u32("PROFILE_REVISION");
    let profile_sha256 = env_string("PROFILE_SHA256");
    let source_sha = env_string("SOURCE_SHA");
    let device_count = env_usize("DEVICE_COUNT");
    let iterations_per_device = env_usize("ITERATIONS_PER_DEVICE");
    let p0_reserved_slots = env_u16("P0_RESERVED_SLOTS");
    let critical_every = env_u64("CRITICAL_EVERY");
    let elevated_every = env_u64("ELEVATED_EVERY");
    let backpressure_every = env_u64("BACKPRESSURE_EVERY");

    assert!(device_count > 0, "device count must be nonzero");
    assert!(
        iterations_per_device > 0,
        "iterations per device must be nonzero"
    );
    assert!(critical_every > 0, "critical cadence must be nonzero");
    assert!(elevated_every > 0, "elevated cadence must be nonzero");
    assert!(
        backpressure_every > 0,
        "backpressure cadence must be nonzero"
    );
    assert_eq!(source_sha.len(), 40, "source SHA must be a Git commit SHA");
    assert!(
        profile_sha256.len() == 64 && profile_sha256.bytes().all(|byte| byte.is_ascii_hexdigit()),
        "profile SHA must be hexadecimal SHA-256"
    );
    assert!(
        source_sha.bytes().all(|byte| byte.is_ascii_hexdigit()),
        "source SHA must be hexadecimal"
    );

    let channels = [
        ChannelRate {
            channel: TelemetryChannel::HeartRate,
            min_interval_ms: env_u32("HR_MIN_INTERVAL_MS"),
            critical_interval_ms: env_u32("HR_CRITICAL_INTERVAL_MS"),
            elevated_interval_ms: env_u32("HR_ELEVATED_INTERVAL_MS"),
            normal_interval_ms: env_u32("HR_NORMAL_INTERVAL_MS"),
            backpressure_interval_ms: env_u32("HR_BACKPRESSURE_INTERVAL_MS"),
            max_interval_ms: env_u32("HR_MAX_INTERVAL_MS"),
        },
        ChannelRate {
            channel: TelemetryChannel::Spo2,
            min_interval_ms: env_u32("SPO2_MIN_INTERVAL_MS"),
            critical_interval_ms: env_u32("SPO2_CRITICAL_INTERVAL_MS"),
            elevated_interval_ms: env_u32("SPO2_ELEVATED_INTERVAL_MS"),
            normal_interval_ms: env_u32("SPO2_NORMAL_INTERVAL_MS"),
            backpressure_interval_ms: env_u32("SPO2_BACKPRESSURE_INTERVAL_MS"),
            max_interval_ms: env_u32("SPO2_MAX_INTERVAL_MS"),
        },
        ChannelRate {
            channel: TelemetryChannel::Imu,
            min_interval_ms: env_u32("IMU_MIN_INTERVAL_MS"),
            critical_interval_ms: env_u32("IMU_CRITICAL_INTERVAL_MS"),
            elevated_interval_ms: env_u32("IMU_ELEVATED_INTERVAL_MS"),
            normal_interval_ms: env_u32("IMU_NORMAL_INTERVAL_MS"),
            backpressure_interval_ms: env_u32("IMU_BACKPRESSURE_INTERVAL_MS"),
            max_interval_ms: env_u32("IMU_MAX_INTERVAL_MS"),
        },
        ChannelRate {
            channel: TelemetryChannel::Gnss,
            min_interval_ms: env_u32("GNSS_MIN_INTERVAL_MS"),
            critical_interval_ms: env_u32("GNSS_CRITICAL_INTERVAL_MS"),
            elevated_interval_ms: env_u32("GNSS_ELEVATED_INTERVAL_MS"),
            normal_interval_ms: env_u32("GNSS_NORMAL_INTERVAL_MS"),
            backpressure_interval_ms: env_u32("GNSS_BACKPRESSURE_INTERVAL_MS"),
            max_interval_ms: env_u32("GNSS_MAX_INTERVAL_MS"),
        },
        ChannelRate {
            channel: TelemetryChannel::Battery,
            min_interval_ms: env_u32("BATTERY_MIN_INTERVAL_MS"),
            critical_interval_ms: env_u32("BATTERY_CRITICAL_INTERVAL_MS"),
            elevated_interval_ms: env_u32("BATTERY_ELEVATED_INTERVAL_MS"),
            normal_interval_ms: env_u32("BATTERY_NORMAL_INTERVAL_MS"),
            backpressure_interval_ms: env_u32("BATTERY_BACKPRESSURE_INTERVAL_MS"),
            max_interval_ms: env_u32("BATTERY_MAX_INTERVAL_MS"),
        },
    ];

    let profile = ProfileBinding {
        profile_id: &profile_id,
        revision: profile_revision,
        sha256: &profile_sha256,
    };
    let policy = TelemetryPolicy {
        version: POLICY_VERSION,
        profile,
        channels: &channels,
        p0_reserved_slots,
        raw_ppg: RawPpgPolicy {
            allowed_scopes: &[],
            max_duration_ms: 0,
        },
    };

    let evaluation_count = device_count
        .checked_mul(iterations_per_device)
        .expect("evaluation count overflow");
    let mut latencies_ns = Vec::with_capacity(evaluation_count);
    let mut peak_rss_kib = read_rss_kib();
    let sample_every = (evaluation_count / 10).max(1);
    let started = Instant::now();
    let mut checksum = 0_u64;

    for device in 0..device_count {
        for iteration in 0..iterations_per_device {
            let sequence = u64::try_from(device * iterations_per_device + iteration)
                .expect("evaluation index must fit u64");
            let alert_level = if sequence % critical_every == 0 {
                AlertLevel::Critical
            } else if sequence % elevated_every == 0 {
                AlertLevel::Elevated
            } else {
                AlertLevel::Normal
            };
            let backpressure = sequence % backpressure_every == 0;
            let input = PolicyInput {
                profile,
                alert_level,
                noncritical_backpressure: backpressure,
                raw_ppg: RawPpgRequest {
                    explicit_request: false,
                    authorization: None,
                    now_ms: sequence,
                },
            };

            let evaluation_started = Instant::now();
            let decision = evaluate(&policy, &input).expect("valid synthetic policy must evaluate");
            latencies_ns.push(evaluation_started.elapsed().as_nanos());

            assert_eq!(decision.p0_delivery, P0DeliveryPolicy::ImmediateNeverDrop);
            assert_eq!(decision.queue.p0_overflow, P0OverflowPolicy::NeverDrop);
            assert_eq!(
                decision.queue.noncritical_overflow,
                NonCriticalOverflowPolicy::CoalesceLatest
            );
            assert_eq!(decision.queue.p0_reserved_slots, p0_reserved_slots);

            let expected_hr_interval = match (alert_level, backpressure) {
                (AlertLevel::Critical, _) => channels[0].critical_interval_ms,
                (AlertLevel::Elevated, _) => channels[0].elevated_interval_ms,
                (AlertLevel::Normal, true) => channels[0].backpressure_interval_ms,
                (AlertLevel::Normal, false) => channels[0].normal_interval_ms,
            };
            let actual_hr_interval = decision
                .interval_ms(TelemetryChannel::HeartRate)
                .expect("heart-rate schedule must be present");
            assert_eq!(actual_hr_interval, expected_hr_interval);
            checksum = checksum.wrapping_add(u64::from(actual_hr_interval));
            black_box(decision);

            if sequence % u64::try_from(sample_every).expect("sample cadence must fit u64") == 0 {
                if let Some(current) = read_rss_kib() {
                    peak_rss_kib = Some(peak_rss_kib.unwrap_or(0).max(current));
                }
            }
        }
    }

    let elapsed_ns = started.elapsed().as_nanos().max(1);
    latencies_ns.sort_unstable();
    let p50_ns = percentile(&latencies_ns, 50);
    let p95_ns = percentile(&latencies_ns, 95);
    let p99_ns = percentile(&latencies_ns, 99);
    let throughput_per_sec = evaluation_count as f64 * 1_000_000_000.0 / elapsed_ns as f64;
    let peak_rss = peak_rss_kib
        .map(|value| value.to_string())
        .unwrap_or_else(|| "null".to_owned());

    println!(
        concat!(
            "{{\"schema_version\":1,",
            "\"profile_id\":\"{}\",",
            "\"profile_revision\":{},",
            "\"profile_sha256\":\"{}\",",
            "\"source_sha\":\"{}\",",
            "\"device_count\":{},",
            "\"iterations_per_device\":{},",
            "\"evaluations\":{},",
            "\"elapsed_ns\":{},",
            "\"throughput_per_sec\":{:.3},",
            "\"p50_ns\":{},",
            "\"p95_ns\":{},",
            "\"p99_ns\":{},",
            "\"peak_rss_kib\":{},",
            "\"p0_delivery_never_drop\":true,",
            "\"noncritical_overflow_coalesce\":true,",
            "\"checksum\":{}}}"
        ),
        profile_id,
        profile_revision,
        profile_sha256,
        source_sha,
        device_count,
        iterations_per_device,
        evaluation_count,
        elapsed_ns,
        throughput_per_sec,
        p50_ns,
        p95_ns,
        p99_ns,
        peak_rss,
        checksum
    );
}
