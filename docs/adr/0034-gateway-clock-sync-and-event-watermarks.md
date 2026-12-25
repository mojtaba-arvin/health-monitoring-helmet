# ADR 0034: Gateway clock synchronization and event-time watermarks

- **Status:** Accepted
- **Date:** 2026-12-25
- **Related:** ADR 0008 (protocol wire contract), ADR 0021 (offline delivery and recovery), ADR 0029 (device integration and signal processing), ADR 0033 (fall-confirmation protocol contract)
- **Scope:** Software clock mapping and event-time ordering only; no wire-protocol change.

## Context

The existing protocol and telemetry contracts already carry per-device sequence and time metadata. SensorWindow includes boot_id, window sequence, and capture/sample timestamps. ADR 0008 makes monotonic timestamps diagnostic/order metadata rather than replay identities and does not promise that a monotonic clock survives reboot. ADR 0021 requires source event/capture time, Gateway receive time, and durable-commit time to remain distinct; wall-clock time is not a deduplication key or a global ordering oracle. ADR 0029 requires time-alignment uncertainty to remain visible.

The missing software foundation is a reproducible mapping from a device's monotonic clock to the Gateway's UTC clock, a bounded drift estimate, strict per-device sequence/timestamp observation, and event-time watermarks that make late-event handling explicit.

## Decision

### 1. Gateway clock source

- The Gateway reads UTC from the host system clock and elapsed time from a monotonic clock. It captures the two readings as a pair and reports the read-skew/resolution bound.
- The host's NTP/chrony synchronization state is **unknown** unless an optional injected status provider supplies evidence. The core library does not run an NTP daemon, contact a public time server, or claim that the host clock is synchronized to true UTC.
- Internal timestamps remain UTC epoch integers or timezone-aware UTC datetimes. Local timezone conversion is an explicit presentation-boundary operation only.

### 2. Device clock offset and drift

- On device connect (and after a boot_id change), the Gateway accepts a bounded four-timestamp exchange: device monotonic send/receive times and Gateway UTC plus monotonic receive/send pairs.
- The offset and delay calculation follows the four-timestamp equations in RFC 5905 §8. Gateway monotonic processing time is used to calculate network delay and detect a wall-clock step during each exchange. Across successive samples in one boot epoch, elapsed Gateway UTC must also agree with elapsed Gateway monotonic time within the configured step tolerance; a divergence is rejected rather than fitted as device drift.
- Each estimate is relative to the Gateway host's system UTC. Its uncertainty includes half the measured network round-trip delay, Gateway clock-read uncertainty, device timestamp resolution, and the bounded regression residual.
- Drift is fitted only from successive samples for the same (device_id, boot_id) clock epoch. Samples from different boot IDs are never combined. A boot change starts a fresh estimate.
- Corrected UTC is a derived view. The original device monotonic timestamp, sequence, and boot identity are preserved unchanged. The estimator is not a replay-protection mechanism and does not replace authenticated event identity.

### 3. Sequence and timestamp semantics

- Sequence and monotonic timestamp observations are scoped by device and boot_id.
- A forward sequence gap is accepted with an explicit missing-count result. Duplicate and reordered sequences are rejected with explicit outcomes. A non-increasing timestamp within the same boot epoch is rejected as a timestamp regression.
- A new boot_id starts a new clock/sequence epoch. No implicit timestamp reset or wraparound is inferred within an epoch.
- No global total ordering across devices is claimed.

### 4. Event-time watermarks

- Watermarks are maintained per caller-defined stream/partition and use corrected UTC event time, never Gateway receive wall time.
- The watermark is max_observed_event_time - configured_allowed_lateness. The watermark never moves backwards.
- Events inside the configured lateness bound are accepted and explicitly marked late. Events older than the watermark return an explicit TOO_LATE decision with the watermark and lateness reason; the tracker does not silently discard or mutate the event. The caller remains responsible for durable quarantine/loss accounting.
- Stream-count and sample-count bounds are explicit constructor configuration. The core does not invent deployment-specific lateness or capacity values.

### 5. Standards and implementation sources

- **RFC 5905**, *Network Time Protocol Version 4: Protocol and Algorithms Specification*, June 2010, especially §8 (offset/delay equations). Source: https://www.rfc-editor.org/rfc/rfc5905. The RFC is an IETF standard; no RFC text or implementation code is copied.
- **RFC 3339**, *Date and Time on the Internet: Timestamps*, July 2002. Source: https://www.rfc-editor.org/rfc/rfc3339. The RFC is an IETF standard; no RFC text or implementation code is copied.
- Python standard-library time and datetime APIs provide the local clock primitives and UTC representation. Python is distributed under the Python Software Foundation License.
- No third-party package, network time provider, hospital service, MQTT broker, or cloud account is required for core use or tests.

This is an application-level clock-offset estimator using NTPv4 equations, not a complete NTPv4 implementation, conformance certification, or proof of host UTC accuracy.

## Consequences

- Gateway receive and commit timestamps remain separate from device event time.
- Consumers can distinguish on-time, bounded-late, too-late, unsynchronized, and uncertain-clock observations without rewriting source timestamps.
- A bad or stepped Gateway wall clock remains visible as a rejected sample or unknown host synchronization state; the code does not conceal it or misclassify a host-clock step as device oscillator drift.
- Physical timing accuracy, radio delay bounds, MCU oscillator accuracy, target firmware integration, and HIL timing acceptance remain separate evidence requirements.
- No protocol fields, key epochs, replay identities, or wire encodings are changed.

## Verification

The implementation must cover deterministic UTC/monotonic capture, offset uncertainty, drift estimation without source-timestamp mutation, boot-epoch reset, sequence gaps/duplicates/reordering, bounded-late and too-late watermark decisions, presentation-only timezone conversion, and fail-closed unknown fields. All tests use local deterministic clocks and mocks.
