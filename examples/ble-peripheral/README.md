# BLE peripheral / GATT telemetry software example

This standalone Rust example demonstrates a single simulated BLE peripheral and central using the project's bounded, no-std helmet-transport-ble adapter. It adds a versioned, test-only GATT service descriptor and characteristic-specific access policy. No Bluetooth stack, radio driver, controller, pairing operation, socket, or physical board is initialized.

## Build and run

From the repository root:

    cargo test --manifest-path examples/ble-peripheral/Cargo.toml --locked --offline
    cargo run --manifest-path examples/ble-peripheral/Cargo.toml --locked --offline

The package uses only project-owned path crates. The test target runs on the host; no BLE hardware or radio is required.

## Versioned service fixture

The example exposes service version 1 with three characteristics:

- Version: public read-only discovery; contains no telemetry or secrets.
- Telemetry: notification only after an authenticated central protocol frame has been accepted.
- Control: write only for the authenticated, profile-allowlisted central identity.

The UUIDs are explicitly TEST-ONLY fixture values. They are not production assignments and must not be copied into a released product. Per the repository BLE profile and ADR 0029, production UUIDs, security level, pairing/bonding policy, command permissions, address rotation, and negotiated MTU policy require a separately reviewed, versioned profile/ADR.

## Authentication, identity and transport behavior

The example constructs a synthetic host HardwareProfile that explicitly declares PlatformCapability::BleRadio. This is a software test profile, not a physical BSP claim. BleAdapter receives an explicit negotiated-value-length fixture, reassembly deadline, expected authenticated central device ID, and fixed queue capacity.

The simulated central sends a complete ADR 0008 frame. The example's FrameAuthenticator verifies the protocol AEAD tag, device identity, key epoch and replay window using helmet-proto; the BLE adapter independently binds the authenticated identity to its expected peer and retains sequence high-water state across reconnects. BLE connection state or pairing alone is never treated as application authorization.

The 24-byte GATT value fixture forces fragmentation. The adapter's two-phase transmit path commits a fragment only after the simulated GATT port accepts it. The example exercises receive reassembly, authenticated telemetry notification, characteristic access scopes, partial-frame discard on disconnect, reconnect to an unauthenticated state, and fresh authentication before transport resumes.

The value length, reassembly deadline, queue capacity, keys and UUIDs are deterministic test fixtures, not negotiated radio measurements or production secrets. The fixed keys are public test-only keys and must never be reused in production.

## Evidence boundary

The simulated central and GATT port are in-memory only. This example does not establish BLE pairing/bonding interoperability, radio availability, address privacy/rotation, MTU negotiation on a controller, coexistence, RF range, antenna performance, energy/battery behavior, physical BSP support; physical HIL is not performed. Physical BLE status and RF range remain UNVERIFIED; output is marked SOFTWARE_SIMULATION_ONLY.
