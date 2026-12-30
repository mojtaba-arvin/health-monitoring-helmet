# Notification delivery failure

## Detection

A notification remains pending, enters dead_letter, or records a bounded failed/unknown adapter outcome. The incident record and its durable notification intent must remain intact. Notification adapter receipt, delivery, and human responder acknowledgement are separate states.

## Triage

Use the authenticated, tenant/site-scoped notification history route documented in docs/alerts/incident-routing.md. Inspect status, attempt count, replay count, and timestamps; do not request or copy raw provider exception text, recipient details, tokens, or health payloads. Confirm whether an external provider is actually configured. The current deployment has no external notification provider; the bundled fake adapter is a deterministic software fixture, not a real message channel.

## Safe action

Do not close the incident, clear the local warning, or tell a worker that a responder was notified because an adapter accepted a request. Do not replay a pending item or create a new notification ID to bypass idempotency. Preserve the original outbox item and incident audit history. The local helmet warning path remains independent of remote notification delivery.

## Recovery

For the current offline demo, use the fake adapter only to verify the software state transition. For a configured deployment, an operator with exact tenant/site scope may replay a dead-letter item using the documented versioned replay endpoint, a bounded reason_code, and an Idempotency-Key. Replay is finite, audited, and permitted only for dead-letter items. Do not claim provider delivery until the provider outcome says delivered; human acknowledgement remains a separate explicit action.

## Validation

Verify the notification intent still references the original incident, retry/replay counters are bounded, the audit entry is append-only, and responder access remains scoped to the assigned subject. Run:

    python -m unittest discover -s tests -p test_central_alert_outbox.py -v

Confirm the incident remains visible and the local warning state is unaffected by remote notification failure. No SMS, email, push, voice, or emergency dispatch is claimed without a configured and independently verified provider.
