# helmet-hal implementation guide

`helmet-hal` is the vendor-neutral boundary between domain/application code and physical sensor implementations.

## Stable role ports

- `PpgPort` returns raw, timestamped optical observations.
- `ImuPort` returns raw, timestamped inertial observations.
- `PpgSample`, `ImuSample`, and `SampleMetadata` are project-owned contracts.
- `SimulatorBackend` is one implementation of those same ports.

Physical drivers must implement the same traits. They may live in separate crates (for example, a driver for a specific sensor family) and depend on a board-support/platform HAL for bus, GPIO, DMA, timers and interrupts. Do not put vendor register definitions or SDK types in these shared contracts.

## Platform profiles and capability validation

The `platform` module defines allocation-free, vendor-neutral descriptors for a board, processor and device-driver instances. BSPs may publish static `HardwareProfile<'static>` values; host-side tools may construct the same descriptors with borrowed runtime strings (`HardwareProfile<'a>`) whose lifetime is bounded by the parsed request. An application declares `ProfileRequirements<'a>` and calls `validate_profile` before starting dependent tasks. The compatibility resolver consumes borrowed buses, pins, clocks, rails and requirements without leaking runtime data or duplicating resolver rules in the Dashboard.

- Device roles are project-owned strings, while vendor/model/revision and driver identity remain descriptive implementation metadata.
- Multiple instances may satisfy the same role, and one profile may combine devices from unrelated manufacturers.
- Each driver declares the platform facilities it needs (for example SPI, GPIO or timer capture). Validation rejects a profile whose BSP does not expose them.
- Application requirements can additionally require specific roles and platform facilities. Unsupported features fail closed instead of being silently emulated.
- The descriptor is metadata and performs no probing. Static BSP profiles and borrowed host-side profiles use the same validation rules. It does not prove that the declared hardware is installed, wired correctly, electrically compatible, or physically tested.
- Serial numbers, lot IDs, calibration certificates and physical validation status belong in the separate physical-evidence manifest, not in a design-time profile.

A BSP may publish more than one profile. Firmware/product builds select the intended profile and driver implementations; the domain core continues to consume the same typed ports.

## Extending the project

- A new device implementing an existing role should implement that role's port without changing domain consumers.
- A genuinely new device role should receive a separately named, versioned contract and conformance suite; do not force unrelated devices into PPG or IMU types.
- A new MCU/board should provide a platform/BSP implementation. It must not require domain code to import a vendor SDK.
- Keep hardware-specific features optional and explicit. Avoid a single mandatory vendor feature in the default build.
- Record exact device/board revisions and capabilities in a profile. Do not assume every profile supports every role.

See [Hardware platform and replaceability contract](../../docs/architecture/hardware-platforms.md) for profile, compatibility, evidence, and contribution requirements.
