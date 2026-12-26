# ICM-42686-P raw IMU software example

This standalone Rust example probes, configures, starts and reads the project-owned ICM-42686-P driver through its four-wire SPI transport. It runs on the host using an in-memory register/FIFO device and a deterministic monotonic clock; no physical sensor or board is opened.

## Build and run

From the repository root:

    cargo test --manifest-path examples/sensor-imu-icm42686/Cargo.toml --locked --offline
    cargo run --manifest-path examples/sensor-imu-icm42686/Cargo.toml --locked --offline

## Explicit software profiles

- SPI fixture profile: 1 MHz, mode 0, active-low chip select 3, 1 us setup and hold, bounded 32-byte transactions. The ICM-42686 transport validates mode, active polarity, maximum 24 MHz clock, and transaction bounds.
- Sensor acquisition profile: configuration ID 42, ±16 g accelerometer, ±2000 dps gyroscope, 100 Hz paired ODR, 16-byte FIFO watermark, and the driver's 16-bit FIFO packet format.
- The FIFO packet is 16 bytes; a four-wire SPI read includes one command byte. Oversized bursts and invalid FIFO watermarks are rejected.
- The monotonic clock is simulated and advances deterministically through the sensor's startup interval. FIFO samples are delivered only after the driver has applied the requested ODR following warm-up.

These are explicit host-test fixtures, not a physical board pinout or production BSP profile. Board routing, chip-select wiring, clock-tree tolerance, interrupt wiring, mounting orientation, calibration, and physical sensor operation remain UNVERIFIED.

## Stage 1 motion fixture and independent truth

The raw six-axis fixture mirrors the Stage 1 simulator output in fixtures/stage1-fall-v1.json. tests/test_example_imu_icm42686.py regenerates it through sim.signals.imu_motion and checks estimator-input samples separately from the simulator-owned ground_truth labels. The Rust example consumes only the raw sample axes and metadata; it never consumes ground truth as a driver input or detector output.

The scenario contains pre-event, freefall-like, impact-like, and post-event-stillness phases. Those labels describe a synthetic simulator trajectory only. The example verifies raw signed counts, sequence/configuration metadata and driver timestamps; it does not estimate orientation, classify a fall, produce an alert, or claim calibrated g/dps values.

## Evidence boundary

Output is marked SOFTWARE_SIMULATION_ONLY, physical_imu=UNVERIFIED, and fall_detection=NOT_EVALUATED. No sensor accuracy, calibration, physical board operation, safety behavior, or HIL claim is made.
