# Worker API v1

The Worker API is a narrow, bearer-token API for the assigned worker in the current single-device Worker app. It is not an operator console, responder console, clinical interface, dispatch channel, or notification provider.

## Authentication and provisioning

1. An administrator provisions the worker through the existing Gateway identity administration API. The identity has role `worker`, exactly one `site_id`, exactly one `device_id`, and only the four purposes below. Public/self-service registration is not supported.
2. The worker authenticates through Gateway `POST /v1/sessions` and receives a short-lived bearer access token. The same Gateway identity/session store is used by Central through the shared `GATEWAY_DB_PATH`; Central does not create a second credential store.
3. Send the token as `Authorization: Bearer <access_token>`. Central validates expiry, revocation, role, purpose, tenant, site, and device on every request.
4. The client must not submit a tenant, site, or device identifier to select a resource. Central derives the assignment from the authenticated identity. A disabled, expired, or revoked session is denied.

Worker purposes:

| Purpose | Permitted operation |
|---|---|
| `view_assigned_device_status` | Read the assigned device's operational-only status and alerts |
| `acknowledge_local_status` | Record a worker-local acknowledgement for an assigned alert |
| `request_support` | Create and read the authenticated worker's support requests |
| `manage_own_privacy_preferences` | Read or change only the authenticated worker's privacy preferences |

Worker tokens cannot access operator fleet routes, responder rosters, responder assignment, incident transitions, dispatch, or incident closeout.

## Routes

All routes are versioned under `/v1/worker`.

### GET /v1/worker/me

Returns the authenticated worker's minimal profile.

```json
{
  "worker_id": "worker-01",
  "role": "worker",
  "assigned_device_count": 1
}
```

The response intentionally omits site and device identifiers.

### GET /v1/worker/device

Returns a safe operational projection for the server-derived assigned device.

```json
{
  "device_id": "device-01",
  "device_label": "Assigned helmet",
  "state": "unavailable",
  "detail": "No recent operational status is available.",
  "source_label": "Synthetic operational status"
}
```

`device_id` is the pseudonymous identifier of the one device assigned to this authenticated worker. It is returned only from this worker-scoped route so the app can compare a discovered BLE identity with the server-derived assignment; it is not returned by `/v1/worker/me`. The projection never returns tenant/site IDs, raw telemetry, physiological values, or location. `state` is one of `ready`, `degraded`, or `unavailable`. A device with no recent event is `unavailable`; stale or non-current operational state is `degraded`.

### GET /api/v1/worker/alerts

Returns a bounded page of non-resolved, non-false-alarm incidents for the assigned
device. New clients should pass `limit` (1–200) and, after the first page, the
opaque `cursor` returned by the previous response.

```json
{
  "alerts": [
    {
      "id": "opaque-alert-id",
      "title": "connectivity_failure",
      "detail": "Severity P1; current state open.",
      "severity": "P1",
      "state": "open",
      "created_at": 1797900000.0,
      "source_label": "Assigned device",
      "acknowledged": false
    }
  ],
  "next_cursor": "opaque-continuation-token-or-null"
}
```

The cursor is bound to the authenticated worker assignment and a high-water
snapshot. Alerts inserted after the first page are not mixed into the current
traversal. Treat the cursor as opaque; do not construct or decode it. The
deprecated `/v1/worker/alerts` compatibility path retains the legacy list
response and its 100-alert bound.

The response omits free-form incident reasons, location, raw sensor data, and responder identity.

### POST /v1/worker/alerts/{alert_id}/acknowledgements

Records an idempotent local acknowledgement for the authenticated worker. The request body may be empty or `{}`.

```json
{
  "acknowledged": true,
  "already_acknowledged": false,
  "responder_incident_state_changed": false
}
```

This action does not acknowledge on behalf of a responder, assign a responder, resolve an incident, or change mission state.

### POST /v1/worker/support-requests

Requires an `Idempotency-Key` header containing 8–128 safe characters. The only accepted body is:

```json
{"source":"worker-app"}
```

A newly accepted request returns:

```json
{
  "request_id": "opaque-request-id",
  "status": "accepted",
  "delivered": false,
  "idempotent_replay": false,
  "message": "Request accepted locally; no responder notification is configured."
}
```

The idempotency key is hashed before persistence and scoped to the tenant and worker. Repeating the same key returns the original request. A key is never treated as proof of delivery.

### GET /v1/worker/support-requests/{request_id}

Returns only a support request owned by the authenticated worker.

Possible states are:

- `accepted`: Central durably recorded the request; delivery is not confirmed.
- `queued`: a configured adapter accepted it for delivery; delivery is not yet confirmed.
- `delivered`: a configured adapter recorded delivery.
- `acknowledged`: the recipient explicitly acknowledged receipt.
- `failed`: delivery failed with a bounded failure code.

The current deployment has no external notification provider, so new requests remain `accepted` and `delivered` remains false. No responder notification is claimed.

