//! Deterministic end-to-end software-only helmet example; no physical hardware or network is accessed.
#![forbid(unsafe_code)]

use helmet_core::{
    alert::{AlertEvent, AlertMachine, AlertState, SensorChannel},
    imu::{
        fall_candidate::{FallCandidateConfig, FallCandidateDetector},
        motion::{
            Axis, AxisMapping, ImuScale, MotionConfig, MotionProcessor,
            MotionSourceMetadata, RawImuSample,
        },
    },
    InputStatus, SampleCursor, SequenceNumber, TimestampMicros,
};
use helmet_hal::{
    EnvironmentalPort, EnvironmentalSample, ImuPort, ImuSample, PpgPort, PpgSample,
    SampleMetadata, SampleRead, SimulatorBackend,
};
use helmet_proto::{decode_frame, encode_frame, FrameHeader, MAX_FRAME_LEN, MAX_PAYLOAD_LEN};
use helmet_transport::{
    failover::{DeliveryProvenance, FailoverController, MessagePriority, OutboundMessage},
    selector::{SelectionPolicy, SelectionPreference},
    EvidenceScope, SimulatedTransport, SimulatedTransportConfig, TransportKind,
};

const PROFILE_SHA256: &str = "f6a5c0c7ecc60662487caaeb1513c600461aa84f59ad5e4c042a2832d1e18455";
const SCENARIO_SHA256: &str = "20615704b71c959f6ee867dc361e2d284e574df2c5419eaf723e8ee3a4be1f12";
const CONFIGURATION_ID: u32 = 42;

fn metadata(sequence: u64, timestamp_us: u64) -> SampleMetadata {
    SampleMetadata {
        timestamp: TimestampMicros(timestamp_us),
        sequence: SequenceNumber(sequence),
        status: InputStatus::Valid,
    }
}

fn window(
    modality: &str,
    driver_id: &str,
    sequence: u64,
    captured_at_ms: u64,
    quality_state: &str,
    quality_reason: Option<&str>,
    channels_json: &str,
) -> String {
    let event_id = format!("sim-{modality}-{sequence:04}");
    let reason = quality_reason
        .map(|value| format!("\"{value}\""))
        .unwrap_or_else(|| "null".to_owned());
    format!(
        r#"{{"schema_version":1,"event_id":"{event_id}","device_id":"sim-device-001","boot_id":"sim-boot-001","sequence":{sequence},"captured_at_ms":{captured_at_ms},"profile":{{"profile_id":"full-helmet-sim-v1","revision":1,"sha256":"{PROFILE_SHA256}"}},"driver":{{"driver_id":"{driver_id}","version":"1.0.0"}},"configuration_id":{CONFIGURATION_ID},"calibration_id":null,"modality":"{modality}","source_class":"synthetic","human_data":false,"quality":{{"state":"{quality_state}","reason":{reason}}},"provenance":{{"source_id":"full-helmet-sim","source_version":"1","method":"simulation","artifact_sha256":"{SCENARIO_SHA256}","reference":"fixture:full-helmet-sim-v1"}},"channels":{channels_json}}}"#
    )
}

