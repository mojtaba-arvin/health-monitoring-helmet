# ADR 0034 — Gateway clock synchronization and event-time watermarks

- **Status:** accepted
- **Date:** 2026-12-25
- **Decision owner:** Repository maintainers
- **Scope:** Gateway device-clock synchronization; Central event-time sequencing and window watermarks; consumers of timestamped sensor events.
- **Requirements:** SYS-01, FR-07, NFR-07
- **Implementation Issues:** #1025
- **Verification:** `tests/test_clock_sync_watermark.py`; exact-head CI evidence is being recorded by PR #1356.
- **Review:** not_reviewed; no completed review date or next review due date is recorded

## Context

The core boundary requires strictly monotonic sample timestamps (SYS-01), while telemetry frames carry sequence and integrity fields and must tolerate packet loss (FR-07, NFR-07). Device monotonic clocks are useful for ordering within a boot epoch, but they are not UTC clocks: their epoch is local, their rate can drift, and they reset on reboot. Gateway wall time can also be stepped or slewed by host time synchronization. Network delay and asymmetry make a single receive timestamp insufficient to reconstruct device event time.

The Gateway must remain usable without requiring device-side NTP/PTP connectivity; this is a design constraint, not a claim that this task implements durable offline storage. The current task implements a source-level synchronization and event-time foundation in `gateway/time_sync.py` and `central/watermark.py`; it does not change the device wire format or claim that any physical sensor, board, or clinical workflow has been validated.

The four-timestamp offset and delay calculation follows RFC 5905 §8 (NTPv4). UTC presentation uses RFC 3339 formatting. These standards define timestamp representation and estimation mechanics; they do not prove that the host clock is synchronized or that a device clock is accurate.

## Decision

1. The Gateway captures UTC and monotonic readings separately around each synchronization exchange. A four-timestamp estimate derives device-to-Gateway UTC offset and network round-trip delay. Sample uncertainty includes half the measured network delay, Gateway clock-read uncertainty, and device timestamp resolution.
2. Estimates are keyed by device identity and boot identity. Samples from different boot epochs are never combined. The estimator may model device drift from samples within one epoch, but it preserves the original device-monotonic timestamp and returns corrected UTC plus uncertainty as separate derived values.
3. Gateway UTC/monotonic pairs are checked both within each exchange and between successive samples in one device boot epoch. If elapsed UTC diverges from elapsed Gateway monotonic time beyond the configured step tolerance, the sample is rejected; a host wall-clock step must not be fitted as device oscillator drift. NTP synchronization is reported only when an explicit status provider supplies evidence; otherwise the state remains unknown.
4. Sequence tracking is per device and boot epoch. Gaps, duplicates, reordering, timestamp regressions, and boot changes are explicit outcomes rather than silent normalization.
5. Event-time watermarks are per stream and advance from the greatest observed event time minus the configured allowed lateness. A too-late event returns an explicit decision, reason, and current watermark to the caller. The tracker does not silently discard or mutate the event; the caller owns durable audit or quarantine behavior.

This decision does not require NTP/PTP on devices, alter telemetry wire fields, rewrite original timestamps, or authorize physical-HIL, calibration, clinical, or safety claims.

## Alternatives considered

| Alternative | Benefits | Costs / risks | Reason not selected |
|---|---|---|---|
| Order events by Gateway receive time only | Simple and always available at ingestion | Hides device event time, offline delay, network reordering, and late data | Rejected because receive time is not a substitute for event time |
| Require NTP/PTP synchronization on every device | Could provide a common wall-clock basis when fully deployed | Adds network, firmware, power, and operational dependencies; unavailable during offline operation | Rejected because synchronization cannot be a device prerequisite |
| Trust device wall-clock timestamps without paired monotonic evidence | Minimal implementation and payload changes | Wall-clock steps, reboot resets, and drift are indistinguishable from real event-time changes | Rejected because ordering and uncertainty would be unbounded |
| Use paired Gateway UTC/monotonic samples with per-device/boot estimation and per-stream watermarks | Preserves source time, exposes uncertainty, and supports offline and late-event semantics | Requires explicit boot identity, uncertainty handling, and caller-owned late-event policy | Selected; the implementation is bounded and does not change the wire contract |

## Consequences

- Original device-monotonic timestamps remain immutable. Corrected UTC is derived and accompanied by uncertainty; consumers must retain both if they persist a correction.
- Network asymmetry and timestamp resolution limit accuracy. The uncertainty value is part of the result, not hidden behind a point estimate.
- A device reboot starts a new clock epoch. No estimator state crosses boot identities.
- A Gateway clock step is surfaced as a rejected sample. If no host synchronization provider is available, the host synchronization state remains unknown.
- Sequence and watermark decisions are explicit. Consumers must record or quarantine too-late events; this library does not silently drop them.
- The API is additive and source-level. No wire migration is required. Any future persisted corrected-time schema must preserve source timestamp, boot identity, offset, and uncertainty.
- Canonical timestamps remain integer nanoseconds. Python datetime presentation is microsecond-resolution and must not be used as the persisted precision source.
- The conservative step tolerance can reject samples during unexpectedly large host-clock slews. Such rejections are visible and require operational review rather than automatic acceptance.

## Requirements and component traceability

| Requirement ID | Component / bounded context | Implementation Issue | Verification evidence |
|---|---|---|---|
| SYS-01 | Gateway clock synchronization and device boot epochs | #1025 | `test_device_clock_sync_estimates_drift_without_rewriting_original_timestamps` |
| FR-07 | Gateway telemetry timestamp normalization | #1025 | `test_gateway_clock_sync_uses_utc_and_records_offset_uncertainty` |

| NFR-07 | Per-device sequence and event-time semantics | #1025 | `test_sequence_and_monotonicity_detect_loss_and_reordering`; `test_watermark_handles_bounded_late_events_without_silent_drop` |

## Risks and revisit triggers

- Revisit the uncertainty model if measured network asymmetry exceeds the half-round-trip bound or device timestamp resolution changes.
- Revisit the Gateway step tolerance if production NTP slew behavior causes repeated false rejections; do not silently widen it without evidence.
- A missing or reused device boot identity invalidates per-boot estimation. Consumers must treat the epoch as unknown rather than combine samples.
- Every event consumer must define durable audit/quarantine behavior for too-late events before using the watermark decision to gate persistence or downstream actions.
- Revisit this ADR if the device wire protocol adds authenticated UTC synchronization, if corrected timestamps become a persisted source of truth, or if a new time authority is introduced.

## References and implementation boundary

- IETF RFC 5905, *Network Time Protocol Version 4: Protocol and Algorithms Specification*, June 2010, §8 (four-timestamp offset/delay equations): https://www.rfc-editor.org/rfc/rfc5905. Accessed 2026-12-25.
- IETF RFC 3339, *Date and Time on the Internet: Timestamps*, July 2002: https://www.rfc-editor.org/rfc/rfc3339. Accessed 2026-12-25.
- Python 3.11 standard-library time and datetime references: https://docs.python.org/3.11/library/time.html and https://docs.python.org/3.11/library/datetime.html. Accessed 2026-12-25.
- Python 3.11 licensing reference (Python Software Foundation License): https://docs.python.org/3.11/license.html. Accessed 2026-12-25.

The implementation uses only the Python standard library. No RFC text or implementation code is copied, no third-party dependency is introduced, and this is an application-level estimator rather than a full NTPv4 client or synchronization/certification claim.

## Review history

No periodic review has been completed. The machine-readable register records ADR-0034 as `not_reviewed`; no completed review date is claimed. No next review date is recorded while the decision remains not_reviewed.
