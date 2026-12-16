# Optional BLE transport profile

## Boundary and current status

BLE is an optional profile capability, not a universal helmet requirement. The adapter in `helmet-transport-ble` is a no-std, allocation-free transport core for complete ADR 0008 protocol frames. It does not include a vendor BLE stack, radio driver, board selection, GATT service implementation, key store, or physical RF evidence.

A BSP implements the `BleGattPort` boundary. The selected profile must explicitly expose `PlatformCapability::BleRadio`; profiles without that capability fail closed. The negotiated GATT characteristic value limit, reassembly timeout, expected authenticated device ID, and compile-time queue capacity are supplied by the caller. There are no assumed MTU, connection-role, timing, power, or queue defaults.

## Frame transport

The adapter transports only complete encoded protocol frames; adding BLE does not enable a raw physiological-data stream. It fragments a complete encoded protocol frame into bounded GATT values. Each fragment carries a sender frame ID, zero-based fragment index, fragment count, and total frame length. Reassembly requires exact lengths, in-order fragments, a stable frame ID, a bounded injected monotonic deadline, and a complete frame within the protocol maximum.

Transmit fragments use a two-phase API: encode/peek, send through the GATT port, then commit. A failed send does not advance the fragment cursor. Receive queues and transmit queues have a caller-selected fixed capacity; queue exhaustion is reported as backpressure rather than silent overwrite.

A disconnect discards queued and partial frames and reports the exact dropped counts. Reconnect returns to an unauthenticated state and requires a fresh authenticated protocol frame. The adapter retains the authenticated key-epoch/sequence high-water state across reconnects to reject replay and report sequence gaps.

## Authentication and identity

The application supplies a `FrameAuthenticator` implementation. It must verify the complete ADR 0008 authenticated frame, key epoch, replay policy, and stable device identity before returning authenticated metadata. The adapter then binds the frame to the profile's expected device ID and rejects wrong-device, stale, duplicate, or rolled-back sequence state.

BLE pairing/bonding is a separate link-layer control and does not replace application-layer authentication or device authorization. The adapter never stores keys or persists secrets. It does not bind identity to a rotating BLE address; identity comes from the authenticated protocol frame.

## BSP and physical boundary

The current adapter is a single-connection transport core. The BSP must select and document central/peripheral role, concurrent connection limits, pairing/bonding policy, key lifecycle, GATT service/characteristic versioning, address-rotation behavior, and negotiated MTU/data-length policy before a profile can claim BLE compatibility. These choices are intentionally not invented by this transport crate.

The caller supplies explicit `Available`, `Suspended`, or `Fault` power state. Suspension pauses transport without inventing a battery/runtime estimate. A power fault disconnects and drops pending frames with a report. No radio duty-cycle, current, battery-life, RF range, antenna, pairing interoperability, coexistence, or physical BLE support claim is made.

The current Renode nRF52840 and STM32U585CI compile-only profiles do not establish an installed BLE radio. The software adapter is host-tested and cross-compiled for the supported Cortex-M target without promoting either profile to BLE-capable. Deterministic fragment-mutation tests exercise malformed headers, lengths, ordering, and duplicate delivery. Pairing/bonding behavior, radio interoperability, coexistence, antenna performance, and energy remain profile-specific BSP/HIL work.
