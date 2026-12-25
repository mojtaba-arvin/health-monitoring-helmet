# GNSS NMEA UART software example

This standalone Rust example feeds deterministic NMEA GGA/RMC sentences through a host-only implementation of the project's UartBus contract and parses them with the version-pinned u-blox M10 provider. It does not open a serial port, communicate with a receiver, or establish a real GNSS fix.

## Build and run

From the repository root:

    cargo test --manifest-path examples/gnss-nmea/Cargo.toml --locked --offline
    cargo run --manifest-path examples/gnss-nmea/Cargo.toml --locked --offline

The example uses the EVK-M101-00-02 reference UART profile at 38400 baud, 8-N-1, with bounded 128-byte reads. This is intentionally distinct from the bare MAX-M10S module data-sheet default of 9600 baud; the two profiles are not silently interchanged.

## Provenance and quality

- NMEA GGA and RMC are paired only when their UTC time-of-day epochs match.
- NMEA checksums are verified before a sentence contributes to a fix.
- The report retains source, evidence class, fix quality, satellite count, HDOP, source UTC timestamp, freshness, and accuracy availability.
- NMEA GGA/RMC does not provide a receiver-reported metre accuracy value in this profile. accuracy_m is therefore unavailable; HDOP is reported separately. HDOP is not converted into metres or confidence.
- A void/invalid fix produces an explicit NoFix state. A previously valid fix is retained only as Stale when its age exceeds the configured freshness limit.
- The simulator can replay the exact UART byte stream from offset zero, making parser and provider behavior deterministic.

The fixture coordinates, UTC date/time, fix quality, satellite count, HDOP, baud profile and byte stream are synthetic test data. They are not measurements from a receiver or evidence of physical position.

## Evidence boundary

Output is marked evidence=SIMULATED and real_gnss_fix=false. Host parsing does not establish UART electrical compatibility, receiver configuration, antenna performance, satellite visibility, position accuracy, physical board support, or HIL. No real GPS fix is claimed.