fn run() -> String {
    // All four sensor/location adapters are in-memory fixtures on the existing HAL simulator.
    let mut backend = SimulatorBackend::<8>::new();
    backend
        .push_ppg(PpgSample {
            metadata: metadata(1, 1_000),
            channel_id: 1,
            led_slot_id: 1,
            raw_count: 1_000_000,
            configuration_id: CONFIGURATION_ID,
        })
        .expect("PPG fixture queue has capacity");
    backend
        .push_ppg(PpgSample {
            metadata: metadata(1, 1_000),
            channel_id: 2,
            led_slot_id: 2,
            raw_count: 800_000,
            configuration_id: CONFIGURATION_ID,
        })
        .expect("PPG fixture queue has capacity");

    let imu_counts = [[0, 0, 0], [1, 0, 0], [10, 0, 0], [20, 0, 0]];
    for (index, acceleration_counts) in imu_counts.into_iter().enumerate() {
        let sequence = index as u64 + 1;
        backend
            .push_imu(ImuSample {
                metadata: metadata(sequence, sequence * 1_000),
                acceleration_counts,
                angular_rate_counts: [0, 0, 0],
                configuration_id: CONFIGURATION_ID,
            })
            .expect("IMU fixture queue has capacity");
    }
    backend
        .push_environmental(EnvironmentalSample {
            metadata: metadata(1, 4_000),
            raw_temperature: Some(215),
            raw_pressure: Some(101_325),
            raw_humidity: Some(450),
            raw_gas_resistance: None,
            calibration_id: 0,
            configuration_id: CONFIGURATION_ID,
        })
        .expect("environmental fixture queue has capacity");

    let red = match PpgPort::read(&mut backend) {
        SampleRead::Sample(sample) => sample,
        SampleRead::Unavailable(status) => panic!("red PPG fixture unavailable: {status:?}"),
    };
    let infrared = match PpgPort::read(&mut backend) {
        SampleRead::Sample(sample) => sample,
        SampleRead::Unavailable(status) => panic!("infrared PPG fixture unavailable: {status:?}"),
    };
    let environmental = match EnvironmentalPort::read(&mut backend) {
        SampleRead::Sample(sample) => sample,
        SampleRead::Unavailable(status) => panic!("environmental fixture unavailable: {status:?}"),
    };

    let source = MotionSourceMetadata {
        profile_id: 1,
        profile_revision: 1,
        driver_id: 1,
        driver_version: 1,
        calibration_id: None,
    };
    let motion_config = MotionConfig {
        configuration_id: CONFIGURATION_ID,
        max_sample_gap_us: 20_000,
        mounting: AxisMapping {
            source_for_body_axis: [Axis::X, Axis::Y, Axis::Z],
            sign_for_body_axis: [1, 1, 1],
        },
        scale: ImuScale {
            acceleration_micro_m_s2_per_count: 100,
            angular_rate_micro_rad_s_per_count: 200,
        },
        expected_source: source,
    };
    let mut motion_processor =
        MotionProcessor::new(motion_config).expect("explicit motion profile is valid");
    let candidate_config = FallCandidateConfig {
        motion_acceleration_delta_micro_m_s2: 100,
        motion_angular_rate_micro_rad_s: 100,
        candidate_acceleration_delta_micro_m_s2: 500,
        candidate_angular_rate_micro_rad_s: 500,
        confirmation_samples: 2,
        refractory_samples: 3,
    };
    let mut candidate_detector =
        FallCandidateDetector::new(candidate_config).expect("explicit candidate profile is valid");
    let mut alert_machine = AlertMachine::new();
    let mut candidate_event = false;
    let mut acceleration_samples = Vec::new();
    let mut angular_rate_samples = Vec::new();

    for _ in 0..4 {
        let sample = match ImuPort::read(&mut backend) {
            SampleRead::Sample(sample) => sample,
            SampleRead::Unavailable(status) => panic!("IMU fixture unavailable: {status:?}"),
        };
        let raw = RawImuSample {
            cursor: SampleCursor {
                timestamp: sample.metadata.timestamp,
                sequence: sample.metadata.sequence,
            },
            status: sample.metadata.status,
            acceleration_counts: sample.acceleration_counts,
            angular_rate_counts: sample.angular_rate_counts,
            configuration_id: sample.configuration_id,
            source,
        };
        let features = motion_processor.process_sample(raw);
        let acceleration = features.acceleration_micro_m_s2.unwrap_or([0; 3]);
        let angular_rate = features.angular_rate_micro_rad_s.unwrap_or([0; 3]);
        acceleration_samples.push(format!(
            r#"{{"sequence":{},"timestamp_ms":{},"value":{}}}"#,
            sample.metadata.sequence.0,
            sample.metadata.timestamp.0 / 1_000,
            acceleration[0],
        ));
        angular_rate_samples.push(format!(
            r#"{{"sequence":{},"timestamp_ms":{},"value":{}}}"#,
            sample.metadata.sequence.0,
            sample.metadata.timestamp.0 / 1_000,
            angular_rate[0],
        ));
        let observation = candidate_detector.process(features);
        if observation.candidate_event {
            alert_machine
                .apply(
                    AlertEvent::WarningDetected(SensorChannel::Imu),
                    Some(InputStatus::Valid),
                )
                .expect("valid synthetic candidate can raise a local warning");
            candidate_event = true;
        }
    }
    assert!(candidate_event, "fixture must exercise the core candidate path");
    assert_eq!(alert_machine.state(), AlertState::Warning);

    // Encode a minimal deterministic-CBOR telemetry event, then authenticate its round-trip.
    let key = [0x42_u8; 32]; // Public fixture key; never a production credential.
    let cbor_payload = [0xA2, 0x00, 0x01, 0x01, 0xA1, 0x00, 0x01];
    let mut frame = [0_u8; MAX_FRAME_LEN];
    let frame_len = encode_frame(
        &key,
        FrameHeader {
            device_id: 1,
            key_epoch: 1,
            sequence: 1,
            monotonic_timestamp_us: 4_000,
        },
        &cbor_payload,
        &mut frame,
    )
    .expect("telemetry frame follows the production protocol contract");
    let mut plaintext = [0_u8; MAX_PAYLOAD_LEN];
    let decoded = decode_frame(&key, &frame[..frame_len], &mut plaintext)
        .expect("synthetic telemetry frame authenticates");
    assert_eq!(decoded.payload, cbor_payload);

    // BLE is preferred but deterministically drops this frame; LTE receives the same event.
    let mut ble_config = SimulatedTransportConfig::fixture(42, 1);
    ble_config.packet_loss_permille = 1_000;
    ble_config.signal_quality_percent = 90;
    ble_config.quality_confidence_percent = 90;
    let ble = SimulatedTransport::new(TransportKind::Ble, ble_config)
        .expect("valid BLE software fixture");
    let mut lte_config = SimulatedTransportConfig::fixture(42, 2);
    lte_config.packet_loss_permille = 0;
    lte_config.signal_quality_percent = 95;
    lte_config.quality_confidence_percent = 95;
    let lte = SimulatedTransport::new(TransportKind::Lte, lte_config)
        .expect("valid LTE software fixture");
    let policy = SelectionPolicy {
        version: 1,
        priority: [
            TransportKind::Ble,
            TransportKind::Wifi,
            TransportKind::Lte,
            TransportKind::Lora,
        ],
        preference: SelectionPreference::ConfiguredOrder,
        profile_compatible: [true, false, true, false],
        allow_degraded: true,
        minimum_quality_percent: None,
        minimum_confidence_percent: None,
        minimum_bandwidth_kbps: None,
        maximum_latency_ms: None,
        required_payload_bytes: frame_len,
        cost_scores: [0; 4],
        power_scores: [0; 4],
    };
    let mut failover = FailoverController::new(vec![ble, lte], policy)
        .expect("one provider per declared transport kind");
    failover
        .enqueue(OutboundMessage {
            event_id: "sim-alert-0001".to_owned(),
            sequence: 1,
            priority: MessagePriority::P0,
            payload: frame[..frame_len].to_vec(),
            provenance: DeliveryProvenance {
                source_id: "full-helmet-sim".to_owned(),
                scenario_id: 42,
                seed: 42,
                evidence_scope: EvidenceScope::SoftwareSimulationOnly,
            },
        })
        .expect("stable synthetic event queues once");
    let delivery = failover.flush();
    assert_eq!(delivery.delivered.len(), 1);
    assert_eq!(delivery.pending_count, 0);
    assert!(delivery.outage.is_none());
    let receipt = &delivery.delivered[0];
    assert_eq!(receipt.transport_receipt.kind, TransportKind::Lte);
    assert_eq!(receipt.event_id, "sim-alert-0001");
    assert_eq!(receipt.original_sequence, 1);

    let ppg_channels = format!(
        r#"[{{"channel_id":"red","unit":"adc_count","samples":[{{"sequence":{},"timestamp_ms":{},"value":{}}}]}},{{"channel_id":"infrared","unit":"adc_count","samples":[{{"sequence":{},"timestamp_ms":{},"value":{}}}]}}]"#,
        red.metadata.sequence.0,
        red.metadata.timestamp.0 / 1_000,
        red.raw_count,
        infrared.metadata.sequence.0,
        infrared.metadata.timestamp.0 / 1_000,
        infrared.raw_count,
    );
    let imu_channels = format!(
        r#"[{{"channel_id":"acceleration-x","unit":"micro_m_s2","samples":[{}]}},{{"channel_id":"angular-rate-x","unit":"micro_rad_s","samples":[{}]}}]"#,
        acceleration_samples.join(","),
        angular_rate_samples.join(","),
    );
    // Environmental engineering values are synthetic fixture targets, not calibrated conversions of ADC counts.
    let environmental_channels = r#"[{"channel_id":"temperature","unit":"milli_celsius","samples":[{"sequence":1,"timestamp_ms":4,"value":21500}]},{"channel_id":"humidity","unit":"milli_percent_rh","samples":[{"sequence":1,"timestamp_ms":4,"value":45000}]},{"channel_id":"pressure","unit":"pascal","samples":[{"sequence":1,"timestamp_ms":4,"value":101325}]}]"#;
    // Location is a deliberately non-geographic fixture, not a GNSS fix.
    let location_channels = r#"[{"channel_id":"latitude","unit":"microdegree","samples":[{"sequence":1,"timestamp_ms":4,"value":0}]},{"channel_id":"longitude","unit":"microdegree","samples":[{"sequence":1,"timestamp_ms":4,"value":0}]},{"channel_id":"floor","unit":"floor_index","samples":[{"sequence":1,"timestamp_ms":4,"value":0}]}]"#;

    let windows = format!(
        "[{},{},{},{}]",
        window(
            "ppg",
            "sim.ppg.max86141",
            red.metadata.sequence.0,
            4,
            "valid",
            None,
            &ppg_channels,
        ),
        window(
            "imu",
            "sim.imu.icm42686",
            4,
            4,
            "valid",
            None,
            &imu_channels,
        ),
        window(
            "environmental",
            "sim.environmental.bme680",
            environmental.metadata.sequence.0,
            4,
            "degraded",
            Some("UNCALIBRATED_FIXTURE"),
            environmental_channels,
        ),
        window(
            "location",
            "sim.gnss.nmea",
            1,
            4,
            "degraded",
            Some("SIMULATED_LOCATION"),
            location_channels,
        ),
    );
    let alert_state = match alert_machine.state() {
        AlertState::Warning => "warning",
        AlertState::Danger => "danger",
        AlertState::Fault => "fault",
        AlertState::Information => "information",
        AlertState::Clear => "clear",
    };
    format!(
        r#"{{"example":"full-helmet-simulated","evidence_scope":"SOFTWARE_SIMULATION_ONLY","hardware_access":false,"network_access":false,"human_data":false,"physiology_derived":false,"profile":{{"profile_id":"full-helmet-sim-v1","sha256":"{PROFILE_SHA256}"}},"scenario":{{"scenario_id":"full-helmet-sim-v1","seed":42,"sha256":"{SCENARIO_SHA256}"}},"mock_adapters":{{"ppg":"active","imu":"active","environmental":"active","gnss":"active"}},"firmware_core":{{"candidate_event":{candidate_event},"candidate_state":"Candidate","local_alert_state":"{alert_state}","confirmed_fall":false}},"transport":{{"preferred":"ble","selected":"{selected}","failover_exercised":{failover_exercised},"delivered_event_id":"{event_id}","delivered_sequence":{sequence},"evidence_scope":"SOFTWARE_SIMULATION_ONLY"}},"telemetry_frame_bytes":{frame_len},"telemetry_windows":{windows}}}"#,
        selected = receipt.transport_receipt.kind.as_str(),
        failover_exercised = receipt.transport_receipt.kind == TransportKind::Lte,
        event_id = receipt.event_id,
        sequence = receipt.original_sequence,
        frame_len = frame_len,
        windows = windows,
    )
}

fn main() {
    println!("{}", run());
}
