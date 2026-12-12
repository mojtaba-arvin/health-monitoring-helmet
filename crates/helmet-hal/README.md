# helmet-hal implementation guide

`helmet-hal` is the vendor-neutral boundary between domain/application code and physical sensor implementations.

## Stable role ports

- `PpgPort` returns raw, timestamped optical observations.
- `ImuPort` returns raw, timestamped inertial observations.
- `PpgSample`, `ImuSample`, and `SampleMetadata` are project-owned contracts.
- `SimulatorBackend` is one implementation of those same ports.

Physical drivers must implement the same traits. They may live in separate crates (for example, a driver for a specific sensor family) and depend on a board-support/platform HAL for bus, GPIO, DMA, timers and interrupts. Do not put vendor register definitions or SDK types in these shared contracts.

## Extending the project

- A new device implementing an existing role should implement that role's port without changing domain consumers.
- A genuinely new device role should receive a separately named, versioned contract and conformance suite; do not force unrelated devices into PPG or IMU types.
- A new MCU/board should provide a platform/BSP implementation. It must not require domain code to import a vendor SDK.
- Keep hardware-specific features optional and explicit. Avoid a single mandatory vendor feature in the default build.
- Record exact device/board revisions and capabilities in a profile. Do not assume every profile supports every role.

See [Hardware platform and replaceability contract](../../docs/architecture/hardware-platforms.md) for profile, compatibility, evidence, and contribution requirements.
