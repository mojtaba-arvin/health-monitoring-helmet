# Database failure

## Detection

Indicators include SQLite corruption/integrity errors, inability to open the database, failed WAL/checkpoint operations, a transaction abort, or a service health failure attributable to storage. Preserve the original error code and affected database path.

## Triage

Identify whether the failure is on Gateway or Central. Check service status and recent logs:

    docker compose ps
    docker compose logs --tail=100 helmet

For the direct Docker installation, run the read-only volume diagnostic:

    docker exec health-monitoring-helmet python /app/container/volume.py diagnose

Do not infer database health from process liveness. Check whether the last acknowledged event reached the durable-commit boundary and whether the corresponding record is readable.

## Safe action

Do not remove the database, WAL/SHM files, audit rows, tombstones, or outbox entries. Do not run schema repair against the only copy. Do not copy a live SQLite file with cp; use the online-backup implementation. Keep the affected service stopped before replacing its database.

## Recovery

Use the approved encrypted snapshot and recovery ledger procedure in the disaster-recovery guide. Select the newest compatible snapshot/ledger pair; if no safe pair exists, keep the service stopped and preserve the original volume. Restore only with the service stopped, then allow the application's documented schema migration to run. Do not generate a new Central identity bundle as a side effect of database restore.

## Validation

Verify database integrity and schema, then restart the affected service. Confirm the health endpoint, durable event read-back, tenant/site scope, tombstone state, and pending outbox state. For Central, the certificate revision and registered identity must still match the separately provisioned certificate. Run focused storage/recovery tests before declaring software recovery complete.

Related executable evidence: tests/test_chaos_recovery.py::test_disk_and_database_faults_fail_closed_and_recover and the backup/restore tests referenced by docs/operations/disaster-recovery.md.
