//! Deterministic host-only GNSS NMEA UART software example; no receiver or physical fix is used.
#![forbid(unsafe_code)]

use core::convert::Infallible;
use helmet_drivers_gnss_ublox_m10::{
    GnssQuality, NmeaFixQuality, UbloxM10, EVK_M101_UART_CONFIG, MAX_READ_BYTES,
};
use helmet_hal::bus::{BusError, OperationBounds, UartBus, UartConfig};
use helmet_location::{
    EvidenceClass, LocationEstimate, LocationFreshness, LocationPosition, LocationProvider,
    LocationSource, UtcTimestampMicros,
};
use std::error::Error;
use std::fmt;

const UART_TIMEOUT_US: u32 = 50_000;
const FIX_TIMESTAMP_US: u64 = 1_704_110_400_000_000;
const REPORT_NOW_US: u64 = FIX_TIMESTAMP_US + 1_000_000;

#[derive(Clone, Debug)]
struct SimulatedGnssUart {
    stream: Vec<u8>,
    cursor: usize,
    max_chunk_bytes: usize,
    configured: Option<UartConfig>,
    read_calls: usize,
}

impl SimulatedGnssUart {
    fn new(stream: Vec<u8>, max_chunk_bytes: usize) -> Self {
        Self {
            stream,
            cursor: 0,
            max_chunk_bytes,
            configured: None,
            read_calls: 0,
        }
    }

    fn replay(&mut self) {
        self.cursor = 0;
        self.read_calls = 0;
    }

    fn configured(&self) -> Option<UartConfig> {
        self.configured
    }

    fn read_calls(&self) -> usize {
        self.read_calls
    }

    fn consumed_bytes(&self) -> usize {
        self.cursor
    }
}

impl UartBus for SimulatedGnssUart {
    type Error = Infallible;

    fn configure(
        &mut self,
        config: UartConfig,
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>> {
        if !config.is_valid()
            || config.data_bits != 8
            || config.stop_bits_half != 2
            || config.parity_enabled
            || bounds.validate_transfer(1, 0).is_err()
        {
            return Err(BusError::InvalidArgument);
        }
        self.configured = Some(config);
        Ok(())
    }

    fn write(
        &mut self,
        bytes: &[u8],
        bounds: OperationBounds,
    ) -> Result<usize, BusError<Self::Error>> {
        if self.configured.is_none() {
            return Err(BusError::InvalidArgument);
        }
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
        if self.configured.is_none() {
            return Err(BusError::InvalidArgument);
        }
        bounds
            .validate_transfer(0, output.len())
            .map_err(|_| BusError::TransferTooLarge)?;
        self.read_calls += 1;
        let remaining = self.stream.len().saturating_sub(self.cursor);
        let count = core::cmp::min(
            remaining,
            core::cmp::min(output.len(), self.max_chunk_bytes),
        );
        output[..count].copy_from_slice(&self.stream[self.cursor..self.cursor + count]);
        self.cursor += count;
        Ok(count)
    }
}

fn nmea_sentence(body: &str) -> Vec<u8> {
    let checksum = body
        .as_bytes()
        .iter()
        .fold(0u8, |value, byte| value ^ byte);
    let mut line = String::from("$");
    line.push_str(body);
    line.push_str(&format!("*{checksum:02X}\r\n"));
    line.into_bytes()
}

fn valid_nmea_stream() -> Vec<u8> {
    let mut stream = nmea_sentence(
        "GPGGA,120000,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,",
    );
    stream.extend(nmea_sentence(
        "GPRMC,120000,A,4807.038,N,01131.000,E,022.4,084.4,010124,003.1,W",
    ));
    stream
}

fn no_fix_nmea_stream() -> Vec<u8> {
    let mut stream = nmea_sentence(
        "GPGGA,120001,4807.038,N,01131.000,E,0,00,99.9,545.4,M,46.9,M,,",
    );
    stream.extend(nmea_sentence(
        "GPRMC,120001,V,4807.038,N,01131.000,E,022.4,084.4,010124,003.1,W",
    ));
    stream
}

fn malformed_nmea_stream() -> Vec<u8> {
    let mut line = nmea_sentence(
        "GPGGA,120000,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,",
    );
    let checksum_start = line
        .iter()
        .position(|byte| *byte == b'*')
        .expect("generated NMEA line has checksum");
    line[checksum_start + 1] = if line[checksum_start + 1] == b'0' {
        b'1'
    } else {
        b'0'
    };
    line
}

fn operation_bounds() -> OperationBounds {
    OperationBounds::new(MAX_READ_BYTES, UART_TIMEOUT_US)
        .expect("fixed UART operation bounds are valid")
}

fn provider(stream: Vec<u8>) -> UbloxM10<SimulatedGnssUart> {
    UbloxM10::evk_m101(
        SimulatedGnssUart::new(stream, MAX_READ_BYTES),
        operation_bounds(),
        EvidenceClass::Simulated,
    )
    .expect("the explicit EVK-M101 software profile is valid")
}

#[derive(Debug)]
enum ExampleError {
    MissingFix,
    MissingQuality,
    InvalidEstimate,
}

impl fmt::Display for ExampleError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "GNSS NMEA example failed: {self:?}")
    }
}

