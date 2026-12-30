# MQTT broker outage

**Scope:** the optional local MQTT 5.0 integration broker in the test harness. The current production Compose topology has no MQTT broker; Mosquitto is test-only, has persistence disabled, and is not a production dependency.

## Detection

The local integration harness reports the mosquitto service unhealthy, MQTT connect/publish tests time out, or the test broker exits. Do not interpret this as a production service outage: no production broker is deployed by the current product topology.

## Triage

From the repository root, inspect only the isolated test project:

    docker compose --project-name helmet-integration-manual --file tests/integration/compose.yaml ps mosquitto
    docker compose --project-name helmet-integration-manual --file tests/integration/compose.yaml logs --tail=100 mosquitto

Check the pinned image and configuration in tests/integration/compose.yaml and tests/integration/mosquitto.conf. Confirm the test project name so another developer's containers are not inspected or changed.

## Safe action

Do not change production Gateway/Central settings, create a broker account, publish a host port, enable persistence, or delete volumes. Do not treat MQTT PUBACK as the application's durable-commit acknowledgement. If the test broker is unavailable, mark the MQTT integration test as not run and continue independent unit/contract checks.

## Recovery

Recreate only the local test service using the pinned Compose definition:

    docker compose --project-name helmet-integration-manual --file tests/integration/compose.yaml up -d --wait mosquitto

If the pinned image cannot be obtained, stop and record the missing image/runtime prerequisite; do not silently substitute a different broker version.

## Validation

Run the repository-owned integration test:

    python -m unittest discover -s tests -p test_local_service_integration.py -v

Confirm the broker health check passes and the test completes its connect, publish, acknowledgement, replay, and disconnect assertions. Clean up only the named test project after collecting non-sensitive logs:

    docker compose --project-name helmet-integration-manual --file tests/integration/compose.yaml down -v --remove-orphans

This runbook establishes local integration behavior only. It does not create or validate a production MQTT deployment.
