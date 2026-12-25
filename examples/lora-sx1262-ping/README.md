# LoRa / SX1262-style ping software example

This standalone Rust example demonstrates a bounded LoRa ping/receive workflow without physical radio hardware. It uses the project-owned STM32WL55JC SubGhzRadio contract, its LoRa configuration envelope, and the project-owned deterministic TransportProvider simulator.

The VirtualSx1262 adapter is an in-memory host mock. It does not initialize SPI, GPIO, an antenna, an STM32WL55JC board, or an external SX1262 module. The example name describes the intended integration shape; it does not assert that an SX1262 is fitted to the STM32WL55JC compile-only profile.

## Build and run

From the repository root:

    cargo test --manifest-path examples/lora-sx1262-ping/Cargo.toml --locked --offline
    cargo run --manifest-path examples/lora-sx1262-ping/Cargo.toml --locked --offline

The package uses only project-owned path dependencies. The repository pins Rust 1.88.0, matching the STM32WL55JC BSP crate.

## What the example exercises

- Validate the compile-only STM32WL55JC BSP profile and its declared sub-GHz capability envelope.
- Configure a virtual implementation of the project-owned SubGhzRadio trait.
- Transmit a deterministic PING frame and receive a deterministic PONG frame through a bounded host mock.
- Use TransportKind::Lora and SimulatedTransport to model packet loss, estimated delay, and bounded reconnect attempts with fixed seeds.
- Enforce payload size, profile airtime, duty-cycle budget, and an explicitly supplied region identifier.
- Report rf_range=UNVERIFIED and evidence_scope=SOFTWARE_SIMULATION_ONLY.

## Profile inputs are mandatory

The example has no default region and no built-in regulatory lookup. The caller must provide region_id, duty_cycle_permille, duty_cycle_window_ms, max_payload_bytes, and max_airtime_ms. The example fixture uses LAB-TEST-REGION and 100 permille only to make the test deterministic. These are synthetic inputs, not an EU868, US915, or other regulatory allowance.

The STM32WL55JC BSP LoRaConfig validation checks its documented silicon envelope (frequency 150–960 MHz, bandwidth 7.8–500 kHz, spreading factor 5–12). It does not validate every frequency/bandwidth combination, regional channel plan, EIRP, dwell-time rule, antenna, or SX1262-specific capability. A real adapter must load a reviewed profile for the exact radio, board, antenna and jurisdiction and apply all applicable constraints.

The generic transport simulator's loss, latency, range and reconnect values are software-test parameters, not LoRa RF specifications. The example intentionally leaves RF range unset; no range is inferred from simulated distance or a successful ping.

## Evidence boundary

This example establishes host-side interface behavior only. It does not establish real RF transmission, receive sensitivity, range, carrier/regional compliance, radio certification, GPS/location accuracy, physical board operation, antenna matching, physical HIL, or production readiness. The STM32WL55JC BSP currently labels its support maturity and physical status UNVERIFIED.
