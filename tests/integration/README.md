# Local container integration harness

This is a bounded, local-only Docker Compose harness for integration tests. Every test project gets a unique Compose project name. Services have no published host ports and use an internal-only network. Cleanup removes containers, networks, and anonymous volumes. No hospital, cloud, broker-provider, or other external service account is required.

## Pinned service manifest

- PostgreSQL 17.12: postgres:17.12-trixie; PostgreSQL frontend/backend wire protocol 3.0; PostgreSQL License.
- Eclipse Mosquitto 2.1.4: eclipse-mosquitto:2.1.4-alpine; MQTT 5.0; EPL-2.0 / EDL-1.0.
- Valkey 9.2.2: valkey/valkey:9.2.2-alpine3.25; Redis-compatible RESP3; BSD-3-Clause. This service is optional under the Compose profile named cache and is used only by the test adapter.

Exact sources, protocol revisions, licenses, and license references are recorded in container-manifest.json. No runtime Redis or Valkey dependency is added.

## Run

From the repository root:

    python -m unittest discover -s tests -p test_local_service_integration.py -v

For manual inspection, start the required services with a unique project name:

    docker compose --project-name helmet-integration-manual --file tests/integration/compose.yaml up -d --wait postgres mosquitto

Start the optional Redis-protocol cache only when needed:

    docker compose --project-name helmet-integration-manual --file tests/integration/compose.yaml --profile cache up -d --wait cache

Remove all test state:

    docker compose --project-name helmet-integration-manual --file tests/integration/compose.yaml down -v --remove-orphans

The tests use PostgreSQL's local test-only account, MQTT 5.0 clients, and a test-only Redis-protocol CLI adapter backed by Valkey. They do not publish ports, persist state between runs, or alter application runtime dependencies.
