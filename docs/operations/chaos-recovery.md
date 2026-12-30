# Local chaos recovery runbook

**Scope:** deterministic, local-only software fault injection for Issue #978.  
**Evidence:** `python -m unittest tests.test_chaos_recovery`.  
**Related:** [ADR-0036](../adr/0036-encrypted-offhost-disaster-recovery.md) and the [disaster-recovery operations guide](disaster-recovery.md).

This runbook does not authorize production fault injection. The suite uses synthetic
tenant/device IDs, fake transports, fake clocks, and temporary databases. It does
not require a physical helmet, live credentials, or an external cloud.

## Gateway to Central partition

**Detection:** the Gateway delivery attempt reports `retry_scheduled`; the durable
outbox still reports the event as pending and its event ID remains unchanged.

**Recovery:** restore the simulated transport connection, advance the fake clock
past the scheduled retry time, and run one bounded delivery attempt. Do not delete
or recreate the event to force delivery.

**Verification:** the original event ID is delivered once, per-device sequence
order is preserved, the pending count returns to zero, and the durable event
remains available in replay.

Evidence: `tests/test_chaos_recovery.py::test_gateway_central_partition_preserves_store_and_forward`.

## Latency and packet loss

**Detection:** deterministic transport attempts time out while the durable outbox
retains the same event IDs and source ordering.

**Recovery:** allow the configured bounded retry schedule to become due and retry
the original batch. A socket response or transport-level acknowledgement is not
a durable application commit.

**Verification:** all attempts contain the same ordered event IDs; only the
authenticated `durable-commit` outcome removes pending outbox rows and increments
the durable acknowledgement count.

Evidence: `tests/test_chaos_recovery.py::test_latency_and_packet_loss_preserve_event_identity_and_ordering`.

## Disk saturation and database failure

**Detection:** SQLite reports `database or disk is full` or the database cannot
be opened. The write operation raises; it must not return an accepted result.

**Recovery:** restore writable storage/database availability, retry the same
event ID and sequence, and verify that the transaction commits exactly once.
For host recovery, follow the SQLite online-backup and restore procedure in the
[disaster-recovery operations guide](disaster-recovery.md#6-recovery-runbook).

**Verification:** no partial event, cursor, audit row, or Central acknowledgement
is created during the injected failure; the same operation succeeds after the
database is available.

Evidence: `tests/test_chaos_recovery.py::test_disk_and_database_faults_fail_closed_and_recover`.

## Certificate revocation

**Detection:** Central disables the enrolled Gateway certificate fingerprint
and advances the identity revision. A stale `SiteGateway` registration is no
longer authorized to ingest events.

**Recovery:** rotate to a separately provisioned certificate fingerprint using
the current expected identity revision. Do not re-enable or reuse the revoked
fingerprint.

**Verification:** the stale registration raises `CentralAuthorizationError`
and creates no event; the new fingerprint is accepted only after the explicit
revision-checked rotation.

Evidence: `tests/test_chaos_recovery.py::test_certificate_revocation_causes_authorized_fail_closed_state`.

## Slow consumer and queue saturation

**Detection:** a slow in-flight consumer holds its source head while non-critical
admission reaches the configured synthetic boundary.

**Recovery:** allow other eligible source heads to progress. Critical work may
use the reserved capacity, but a later event from the same source must not
overtake its earlier in-flight event.

**Verification:** a critical event from another source is selected, non-critical
admission is rejected at the reserve boundary, and same-source FIFO is preserved
when the slow consumer acknowledges.

Evidence: `tests/test_chaos_recovery.py::test_slow_client_and_queue_saturation_preserve_critical_events`.

## Operational boundary

The tests establish software behavior only. They do not prove host capacity,
production retry timing, physical sensor behavior, real certificate revocation
propagation, off-host backup availability, or service SLOs. Production fault
injection requires separately approved operational configuration and evidence.
