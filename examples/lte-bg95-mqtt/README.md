# BG95 LTE / MQTT software example

This is a buildable, deterministic software example for the Quectel BG95-style AT-command and MQTT lifecycle. It uses the project-owned helmet-transport provider contract, the helmet-proto authenticated frame codec and replay window, an example-local AT command port, a deterministic modem state machine, and an in-memory MQTT broker mock.

It does not open a UART. It does not create a socket, contact a broker, probe a modem, use a SIM, read credentials, or transmit over LTE. The command responses, signal values, network name, delivery receipt, and broker acknowledgement are fixed test fixtures.

## Build and run

From the repository root:

    cargo test --manifest-path examples/lte-bg95-mqtt/Cargo.toml --offline
    cargo run --manifest-path examples/lte-bg95-mqtt/Cargo.toml --offline

The example depends only on project-owned path crates. helmet-proto brings in the repository's pinned authenticated-encryption dependency; no MQTT client, serial-port library, or network client is used.

Expected output is deterministic and includes:

- transport=lte and availability=available from the software transport simulator;
- the number of AT commands executed;
- the MQTT topic and packet identifier accepted by the in-memory broker;
- protocol=helmet-proto-v1 and idempotency=replay-window;
- evidence_scope=SOFTWARE_SIMULATION_ONLY;
- activation_allowed=false.

Running the example twice with the same source produces byte-identical stdout.

## Demonstrated command lifecycle

The mock accepts this bounded command subset:

1. AT and ATE0 — modem response and echo configuration.
2. AT+CPIN? — deterministic SIM-ready fixture.
3. AT+CSQ and AT+QNWINFO — deterministic signal and CAT-M1 network-information fixtures.
4. AT+CGATT? — deterministic packet-service attachment fixture.
5. AT+QMTOPEN — open the configured broker.mock endpoint in memory.
6. AT+QMTCONN — connect the fixed helmet-demo client.
7. AT+QMTPUB — request a QoS 1 publish prompt, then write the exact bounded authenticated-frame length.
8. AT+QMTDISC and AT+QMTCLOSE — disconnect and close the mock session.
9. AT+CFUN=1,1 — exercise the reset path; an injected reset timeout is returned as an explicit error.

The modem rejects commands that are out of order, unsupported, oversized, or issued while a publish prompt is pending. An injected network loss is returned as NetworkLost; it is never converted into a healthy signal or registration response. An injected open/reset timeout is deterministic and does not rely on wall-clock sleeps.

## protocol authentication and idempotency

The example encodes a deterministic-CBOR telemetry envelope with helmet-proto::encode_frame. The frame header carries a non-zero device ID, key epoch, sequence and monotonic timestamp. The in-memory broker verifies the CRC and ChaCha20-Poly1305 authentication tag with a fixed test-only key before accepting the message.

After authentication, the broker applies the project ReplayWindow to the (device ID, key epoch) sequence. Replaying the same authenticated frame is rejected and does not create a second accepted message. A frame encoded with a different key fails authentication. The example also rejects a lower key epoch; production systems must persist the per-device epoch high-water mark and replay window atomically with the accepted telemetry record.

The fixed key and CBOR payload are public test fixtures only. Never reuse the key in production. This in-memory broker models the acceptance contract; it is not durable storage or a complete MQTT 5 broker.

## Interfaces and boundaries

- helmet-transport::TransportProvider is the project-owned, hardware-neutral transport interface used for LTE scenario status and a deterministic send receipt.
- helmet-proto provides authenticated frame encoding/decoding and the 64-frame replay window.
- AtCommandPort is intentionally local to this example. The current HAL does not expose a production UART modem port; separate BG95 driver work owns that future hardware adapter.
- MqttBroker is a small example boundary. MockMqttBroker is in-memory and returns deterministic PUBACK metadata.
- The mock client uses no username or password. A future production adapter must use opaque credential references and must never put secrets in AT command strings, logs, Issues, or source files.

The example does not establish BG95 firmware/revision compatibility, RF performance, carrier registration, SIM provisioning, TLS certificate behavior, broker interoperability, power consumption, physical board support, or production reliability. Validate the exact modem firmware and Quectel command variant before any physical integration. physical HIL and production acceptance remain UNVERIFIED.
