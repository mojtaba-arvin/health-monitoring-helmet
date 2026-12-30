# Incident runbook index

These procedures are repository-owned software operations guidance. They do not claim a staffed on-call service, an external provider contract, a production MQTT broker, or a guaranteed emergency-notification path.

| Scenario | Runbook | Primary evidence |
|---|---|---|
| MQTT broker outage | [MQTT broker](mqtt-broker.md) | [Local integration harness](../../../tests/integration/README.md) |
| Disk saturation | [Disk saturation](disk-saturation.md) | [Disaster recovery](../disaster-recovery.md) |
| Database failure | [Database failure](database-failure.md) | [Disaster recovery](../disaster-recovery.md) |
| Certificate loss or revocation | [Certificate loss](certificate-loss.md) | [Central service](../../deployment/central-service.md) |
| Gateway/Central partition | [Gateway/Central partition](gateway-central-partition.md) | [Chaos recovery](../chaos-recovery.md) |
| Notification failure | [Notification failure](notification-failure.md) | [Incident routing](../../alerts/incident-routing.md) |

## Incident handling rules

1. Preserve the affected service, persistent volume, event identity, and audit history. Do not delete queues, databases, volumes, certificates, or logs to make an alert disappear.
2. Keep local device warnings independent from remote delivery. A notification adapter receipt is not a responder acknowledgement.
3. Do not retry non-idempotent actions with a new identity. Follow the relevant replay and revision checks.
4. Record timestamps, service/build identity, exact error codes, affected tenant/site scope, and actions taken. Never paste tokens, private keys, raw health payloads, or provider exception text into tickets.
5. If the runbook's prerequisite is absent, mark the operation unavailable and continue safe diagnosis. Do not invent a provider, broker, staffed support path, or production topology.

Use the [blameless postmortem template](../postmortem-template.md) after service is stable.
