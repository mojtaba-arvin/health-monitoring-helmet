use super::*;
use helmet_hal::bus::{BusError, OperationBounds, UartBus, UartConfig};
use helmet_location::{LocationPosition, UtcTimestampMicros};

struct FakeUart {
    input: [u8; 256],
    input_len: usize,
    cursor: usize,
    config: Option<UartConfig>,
    configure_count: usize,
    read_count: usize,
    fail_next_read: bool,
    last_bounds: Option<OperationBounds>,
}

impl FakeUart {
    fn new(input: &[u8]) -> Self {
        let mut bytes = [0u8; 256];
        bytes[..input.len()].copy_from_slice(input);
        Self {
            input: bytes,
            input_len: input.len(),
            cursor: 0,
            config: None,
            configure_count: 0,
            read_count: 0,
            fail_next_read: false,
            last_bounds: None,
        }
    }
}

impl UartBus for FakeUart {
    type Error = ();

    fn configure(
        &mut self,
        config: UartConfig,
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        if !config.is_valid() || bounds.max_bytes == 0 || bounds.timeout_us == 0 {
            return Err(BusError::InvalidArgument);
        }
        self.config = Some(config);
        self.configure_count += 1;
        Ok(())
    }

    fn write(
        &mut self,
        bytes: &[u8],
        bounds: OperationBounds,
    ) -> Result<usize, BusError<Self::Error>> {
        bounds
            .validate_transfer(bytes.len(), 0)
            .map_err(|_| BusError::TransferTooLarge)?;
        Ok(bytes.len())
    }

