# MAX86141 raw PPG software example

This standalone Rust example exercises the repository's MAX86141 raw FIFO driver and `PpgPort` contract against a deterministic host-only SPI register/FIFO mock. No physical optical sensor, LED, board, or human subject is connected.

## Build and run

From the repository root:

    cargo test --manifest-path examples/sensor-ppg-max86141/Cargo.toml --locked --offline
    cargo run --manifest-path examples/sensor-ppg-max86141/Cargo.toml --locked --offline

## Interface

```mermaid
flowchart LR
    A["Deterministic raw FIFO words"] --> B["Mock MAX86141 registers and fault fixtures"]
    B --> C["Bounded SPI mode 0 transport"]
    C --> D["Max86141Driver"]
    D --> E["PpgPort"]
    E --> F["PpgSample: channel, LED slot, raw ADC count, timestamp, status"]
```

The driver exposes raw 19-bit optical counts, opaque channel/LED-slot identifiers, sequence/timestamp metadata, and the `InputStatus` quality state. It does not derive heart rate, SpO2, perfusion, oxygenation, or any clinical/physiological metric.

## Explicit host-simulation profiles

| Setting | Fixture value |
|---|---:|
| Device / datasheet | MAX86141 / Rev. 5, 2023-08-24 |
| SPI mode / clock | Mode 0 / 1 MHz |
| Chip select | CS1, active low |
| Setup / hold | 1 us / 1 us |
| Bounded transaction | 386 bytes / 1,000 us |
| FIFO word / capacity | 3 bytes / 128 words |
| Configuration ID | 42 |
| PPG config registers | 0x00 / 0x00 (mock only) |
| FIFO almost-full threshold | 0x20 |
| LED sequence registers | [0x71, 0x00, 0x00] (slots 1 and 7) |
| LED current registers | [0x00, 0x00, 0x00] (no physical emission) |

All optical register values are explicit test fixtures, not a validated acquisition profile. The MAX86141 driver deliberately provides no optical defaults. LED current is zero in this host fixture; FIFO samples are injected by the simulator and do not represent emitted light or measured tissue response.

## Mock and fault fixtures

`fixtures/max86141-host-sim-v1.json` records the part/revision registers, SPI profile, optical configuration, raw FIFO words, and fault cases. Tests cover wrong part ID, reset timeout, FIFO overflow, unsupported FIFO tags, and transport timeout. The driver must preserve raw counts and mark saturation/transport faults through `InputStatus`; it must not convert those states into physiological conclusions.

## Evidence boundary

Output is marked `SOFTWARE_SIMULATION_ONLY` and `physiological_accuracy=NOT_CLAIMED`. `heart_rate_bpm` and `spo2_percent` are explicitly `NOT_DERIVED`. No calibration, optical geometry, skin/tissue response, physiological accuracy, clinical interpretation, human-subject evidence, physical board operation, or HIL is claimed. No human-subject evidence is claimed.