### GET /v1/worker/privacy-preferences

Returns the authenticated worker's preferences. The default is private:

```json
{"share_optional_diagnostics":false}
```

### PUT /v1/worker/privacy-preferences

Accepts exactly one boolean field:

```json
{"share_optional_diagnostics":true}
```

The preference is stored against the authenticated worker ID. Another worker cannot read or change it. `POST` is temporarily accepted as a compatibility alias for existing Worker app clients; new clients should use `PUT`. This legacy preference is not a versioned consent receipt and never authorizes transmission; the alert-only policy still blocks optional diagnostics.

## Errors

| HTTP status | Meaning |
|---|---|
| `400` | Invalid JSON, unsupported fields, invalid identifier, or missing idempotency key |
| `401` | Missing, invalid, expired, or revoked bearer session |
| `403` | Worker role, purpose, tenant, site, or device scope denied |
| `404` | Unknown route or resource outside the worker's scope |
| `409` | Idempotency conflict or invalid support-request state transition |
| `413` | Request body exceeds the configured Central body limit |
| `503` | Gateway identity store or worker identity service is unavailable |

## Privacy, audit, and transport

- Use HTTPS with normal certificate validation. Do not disable TLS verification in the mobile client.
- Browser origins, if any, must be explicitly allow-listed by Central. The API uses bearer authorization and does not use cookie sessions.
- Gateway records authentication/session lifecycle in its security audit. Central records ordinary worker actions in its bounded-retention `worker_audit` table in the same transaction as the action.
- Worker privacy and data-rights events use the separate `worker_privacy_audit` table and the ConsentRegistry audit ledger. These privacy audit records contain only a random `subject_ref`, purpose, resource ID, outcome, timestamp, and retention metadata; they do not contain worker, tenant, site, or device identifiers or free-form payloads.
- Do not log bearer tokens, passwords, raw support payloads, health measurements, or sensor readings.
- Support requests contain no free-form message or personal data. Their status is truthful: no delivery or acknowledgement is implied by local acceptance.
- Worker device responses expose operational state only. Adding health measurements, location, or raw telemetry requires a separate privacy and purpose review.
- Worker alert acknowledgement is separate from the responder incident state machine.


## Worker privacy summary and data rights

The canonical routes below use `/api/v1`. The legacy `/v1` prefix remains a compatibility alias. All routes require a Worker bearer session and derive scope from the authenticated identity; clients cannot supply or widen tenant, site, device, or worker identifiers.

### GET /api/v1/worker/privacy-summary

Returns the authenticated worker's role, one-site/one-device scope, incident visibility, configured data recipients, and current privacy policy state. The response intentionally omits direct identifiers. The current deployment reports Gateway and Central as the only operational-data recipients, no external recipients, assigned-device alerts only, no responder incident queue or incident transitions, `alert_only_mode=true`, and `human_data_enabled=false`.

The `optional_diagnostics_consent_status` is one of `not_recorded`, `active`, `revoked`, `expired`, or `inactive_policy`. A status of `active` describes the receipt only; it does not mean transmission is allowed.

### GET /api/v1/worker/privacy-consents

Returns the worker's own versioned consent receipts. Responses contain consent ID, purpose, policy/text versions, scope, recipients, effective/expiry/revocation timestamps, and status. They never return the pseudonymous subject reference.

### POST /api/v1/worker/privacy-consents

Accepts exactly one purpose:

```json
{"purpose":"optional_diagnostics"}
```

The server fixes the scope to `assigned_device_optional_diagnostics`, the recipient to `central`, and the consent text version to `worker-privacy-v1`. Receipts expire after 30 days and can be revoked. Repeated grants return the existing active receipt rather than creating duplicates.

**A consent receipt is not a transmission switch or a legal authorization.** The current alert-only policy continues to block optional diagnostics, and human data remains disabled. The Gateway ingest boundary continues to reject human-data events. No optional diagnostics or human-health data is transmitted by this API.

### POST /api/v1/worker/privacy-consents/{consent_id}/revocation

Accepts an empty JSON object and revokes only a receipt owned by the authenticated worker:

```json
{}
```

### POST /api/v1/worker/data-rights/erasure-requests

Accepts an empty JSON object and requires an `Idempotency-Key` header containing 8-128 safe characters. The request is limited to the worker's authenticated assigned-device operational-data scope. A new request returns `201`; an idempotent replay returns `200`.

The response status is `pending_review`. Submission does not delete data and does not claim completion. A privacy operator must review the request and perform any permitted deletion through the existing privacy-operator authorization and data-lifecycle operations. Worker identities receive `request_data_erasure`, not `delete_operational_metadata`.

### GET /api/v1/worker/data-rights/erasure-requests/{request_id}

Returns only the authenticated worker's own request. Cross-worker or cross-assignment reads are denied. The response contains the request ID, pending-review status, creation time, and an explicit statement that no data has been deleted; it omits direct identity and assignment identifiers.