    fn read(
        &mut self,
        output: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<usize, BusError<Self::Error>> {
        self.read_count += 1;
        self.last_bounds = Some(bounds);
        bounds
            .validate_transfer(0, output.len().min(bounds.max_bytes))
            .map_err(|_| BusError::TransferTooLarge)?;
        if self.fail_next_read {
            self.fail_next_read = false;
            return Err(BusError::Timeout);
        }
        let count = core::cmp::min(output.len(), self.input_len.saturating_sub(self.cursor));
        output[..count].copy_from_slice(&self.input[self.cursor..self.cursor + count]);
        self.cursor += count;
        if count == 0 {
            return Err(BusError::Timeout);
        }
        Ok(count)
    }
}

fn bounds() -> OperationBounds {
    OperationBounds::new(MAX_READ_BYTES, 50_000).unwrap()
}

fn feed_nmea(parser: &mut FrameParser, sentence: &[u8]) -> Result<Option<FixUpdate>, DriverFault> {
    let mut latest = None;
    for byte in sentence {
        if let Some(update) = parser.push(*byte)? {
            latest = Some(update);
        }
    }
    Ok(latest)
}

fn nav_pvt_frame(fix_type: u8, gnss_fix_ok: bool) -> [u8; UBX_NAV_PVT_FRAME_BYTES] {
    let mut frame = [0u8; UBX_NAV_PVT_FRAME_BYTES];
    frame[0] = 0xB5;
    frame[1] = 0x62;
    frame[2] = UBX_NAV_CLASS;
    frame[3] = UBX_NAV_PVT_ID;
    frame[4] = UBX_NAV_PVT_PAYLOAD_BYTES as u8;
    frame[5] = 0;
    let payload = &mut frame[6..98];
    payload[4..6].copy_from_slice(&2025u16.to_le_bytes());
    payload[6] = 6;
    payload[7] = 15;
    payload[8] = 12;
    payload[9] = 34;
    payload[10] = 56;
    payload[11] = 0x07;
    payload[20] = fix_type;
    payload[21] = if gnss_fix_ok { 0x01 } else { 0x00 };
    payload[23] = 12;
    payload[24..28].copy_from_slice(&86_821_000i32.to_le_bytes());
    payload[28..32].copy_from_slice(&501_109_000i32.to_le_bytes());
    payload[32..36].copy_from_slice(&100_000i32.to_le_bytes());
    payload[40..44].copy_from_slice(&2_500u32.to_le_bytes());
    payload[76..78].copy_from_slice(&125u16.to_le_bytes());

    let mut ck_a = 0u8;
    let mut ck_b = 0u8;
    for byte in &frame[2..98] {
        ck_a = ck_a.wrapping_add(*byte);
        ck_b = ck_b.wrapping_add(ck_a);
    }
    frame[98] = ck_a;
    frame[99] = ck_b;
    frame
}

#[test]
fn test_protocol_and_message_fields_are_version_pinned() {
    assert_eq!(MODULE_TYPE_NUMBER, "MAX-M10S-00B-01");
    assert_eq!(EVALUATION_KIT_TYPE, "EVK-M101-00-02");
    assert_eq!(FIRMWARE_VERSION, "ROM SPG 5.10");
    assert_eq!(UBX_PROTOCOL_VERSION, "34.10");
    assert_eq!(INTERFACE_DESCRIPTION_REVISION, "UBX-21035062 R03");
    assert_eq!(UBX_NAV_CLASS, 0x01);
    assert_eq!(UBX_NAV_PVT_ID, 0x07);
    assert_eq!(UBX_NAV_PVT_PAYLOAD_BYTES, 92);
    assert_eq!(EVK_M101_UART_BAUD, 38_400);
    assert_eq!(MODULE_DEFAULT_UART_BAUD, 9_600);
}

#[test]
fn test_nmea_and_binary_fix_decode_preserve_fix_quality_and_time() {
    let gga = b"$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47\r\n";
    let rmc = b"$GPRMC,123519,A,4807.038,N,01131.000,E,022.4,084.4,230394,003.1,W*6A\r\n";
    let mut parser = FrameParser::new();
    assert_eq!(feed_nmea(&mut parser, gga).unwrap(), None);
    let nmea = feed_nmea(&mut parser, rmc).unwrap().unwrap();
    let FixUpdate::Fix(nmea_fix) = nmea else {
        panic!("valid NMEA epoch must produce a fix");
    };
    assert_eq!(nmea_fix.quality.message_source, MessageSource::Nmea);
    assert_eq!(
        nmea_fix.quality.nmea_fix_quality,
        Some(NmeaFixQuality::Autonomous)
    );
    assert_eq!(nmea_fix.quality.satellites_used, Some(8));
    assert_eq!(nmea_fix.quality.hdop, Some(0.9));
    assert!(nmea_fix.timestamp_utc.0 > 0);
    assert!((nmea_fix.position.latitude_deg - 48.1173).abs() < 0.0001);
    assert!((nmea_fix.position.longitude_deg - 11.5166667).abs() < 0.0001);

    let frame = nav_pvt_frame(3, true);
    let mut parser = FrameParser::new();
    let mut decoded = None;
    for byte in frame {
        if let Some(update) = parser.push(byte).unwrap() {
            decoded = Some(update);
        }
    }
    let FixUpdate::Fix(ubx_fix) = decoded.unwrap() else {
        panic!("valid NAV-PVT must produce a fix");
    };
    assert_eq!(ubx_fix.quality.message_source, MessageSource::UbxNavPvt);
    assert_eq!(
        ubx_fix.quality.ubx_fix_type,
        Some(UbxFixType::ThreeDimensional)
    );
    assert_eq!(ubx_fix.quality.satellites_used, Some(12));
    assert_eq!(ubx_fix.accuracy_m, Some(2.5));
    assert!(ubx_fix.timestamp_utc.0 > 0);
    assert!((ubx_fix.position.latitude_deg - 50.1109).abs() < 0.0001);
    assert!((ubx_fix.position.longitude_deg - 8.6821).abs() < 0.0001);
}

#[test]
fn test_no_fix_stale_fix_and_checksum_failure_are_explicit() {
    let gga = b"$GPGGA,123519,,,,,0,00,,,,,,*47\r\n";
    let rmc = b"$GPRMC,123519,V,,,,,,,230394,,,N*51\r\n";
    let mut parser = FrameParser::new();
    assert_eq!(feed_nmea(&mut parser, gga).unwrap(), None);
    let no_fix = feed_nmea(&mut parser, rmc).unwrap().unwrap();
    assert!(matches!(no_fix, FixUpdate::NoFix { .. }));

    let valid_gga = b"$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47\r\n";
    let valid_rmc = b"$GPRMC,123519,A,4807.038,N,01131.000,E,022.4,084.4,230394,003.1,W*6A\r\n";
    let mut stream = [0u8; 256];
    stream[..valid_gga.len()].copy_from_slice(valid_gga);
    stream[valid_gga.len()..valid_gga.len() + valid_rmc.len()].copy_from_slice(valid_rmc);
    let driver_uart = FakeUart::new(&stream[..valid_gga.len() + valid_rmc.len()]);
    let mut driver = UbloxM10::evk_m101(driver_uart, bounds(), EvidenceClass::Simulated).unwrap();
    let stale = driver.estimate(UtcTimestampMicros(764_426_129_000_000));
    assert_eq!(stale.freshness, LocationFreshness::Stale);
    assert!(matches!(stale.position, LocationPosition::Geographic(_)));

    let invalid = b"$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*46\r\n";
    let mut parser = FrameParser::new();
    let mut error = None;
    for byte in invalid {
        if let Err(fault) = parser.push(*byte) {
            error = Some(fault);
        }
    }
    assert_eq!(error, Some(DriverFault::ChecksumMismatch));

    let mut frame = nav_pvt_frame(3, true);
    frame[99] ^= 0x01;
    let mut parser = FrameParser::new();
    let mut error = None;
    for byte in frame {
        if let Err(fault) = parser.push(byte) {
            error = Some(fault);
        }
    }
    assert_eq!(error, Some(DriverFault::ChecksumMismatch));

    let no_fix_frame = nav_pvt_frame(0, false);
    let mut parser = FrameParser::new();
    let mut decoded = None;
    for byte in no_fix_frame {
        if let Some(update) = parser.push(byte).unwrap() {
            decoded = Some(update);
        }
    }
    assert!(matches!(decoded, Some(FixUpdate::NoFix { .. })));
}

#[test]
fn test_uart_timeout_and_recovery_are_bounded() {
    let mut uart = FakeUart::new(&[]);
    uart.fail_next_read = true;
    let mut driver = UbloxM10::evk_m101(uart, bounds(), EvidenceClass::Simulated).unwrap();
    let now = UtcTimestampMicros(1_750_000_000_000_000);
    let missing = driver.estimate(now);
    assert!(matches!(missing.position, LocationPosition::Unknown(_)));
    assert_eq!(driver.last_fault(), Some(DriverFault::Timeout));
    assert_eq!(driver.recover(), Ok(()));
    assert_eq!(driver.last_fault(), None);
    let uart = driver.into_bus();
    assert_eq!(uart.configure_count, 2);
    assert_eq!(uart.config, Some(EVK_M101_UART_CONFIG));
    assert_eq!(uart.last_bounds, Some(bounds()));
}

#[test]
fn test_fake_uart_conformance_runs_without_receiver() {
    let gga = b"$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47\r\n";
    let rmc = b"$GPRMC,123519,A,4807.038,N,01131.000,E,022.4,084.4,230394,003.1,W*6A\r\n";
    let mut stream = [0u8; 256];
    stream[..gga.len()].copy_from_slice(gga);
    stream[gga.len()..gga.len() + rmc.len()].copy_from_slice(rmc);
    let mut uart = FakeUart::new(&stream[..gga.len() + rmc.len()]);
    let mut driver = UbloxM10::evk_m101(uart, bounds(), EvidenceClass::Simulated).unwrap();
    let now = UtcTimestampMicros(764_426_119_000_000);
    let estimate = driver.estimate(now);
    assert_eq!(estimate.source, LocationSource::Gnss);
    assert_eq!(estimate.evidence_class, EvidenceClass::Simulated);
    assert_eq!(estimate.freshness, LocationFreshness::Fresh);
    assert!(matches!(estimate.position, LocationPosition::Geographic(_)));
    assert!(estimate.validate().is_ok());
    assert_eq!(driver.into_bus().read_count, 2);
}

#[test]
fn test_uart_profiles_do_not_conflate_module_and_evk_defaults() {
    let driver =
        UbloxM10::evk_m101(FakeUart::new(&[]), bounds(), EvidenceClass::Simulated).unwrap();
    assert_eq!(driver.into_bus().config, Some(EVK_M101_UART_CONFIG));
    let driver =
        UbloxM10::module_default(FakeUart::new(&[]), bounds(), EvidenceClass::Simulated).unwrap();
    assert_eq!(driver.into_bus().config, Some(MODULE_DEFAULT_UART_CONFIG));
}
