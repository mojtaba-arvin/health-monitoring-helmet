# Dead-letter queue operations

## Purpose and safety boundary

Gateway delivery quarantines permanent upstream rejections instead of retrying them forever or silently dropping the source event. Central notification delivery already uses the durable notification outbox's `dead_letter` state. This feature exposes the two stores through scoped operator workflows; it does not create a second payload store.

The Gateway ingest boundary remains synthetic-only. These operations do not authorize human health-data collection or transmission.

## Gateway

- `GET /api/v1/dead-letters?limit=50` lists quarantined delivery metadata for the authenticated operator's tenant and explicit device scopes.
- `POST /api/v1/dead-letters/{event_id}/replay` requires `Idempotency-Key` (8–128 safe characters) and a bounded lowercase `reason_code`.
- Inspection returns event identity, pseudonymous device identity, sequence, state, priority, reason code, attempts, replay count, and enqueue/quarantine timestamps. It never returns canonical event JSON or raw event payload fields.
- Replay requeues the original durable outbox record; it does not create a new event or change `event_id`. Repeated requests with the same idempotency key and request data are read-after-write idempotent. Reusing the key with different data is a conflict.
- Only operators with the explicit `inspect_dead_letters` or `replay_dead_letters` purpose may use these operations. Results are tenant- and device-scoped and successful inspections/replays are audited.
- Manual replay is limited to three attempts per quarantined event. Quarantined rows remain within the existing delivery queue's event/byte capacity and expire using the configured Gateway `retention_seconds` policy.

## Central

Central's notification outbox remains the authoritative store for notification delivery state. Dead-letter inspection is a filtered view over incident notification history; it exposes metadata only and records an append-only `inspected` audit entry for operator reads. Replay uses the existing operator-only, site-scoped replay method, preserves the notification's stable provider idempotency key, and records an append-only replay audit entry.

- `GET /api/v1/incidents/{incident_id}/notifications` includes the `dead_letter` state for authorized operators; the `CentralDeadLetterQueue.inspect` facade returns only those records.
- `POST /api/v1/incidents/{incident_id}/notifications/{notification_id}/replay` remains the replay endpoint and requires an idempotency key.
- Per-tenant notification outbox capacity defaults to 10,000 entries and is configurable with `max_notification_outbox_entries` (bounded to 1–100,000). Capacity exhaustion fails the incident/outbox transaction rather than acknowledging an unpersisted notification.
- Terminal notification outbox records older than the configured `retention_seconds` are transitioned to a scrubbed `expired` tombstone and excluded from normal history and capacity counts; active pending/processing records are not expired. The append-only `notification_delivery_audit` rows are never deleted, and expired audit history remains available to operators only.

## Operational invariants

1. Preserve the original event/notification identity and provenance through quarantine and replay.
2. Never expose raw event JSON, physiological payloads, credentials, or adapter exception text in DLQ inspection or audit records.
3. Enforce tenant, device/site, role, purpose, and replay limits before mutation.
4. Persist idempotency and audit records in the same transaction as the replay state change.
5. Keep queue capacity and terminal-record retention finite; capacity exhaustion is explicit and fail-closed.
6. Do not infer clinical, regulatory, hardware, or human-data acceptance from software DLQ tests.
