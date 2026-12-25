# BG95 LTE / MQTT software example

This is a buildable, deterministic software example for the Quectel BG95-style AT-command and MQTT lifecycle. It uses the project-owned helmet-transport provider contract, an example-local AT command port, a deterministic modem state machine, and an in-memory MQTT broker mock.

It does not open a UART, create a socket, contact a broker, probe a modem, use a SIM, read credentials, or transmit over LTE. The command responses, signal values, network name, delivery receipt, and broker acknowledgement are fixed test fixtures.

## Build and run

From the repository root:

    cargo test --manifest-path examples/lte-bg95-mqtt/Cargo.toml --offline
    cargo run --manifest-path examples/lte-bg95-mqtt/Cargo.toml --offline

The example has no crates.io dependencies. Its only dependency is the project-owned helmet-transport crate.

Expected output is deterministic and includes:

- transport=lte and availability=available from the software transport simulator;
- the number of AT commands executed;
- the MQTT topic and packet identifier accepted by the in-memory broker;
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
7. AT+QMTPUB — request a QoS 1 publish prompt, then write the exact bounded payload length.
8. AT+QMTDISC and AT+QMTCLOSE — disconnect and close the mock session.

The modem rejects commands that are out of order, unsupported, oversized, or issued while a publish prompt is pending. The broker mock rejects invalid endpoints, invalid state, unsupported QoS, empty payloads, and configured publish failures. An injected open timeout is available to exercise failure handling without wall-clock sleeps.

## Interfaces and boundaries

- helmet-transport::TransportProvider is the project-owned, hardware-neutral transport interface used for the LTE scenario status and deterministic send receipt.
- AtCommandPort is intentionally local to this example. The current HAL does not expose a production UART modem port; the separate BG95 driver work owns that future hardware adapter.
- MqttBroker is a small example boundary. MockMqttBroker is in-memory and returns deterministic PUBACK metadata; it is not a full MQTT 5 broker.
- The mock client uses no username or password. A future production adapter must use opaque credential references and must never put secrets in AT command strings, logs, Issues, or source files.

The example does not establish BG95 firmware/revision compatibility, RF performance, carrier registration, SIM provisioning, TLS certificate behavior, broker interoperability, power consumption, physical board support, or production reliability. Validate the exact modem firmware and Quectel command variant before any physical integration. Physical HIL and production acceptance remain UNVERIFIED.
