# u-blox M10 GNSS UART provider

This crate implements a bounded, allocation-free host-testable provider for the
u-blox **MAX-M10S-00B-01** module using the **EVK-M101-00-02** reference
evaluation kit.

## Version and transport pins

- Receiver ROM firmware: SPG 5.10.
- UBX protocol: 34.10, interface description UBX-21035062 R03.
- EVK-M101-00-02 UART default: 38400 baud.
- Bare MAX-M10S module data-sheet default: 9600 baud, 8-N-1.
- The adapter requires an explicit UART profile; it does not conflate the EVK
  and bare-module baud settings.
- The common NMEA GGA/RMC fields are parsed without assuming a fixed optional
  field count. NMEA 4.10/4.11-compatible common fields are supported.
- UBX-NAV-PVT (class 0x01, ID 0x07, 92-byte payload) is decoded when present.
  The EVK does not emit NAV-PVT by default; enabling it is a receiver
  configuration action outside the parser and must be recorded in the target
  profile.

## Semantics

- NMEA GGA and RMC are paired only when their time-of-day epochs match.
- Raw fix quality, satellites used, HDOP, UBX fix type, differential flag,
  P-DOP, UTC validity and receiver-reported horizontal accuracy are retained.
- HDOP and P-DOP are not converted into metre accuracy or calibrated
  confidence.
- Invalid/void fixes produce an explicit NoFix state. A previous valid fix
  becomes Stale after the configured age limit or an explicit no-fix report.
- A checksum, framing, transport or timeout fault is not reported as a valid
  position.
- Each poll performs at most two UART reads of at most 128 bytes each. The
  timeout is supplied by the caller through OperationBounds.
- Recovery reconfigures the UART, clears partial parser state and keeps any
  previous position only as stale last-known evidence.

## Verification boundary

Run cargo test -p helmet-drivers-gnss-ublox-m10 and
python -m unittest discover -s tests -p test_ublox_m10_driver.py. Host fixtures do not prove
target compilation, EVK electrical compatibility, antenna/RF performance,
calibration, physical support or HIL acceptance.

## Primary sources

- [MAX-M10S data sheet, UBX-20035208 R08](https://content.u-blox.com/sites/default/files/MAX-M10S_DataSheet_UBX-20035208.pdf)
- [M10 SPG 5.10 interface description, UBX-21035062 R03](https://content.u-blox.com/sites/default/files/u-blox-M10-SPG-5.10_InterfaceDescription_UBX-21035062.pdf)
- [EVK-M101 user guide, UBX-21003949 R05](https://content.u-blox.com/sites/default/files/documents/EVK-M10_UserGuide_UBX-21003949.pdf)

No vendor driver source or firmware image is bundled. The implementation is
original project code under MPL-2.0; manufacturer documents are linked as
references and are not copied or redistributed.
