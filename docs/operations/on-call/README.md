# On-call operating model

> **Template only — not a staffed service.** This document defines role responsibilities and a handoff process. It does not assert that a person is assigned, that a 24/7 rota is staffed, or that an external paging provider is configured. Do not publish a live rota until the required owner attestation confirms the staffing and contact-maintenance arrangements.

## Scope and operating boundary

The current incident lifecycle is a software capability. Its authenticated application roles are `operator` and `responder`; duty roles below are operational responsibilities, not additional application permissions. See [incident routing and lifecycle](../../alerts/incident-routing.md) for the API contract.

The current deployment has no external paging provider. A notification adapter receipt is not a human acknowledgement, responder acceptance, or proof that an emergency service was contacted. Local device warnings remain independent of remote delivery.

## Critical service responsibilities

The role names are responsibility labels, not personal contacts or claims that the roles are currently staffed.

| Critical service | Duty role | Application role mapping | Runbook | Primary evidence |
|---|---|---|---|---|
| Gateway and event delivery | `gateway_service_owner` | operator | [Gateway/Central partition](../runbooks/gateway-central-partition.md) | Accepted/rejected event counts, delivery lag, retry and dead-letter state |
| Central incident lifecycle | `central_service_owner` | operator | [Database failure](../runbooks/database-failure.md), [Gateway/Central partition](../runbooks/gateway-central-partition.md) | Incident API availability, database write failures, transaction conflicts |
| Telemetry ingest | `telemetry_operations_responder` | responder | [MQTT broker](../runbooks/mqtt-broker.md) | Event age, ingest rejection counts, local integration-harness results |
| Alerting and notification outbox | `incident_commander` | operator for escalation; responder for assigned work | [Notification failure](../runbooks/notification-failure.md) | Pending outbox count, delivery failures, responder acknowledgement state |
| Storage and data retention | `data_storage_owner` | operator | [Disk saturation](../runbooks/disk-saturation.md), [Database failure](../runbooks/database-failure.md) | Free disk, database write/read failures, backup verification |
| Deployment / PKI | `platform_pki_owner` | operator | [Certificate loss](../runbooks/certificate-loss.md) | Certificate expiry, TLS handshake failures, deployment readiness |

The incident commander coordinates the response; the relevant service owner remains accountable for technical diagnosis and recovery. The operations coordinator maintains the approved private contact directory and reviews role-to-service mappings. Names, email addresses, phone numbers, bearer tokens, and private contact data must not be committed to this repository.

## Incident commander responsibilities

1. Confirm the affected service, tenant/site scope, software version, source SHA, and evidence references.
2. Set an operational severity using the matrix below; do not infer a medical diagnosis or physical safety outcome from software telemetry.
3. Assign a service-owner role and, where the incident lifecycle requires it, a provisioned responder.
4. Maintain the UTC timeline, decisions, open actions, related incidents, and explicit unknowns.
5. Keep local warnings and durable incident records independent of remote notification delivery.
6. Require a versioned handoff with an explicit recipient and reason; confirm the next responder accepts the handoff.
7. Close only after recovery validation and evidence references are recorded.

## Severity and escalation

These are proposed operational classifications; they are not a safety certification and are not an SLA. Response-time objectives remain unset until a measurement-backed ADR and an accountable owner ratify them.

| Severity | Software-operational trigger | Escalation path | Runbook |
|---|---|---|---|
| SEV-1 | Core local ingest or critical-alert path unavailable; broad service outage; suspected data-integrity or security incident | Incident commander coordinates immediately with the affected service owner and operations responder; preserve local warning and evidence paths | [Gateway/Central partition](../runbooks/gateway-central-partition.md), [Database failure](../runbooks/database-failure.md), [Notification failure](../runbooks/notification-failure.md) |
| SEV-2 | One critical service materially degraded, or notification delivery delayed while the local incident record remains available | Affected service owner and incident commander coordinate diagnosis; assign a responder when a human action is required | [Notification failure](../runbooks/notification-failure.md), [Certificate loss](../runbooks/certificate-loss.md), [Disk saturation](../runbooks/disk-saturation.md) |
| SEV-3 | Bounded degradation with a safe workaround and no evidence of broad impact | Service owner records a corrective action and reviews it at the next operational review; escalate if impact expands | [MQTT broker](../runbooks/mqtt-broker.md), [Disk saturation](../runbooks/disk-saturation.md) |
| SEV-4 | Informational, cosmetic, or maintenance work without material service degradation | Add to the service backlog with an owner role and verification condition | Relevant runbook from the [runbook index](../runbooks/README.md) |

The software `escalate_due()` operation can move an unacknowledged incident to an escalated state and enqueue an in-app notification. It does not contact a pager, establish that a person is available, or guarantee a response. Operator acknowledgement, responder receipt acknowledgement, responder acceptance, and provider delivery are distinct states.

## Shift handoff

1. Read the current incident version and confirm the authenticated tenant/site scope.
2. Record the current and next duty roles, severity, incident state, acknowledgement time, handoff time, and reason.
3. Preserve every open action and related open incident in the handoff record; do not silently drop or reassign work.
4. Use the versioned `handoff` transition with an explicitly provisioned responder in the same tenant/site. Reuse the same idempotency key and payload when replaying a lost response.
5. Confirm the recipient accepts the handoff. The former responder must not retain access after the assignment changes.
6. Dispatch only through the configured local adapter and verify its recorded result separately from human acknowledgement.

The [handoff JSON Schema](../../../schemas/operations/handoff.schema.json) and [synthetic handoff example](handoff-template.json) define the record shape. The incident API's authorization, version, idempotency, and handoff behavior is documented in [incident routing](../../alerts/incident-routing.md).

## Rotation template and coverage checks

[rotation-template.json](rotation-template.json) demonstrates a continuous 24-hour *schedule shape* divided into three windows. Every slot is deliberately `unassigned`; the template is not a roster and must not be represented as staffed coverage. The associated test checks continuous coverage, non-overlap, unique slots, distinct primary/secondary roles, and the handoff window.

Before any live rota is published, an accountable owner must attest the named role holders, private contact directory, time zone, shift coverage, conflict checks, escalation route, and operational acknowledgement objectives. The repository must continue to contain role names only.

## Contact maintenance

The `operations_coordinator` role owns maintenance of the approved private contact directory and the review cadence for service-to-role mappings. The directory itself belongs in the organization's approved access-controlled system, not in GitHub. Missing or stale contact data must be reported as unavailable; do not invent a contact or assume a role is staffed.

## Local drill

Run the repository test suite with:

```sh
python -m unittest discover -s tests -p 'test_oncall_docs.py'
```

The drill creates a synthetic Gateway event, escalates and assigns the resulting local incident, performs a versioned responder handoff, and confirms acceptance by the next provisioned responder. It uses the repository's `SimulatedHelmetScenario` and `FakeNotificationAdapter`; it does not require hardware, real health data, a production service, or an external paging provider.
