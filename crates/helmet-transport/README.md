# helmet-transport

A host-side, hardware-neutral `TransportProvider` contract with deterministic
software simulators for BLE, Wi-Fi, LTE, and LoRa/LoRaWAN transport kinds.

The contract reports availability, a synthetic signal-quality estimate,
synthetic latency/bandwidth estimates, declared capabilities, typed send
receipts, and typed failures. The simulator supports seeded packet loss,
range boundaries, payload limits, and bounded reconnect attempts.

All values are scenario inputs or deterministic software outputs. They are
**not physical radio measurements or performance claims**. This crate does
not implement a radio stack, a hardware driver, network access, production
connectivity, or emergency dispatch. A passing test establishes software
contract behavior only; it does not establish coverage, throughput, latency,
reliability, certification, safety, or field performance.

Run the standalone crate checks from the repository root:

```sh
cargo test --all-targets --offline --locked --manifest-path crates/helmet-transport/Cargo.toml
cargo run --quiet --offline --locked --manifest-path crates/helmet-transport/Cargo.toml --example transport_matrix -- 20261222
```