impl Error for ExampleError {}

fn fix_quality_label(quality: Option<NmeaFixQuality>) -> &'static str {
    match quality {
        Some(NmeaFixQuality::Autonomous) => "autonomous",
        Some(NmeaFixQuality::Differential) => "differential",
        Some(NmeaFixQuality::Pps) => "pps",
        Some(NmeaFixQuality::RtkFixed) => "rtk-fixed",
        Some(NmeaFixQuality::RtkFloat) => "rtk-float",
        Some(NmeaFixQuality::Invalid) => "invalid",
        Some(NmeaFixQuality::Estimated) => "estimated",
        Some(NmeaFixQuality::Manual) => "manual",
        Some(NmeaFixQuality::Simulation) => "simulation",
        Some(NmeaFixQuality::Unknown(_)) | None => "unknown",
    }
}

fn freshness_label(freshness: LocationFreshness) -> &'static str {
    match freshness {
        LocationFreshness::Fresh => "fresh",
        LocationFreshness::Stale => "stale",
        LocationFreshness::Missing => "missing",
    }
}

fn render_report(
    estimate: LocationEstimate,
    quality: GnssQuality,
) -> Result<String, ExampleError> {
    estimate
        .validate_for_source(LocationSource::Gnss)
        .map_err(|_| ExampleError::InvalidEstimate)?;
    let (latitude, longitude) = match estimate.position {
        LocationPosition::Geographic(position) => {
            (position.latitude_deg, position.longitude_deg)
        }
        _ => return Err(ExampleError::MissingFix),
    };
    let timestamp = estimate
        .timestamp_utc
        .map(|value| value.0.to_string())
        .unwrap_or_else(|| "unavailable".to_owned());
    let accuracy = estimate
        .accuracy_m
        .map(|value| format!("{value:.2}"))
        .unwrap_or_else(|| "unavailable".to_owned());
    let hdop = quality
        .hdop
        .map(|value| format!("{value:.1}"))
        .unwrap_or_else(|| "unavailable".to_owned());
    let satellites = quality
        .satellites_used
        .map(|value| value.to_string())
        .unwrap_or_else(|| "unavailable".to_owned());
    let message_source = match quality.message_source {
        helmet_drivers_gnss_ublox_m10::MessageSource::Nmea => "nmea",
        helmet_drivers_gnss_ublox_m10::MessageSource::UbxNavPvt => "ubx-nav-pvt",
    };
    let evidence = match estimate.evidence_class {
        EvidenceClass::Simulated => "SIMULATED",
        EvidenceClass::Physical => "PHYSICAL",
    };

    Ok(format!(
        "source=gnss\nevidence={evidence}\nmessage_source={message_source}\nfix_quality={}\nlatitude_deg={latitude:.6}\nlongitude_deg={longitude:.6}\nsatellites={satellites}\nhdop={hdop}\naccuracy_m={accuracy}\ntimestamp_utc_us={timestamp}\nfreshness={}\nreal_gnss_fix=false\n",
        fix_quality_label(quality.nmea_fix_quality),
        freshness_label(estimate.freshness),
    ))
}

