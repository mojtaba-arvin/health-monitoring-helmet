# Hardware driver authoring guide

## Driver boundary

A driver translates one concrete component into a stable project-owned device-role contract. It must not move vendor register definitions into domain algorithms or reinterpret raw measurements as clinical outputs.

The current HAL exposes `PpgPort` and `ImuPort` from `crates/helmet-hal/src/lib.rs`. Both return raw observations with `SampleMetadata` (monotonic timestamp, per-device sequence and explicit `InputStatus`). PPG samples retain channel/LED-slot identity and raw ADC count; IMU samples retain signed acceleration and angular-rate counts. Neither port computes heart rate, SpO2, orientation or fall labels.

## Implementation checklist

1. Pin the official datasheet revision, errata, part identity and supported interface mode.
2. Define exact configuration fields and reject unsupported ranges before bus I/O.
3. Use bounded HAL transactions from `crates/helmet-hal/src/bus.rs`. Every operation has a maximum byte count and timeout. Do not add unbounded waits or blocking loops.
4. Probe device identity before configuration. Reject the wrong `WHO_AM_I`, unsupported register bank, invalid address, clock, mode or bus bound.
5. Keep raw values and source metadata. Do not normalize units in the driver unless the role contract explicitly requires it; if conversion is added, preserve raw counts and conversion identity.
6. Propagate timeout, cancellation, unsupported operation, transport fault, device fault, invalid packet, missing sample, saturation and FIFO overrun as distinct states.
7. Use monotonic timestamps and strictly increasing per-device sequence numbers. A reset/recovery must discard buffered stale observations and begin a new acquisition epoch without replay.
8. Keep the driver `no_std` and allocation-free where the target contract requires it. Bound FIFO drains, buffers, retries, stack and execution time.
9. Add deterministic host fakes for register reads/writes, FIFO packets, clock advancement and fault injection.
10. Run the shared suite in `tests/support/driver_conformance.py` via `tests/test_driver_conformance.py`, plus driver-specific tests.
11. Add the exact driver manifest to the metadata-only catalog. Trust roots, hashes, signatures and activation policy are a separate security boundary; do not load user-uploaded code.
12. Build the exact target/profile pair and record the immutable source SHA and toolchain. Simulation is a separate level; HIL is separate again.

## Port implementation shape

A PPG adapter implements `helmet_hal::PpgPort`; an IMU adapter implements `helmet_hal::ImuPort`. The trait contract is intentionally small:

```rust
use helmet_hal::{ImuPort, ImuSample, SampleRead};
use helmet_core::InputStatus;

struct ExampleImuDriver {
    status: InputStatus,
    // Concrete bus, device configuration, bounded FIFO state and clock live here.
}

impl ImuPort for ExampleImuDriver {
    fn status(&self) -> InputStatus {
        self.status
    }

    fn read(&mut self) -> SampleRead<ImuSample> {
        // Probe/configure/read a bounded raw sample.
        // Return Unavailable(status) when no valid sample is ready.
        // Never replay a buffered sample after a fault or reset.
        todo!("implement against the selected device datasheet")
    }
}
```

The `todo!` is an interface sketch, not a working driver. Production code must implement bounded transactions and explicit fault/recovery behavior before the driver is listed as implemented.

## SPI and I2C notes

- I2C addresses use the validated `I2cAddress` type; use repeated-start `write_read` where the device protocol requires it.
- SPI configuration expresses frequency, clock mode and chip-select polarity/setup/hold. The current generic `SpiConfig` does not express every electrical property (for example bit order); document the BSP requirement and verify it at the BSP boundary rather than pretending the generic struct proves it.
- A bus capability in a profile is a declaration. It does not prove that the selected pins are wired or electrically compatible.

## Maturity labels

Keep these evidence levels distinct:

- `INTERFACE_CONTRACT`: metadata and interface shape only.
- `HOST_CONFORMANT`: deterministic fake-backed conformance passed.
- `TARGET_BUILD_VERIFIED`: exact firmware/profile target build passed.
- `SIMULATOR_VERIFIED`: supported simulator subset passed.
- Physical HIL acceptance: separate profile/instance-bound evidence and review.

A successful host test does not set physical status. Driver catalog resolution never loads or executes code. The trust/activation policy is a separate, fail-closed allowlist.

## Validation

From the repository root:

```sh
python3 -m unittest discover -s tests -p 'test_driver_conformance.py' -v
python3 -m unittest discover -s tests -p 'test_hardware_integration_docs.py' -v
```

Use the profile user guide for the Dashboard registry workflow. Do not describe a missing native resolver binary as a compatible result.