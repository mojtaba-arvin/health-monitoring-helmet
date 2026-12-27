# Versioned consent framework

## Status and authority

This package implements a local software contract and fail-closed authorization helper. It is not a legal consent instrument, a DPIA, a lawful-basis determination, an ethics approval, or permission to collect or process human data. M5 ethics, privacy/legal, data-rights, controller and retention approvals remain NOT_GRANTED unless independently evidenced by the deployment controller.

## Record contract

Schema version 1 records only:

- an opaque generated consent ID and random pseudonymous subject reference;
- a versioned policy and consent-text identifier;
- one allow-listed purpose;
- explicit opaque scope references and allow-listed recipients;
- effective and expiry timestamps; and
- a revocation timestamp in the effective view.

Subject references are random values generated independently of names, email addresses, phone numbers, employee IDs, or health measurements. The identity mapping, if any is later required, must remain in a separately controlled system. Unknown fields, direct identifiers, unknown purposes/recipients, duplicate scopes, non-finite times, and invalid effective/expiry ordering fail closed.

## Ledger and revocation

Consent records and grant/revocation receipts are append-only SQLite rows. Database triggers reject update and delete operations. Revocation appends a receipt instead of rewriting the original record; authorization checks consult the revocation event before every decision. The optional revocation callback is the integration point for cancelling queued work. Audit receipts contain only the consent ID, pseudonymous subject reference, purpose, a SHA-256 scope digest, recipient count, event type and timestamp. They never accept or store raw health payloads.

## Transmission policy

The default policy is alert-only:

- operational_alert and operational_metadata may be sent only to an allow-listed internal recipient as minimized metadata.
- optional_diagnostics, raw_sensor_payload, human_health_measurement, and research_human_data are denied while alert-only mode is active.
- Turning alert-only mode off is insufficient. Human-data transmission additionally requires explicit configuration and all independent approvals: ethics, privacy/legal, data rights, controller, and retention policy.
- A matching active consent record must cover the exact pseudonymous subject, purpose, scope, recipient, and time window. Expired, revoked, mismatched, or absent consent is denied.

The existing Gateway ingest API remains restricted to synthetic non-human operational fixtures. GatewayService invokes the enforcer before accepting any event marked as human data; even a consent record cannot turn this operational endpoint into a human-health-data ingestion path. A future human-data adapter must be separately reviewed and must call the same authorization boundary before transmission.

## Evidence boundary

Unit tests prove schema validation, append-only receipt behavior, revocation denial, alert-only enforcement and default-deny approval behavior using synthetic fixtures. They do not prove legal compliance, physical erasure, participant consent, ethics approval, clinical validity, or permission to enable human-data processing.