fn main() -> Result<(), ExampleError> {
    let mut gnss = provider(valid_nmea_stream());
    let estimate = gnss.estimate(UtcTimestampMicros(REPORT_NOW_US));
    let quality = gnss.last_quality().ok_or(ExampleError::MissingQuality)?;
    print!("{}", render_report(estimate, quality)?);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use helmet_drivers_gnss_ublox_m10::{DriverFault, MessageSource, DEFAULT_MAX_FIX_AGE_US};
    use helmet_location::{LocationPosition, UnknownPosition, UnknownReason};

    #[test]
    fn test_gnss_example_parses_valid_and_malformed_nmea() {
        let mut valid = provider(valid_nmea_stream());
        let fix = valid.poll().expect("valid NMEA stream parses").expect("fix");
        assert_eq!(fix.quality.message_source, MessageSource::Nmea);
        assert_eq!(
            fix.quality.nmea_fix_quality,
            Some(NmeaFixQuality::Autonomous)
        );
        assert_eq!(fix.quality.satellites_used, Some(8));
        assert_eq!(fix.quality.hdop, Some(0.9));
        assert_eq!(fix.accuracy_m, None);
        assert!((fix.position.latitude_deg - 48.1173).abs() < 0.00001);
        assert!((fix.position.longitude_deg - 11.5166667).abs() < 0.00001);

        let mut malformed = provider(malformed_nmea_stream());
        assert_eq!(
            malformed.poll(),
            Err(DriverFault::ChecksumMismatch)
        );
    }

    #[test]
    fn test_no_fix_and_stale_fix_are_explicit() {
        let mut no_fix = provider(no_fix_nmea_stream());
        assert_eq!(no_fix.poll().expect("no-fix stream parses"), None);
        let no_fix_estimate = no_fix.estimate(UtcTimestampMicros(FIX_TIMESTAMP_US + 2_000_000));
        assert_eq!(no_fix_estimate.source, LocationSource::Gnss);
        assert_eq!(no_fix_estimate.freshness, LocationFreshness::Fresh);
        assert_eq!(
            no_fix_estimate.position,
            LocationPosition::Unknown(UnknownPosition {
                reason: UnknownReason::NoFix
            })
        );

        let mut stale = provider(valid_nmea_stream());
        let fix = stale.poll().expect("valid stream parses").expect("fix");
        let now = UtcTimestampMicros(fix.timestamp_utc.0 + DEFAULT_MAX_FIX_AGE_US + 1);
        let stale_estimate = stale.estimate(now);
        assert_eq!(stale_estimate.freshness, LocationFreshness::Stale);
        assert!(matches!(
            stale_estimate.position,
            LocationPosition::Geographic(_)
        ));
        assert_eq!(stale_estimate.accuracy_m, None);
    }

    #[test]
    fn test_uart_stream_is_replayable_from_gnss_simulator() {
        let stream = valid_nmea_stream();
        let mut first = provider(stream.clone());
        let first_fix = first.poll().expect("first replay parses").expect("fix");
        let mut simulator = first.into_bus();
        assert_eq!(simulator.configured(), Some(EVK_M101_UART_CONFIG));
        assert_eq!(simulator.consumed_bytes(), stream.len());
        assert!(simulator.read_calls() >= 2);

        simulator.replay();
        let mut second = UbloxM10::evk_m101(
            simulator,
            operation_bounds(),
            EvidenceClass::Simulated,
        )
        .expect("replayed EVK profile configures");
        let second_fix = second.poll().expect("second replay parses").expect("fix");
        assert_eq!(first_fix, second_fix);
    }

    #[test]
    fn test_location_output_includes_source_accuracy_and_timestamp() {
        let mut gnss = provider(valid_nmea_stream());
        let estimate = gnss.estimate(UtcTimestampMicros(REPORT_NOW_US));
        let quality = gnss.last_quality().expect("quality retained");
        let report = render_report(estimate, quality).expect("report renders");
        assert!(report.contains("source=gnss"));
        assert!(report.contains("message_source=nmea"));
        assert!(report.contains("accuracy_m=unavailable"));
        assert!(report.contains("hdop=0.9"));
        assert!(report.contains("timestamp_utc_us=1704110400000000"));
        assert!(report.contains("freshness=fresh"));
    }

    #[test]
    fn test_example_never_claims_real_gnss_fix() {
        let mut gnss = provider(valid_nmea_stream());
        let estimate = gnss.estimate(UtcTimestampMicros(REPORT_NOW_US));
        let quality = gnss.last_quality().expect("quality retained");
        assert_eq!(estimate.evidence_class, EvidenceClass::Simulated);
        let report = render_report(estimate, quality).expect("report renders");
        assert!(report.contains("evidence=SIMULATED"));
        assert!(report.contains("real_gnss_fix=false"));
        assert!(!report.contains("real_gnss_fix=true"));
    }
}
