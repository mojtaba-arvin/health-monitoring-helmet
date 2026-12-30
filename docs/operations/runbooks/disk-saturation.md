# Disk saturation

## Detection

Treat SQLite write failures, a read-only filesystem, a full Docker volume, or a backup destination reaching capacity as a storage incident. A write failure must remain visible; never convert it into an accepted event or notification.

## Triage

Record the service container, volume mount, filesystem, timestamp, and exact error code. Use read-only host inspection:

    df -h
    docker system df
    docker compose ps
    docker compose logs --tail=100 helmet

For the direct Docker installation, inspect the application volume without modifying it:

    docker exec health-monitoring-helmet python /app/container/volume.py diagnose

Check the configured off-host backup mount and freshness using the existing disaster-recovery health command on its configured host. Do not assume Docker's writable layer and the named data volume are the same filesystem.

## Safe action

Do not run docker system prune --volumes, docker compose down -v, rm against database/WAL files, or delete outbox/audit rows. Do not copy a live SQLite database with cp. Preserve the original volume and failed database for diagnosis. If the service is still accepting work, follow the deployment's approved traffic-control procedure; this repository does not define a universal production traffic switch.

## Recovery

Restore capacity through the host's approved storage procedure without deleting application state. When a database or volume restore is required, use the encrypted snapshot and recovery-ledger workflow in the disaster-recovery guide. Stop the affected service before a destructive restore, and verify that the selected snapshot and newest valid ledger are compatible. Restart only after the storage mount is writable and the restore command has completed successfully.

## Validation

Confirm filesystem headroom and volume attachment, then run:

    docker compose ps
    docker compose logs --tail=100 helmet
    curl -fsS http://127.0.0.1:8765/healthz

For direct Docker, repeat the volume diagnostic command. Validate database integrity, expected schema, outbox state, and committed event read-back before resuming normal operation. A healthy HTTP endpoint alone is not proof that all persisted records are recoverable.
