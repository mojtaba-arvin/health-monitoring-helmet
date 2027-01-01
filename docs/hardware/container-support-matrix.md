# Container and hardware support matrix

This matrix is the operator-facing truth for the pull-and-run software release. Software support, inclusion in an image, host conformance, target build, and physical acceptance are independent states.

| Capability or target | Software implementation | Image inclusion | Host conformance | Target build | Physical acceptance | Product status |
|---|---|---|---|---|---|---|
| Gateway and Dashboard | Implemented | Included in product image | Container smoke required | N/A | N/A | Demo Mode |
| Native Rust profile resolver | Implemented in `helmet-hal` (Rust) | Included in product image | Resolver contract tests | N/A | Does not establish physical support | Software-supported |
| MAX86141 PPG | Driver crate and resolver metadata `adi.max86141.ppg@0.1.0` | Metadata only; executable device driver/firmware not bundled | HOST_TESTED crate; not a complete device path | STM32 target compile evidence only; no selected board pairing | Not established | Software candidate; not plug-and-play |
| BME280 temperature / pressure / humidity | Driver crate and resolver metadata `bosch.bme280.environment@0.1.0` | Metadata only; executable device driver/firmware not bundled | HOST_TESTED crate; not a complete device path | Target build not verified; no selected board pairing | Not established | Software candidate; not plug-and-play |
| BME680 raw environmental / gas ADC | Driver crate and resolver metadata `bosch.bme680.environment@0.1.0` | Metadata only; executable device driver/firmware not bundled | INTERFACE_CONTRACT; exact-head host validation pending | Target build not verified; no selected board pairing | Not established | Software candidate; not plug-and-play |
| ICM-42686-P IMU | Driver crate and resolver metadata `tdk.icm42686.imu@0.1.0` | Metadata only; executable device driver/firmware not bundled | HOST_TESTED crate; not a complete device path | STM32 target compile evidence only; no selected board pairing | Not established | Software candidate; not plug-and-play |
| MPU-6050 IMU | Driver crate and resolver metadata `invensense.mpu6050.imu@0.1.0` | Metadata only; executable device driver/firmware not bundled | HOST_TESTED crate and pinned STM32 target cross-check; not a complete device path | Target firmware not included; no selected board pairing | Not established | Software candidate; obsolete part; not plug-and-play |
| MAX30102 / BMI270 / LSM6DSOX | Host-side driver crates exist | Not in the resolver catalog/image as production packages | Per-crate tests only | No selected target pairing | Not established | Unsupported for plug-and-play |
| Renode nRF52840 simulator | Simulator BSP/profile | Firmware CI artifact, not a sensor product image | Simulator checks only | Simulator target | Not applicable | Simulator only |
| Physical helmet assembly | No complete production assembly profile | None | Not established | Not established | Not established | Unsupported |

## Operator behavior

- The local product and synthetic Demo Mode are available without hardware.
- The native resolver image contains a version-pinned metadata catalog with four HOST_TESTED driver crate entries: `adi.max86141.ppg@0.1.0`, `bosch.bme280.environment@0.1.0`, `invensense.mpu6050.imu@0.1.0`, and `tdk.icm42686.imu@0.1.0`; one INTERFACE_CONTRACT entry (`bosch.bme680.environment@0.1.0`); and one UNVERIFIED u-blox candidate. The resolver selects metadata only; the OCI image does not package any of these crates as an executable runtime plugin or a complete target firmware image. The UI must report **SOFTWARE DRIVER CANDIDATE — profile/target/physical acceptance not established** and must not suggest manual driver IDs or ask the operator to install or write code.
- A future device may be labelled software-supported only when its exact profile, driver implementation, compatibility metadata, required runtime artifacts, and conformance tests ship together in the image.
- A software-supported device remains **PHYSICAL ACCEPTANCE NOT ESTABLISHED** until the exact board/assembly, power, calibration, and HIL evidence is recorded.
- No physical, physiological, clinical, safety, regulatory, or scientific claim follows from image inclusion or host tests.

This matrix does not select a bill of materials or silently promote a candidate sensor to a supported device.

The MPU-6050 product-center documents were reviewed: no separate errata document was identified in the listed official document set, and no MPU-6050-specific upstream source repository was identified in the public TDK InvenSense software organization. The repository driver is project-owned MPL-2.0 code; manufacturer datasheets and product pages are linked, not redistributed.\n\nThe container image release is not complete until the exact published digest passes the offline clean-host smoke test. The initial workflow targets linux/amd64 only; arm64 remains unsupported by the image until its own build and acceptance run are published.

## Versioned driver metadata shipped in the resolver

| Driver ID | Version | Source revision | Conformance | What this proves | What it does not prove |
|---|---:|---|---|---|---|
| `adi.max86141.ppg` | `0.1.0` | `31d18acc59ffd8c06dc5d198f17e54b7e9e9d566` | `HOST_TESTED` | Raw-sample SPI driver crate tests and exact resolver metadata | No board/pin/optical configuration, complete target firmware, calibration, physical assembly or HIL |
| `bosch.bme280.environment` | `0.1.0` | `7aee2f756f83abc26680f6b7980fbf9e4689b3df` | `HOST_TESTED` | Raw temperature, pressure, and humidity ADC-channel access; forced-mode host tests; exact resolver metadata | No board/pin/rail sequencing, normal-mode cadence, standby scheduling, IIR filtering, target firmware build, calibration compensation, physical assembly or HIL |
| `bosch.bme680.environment` | `0.1.0` | `b9e3646ac883dc185683a9fc02da47739054d425` | `INTERFACE_CONTRACT` | BME680 low-gas raw ADC driver contract and exact resolver metadata | Exact-head host conformance is pending; no selected board, physical calibration, HIL, IAQ/VOC or air-quality claim |
| `invensense.mpu6050.imu` | `0.1.0` | `e763c96d641f98600173c9b1e24c0d04d7bcbea2` | `INTERFACE_CONTRACT` | MPU-6050-specific raw six-axis I2C driver contract, range selections, 1 KiB FIFO bound and exact resolver metadata | Exact-head host conformance pending; no selected board, target firmware, calibration, physical assembly or HIL; MPU-6050 is obsolete |
| `tdk.icm42686.imu` | `0.1.0` | `31d18acc59ffd8c06dc5d198f17e54b7e9e9d566` | `HOST_TESTED` | Raw six-axis driver crate tests and exact resolver metadata | No board/pin/mounting configuration, complete target firmware, calibration, physical assembly or HIL |
| `ublox.max-m10s.gnss` | `0.1.0` | `431444c060ecd8c96aed50f2245fe431245e2645` | `UNVERIFIED` | Version-pinned M10 UART/NMEA/UBX parser candidate and resolver metadata only | No exact M10 order code, receiver host-conformance evidence, board/pin/antenna configuration, target firmware, calibration, physical assembly or HIL |

The metadata catalog is versioned and included in the native resolver binary. It contains three HOST_TESTED driver crate entries, two INTERFACE_CONTRACT raw-driver entries (BME680 and MPU-6050), and one UNVERIFIED u-blox M10 metadata candidate. The BME680 entry is not host-tested yet; the M10 entry is deliberately not promoted to host-tested support. Driver crates remain source-level software components; this is not a claim that the container can directly acquire data from those sensors.


The complete versioned profile/driver support matrix is shipped in the OCI image and served read-only at `GET /v1/hardware/catalog`. Its semantic catalog version is `0.1.0`; its schema version is `1`. The Dashboard hardware card links to this endpoint. The catalog is metadata, not an executable driver loader or a physical-support authorization.
