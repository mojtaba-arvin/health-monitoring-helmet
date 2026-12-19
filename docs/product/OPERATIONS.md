# Local product operations

This guide applies to the Docker Compose deployment in the repository. The default installation binds the Dashboard to loopback and stores mutable state in the named `helmet-data` volume.

## Diagnostics

Run the offline local diagnostics command:

```sh
docker exec health-monitoring-helmet python /app/container/volume.py diagnose
```

It reports the runtime UID, native resolver availability, writable volume state, SQLite integrity results, local HTTP health, and free volume space. A healthy result does not establish hardware or physical acceptance.

## Logs

```sh
docker compose logs --tail=200 -f helmet
```

The container handles SIGTERM and exits cleanly. The image smoke test checks the container exit status after a bounded Docker stop before restarting it and checking persisted replay state.

## Backup

Create a consistent SQLite snapshot and archive:

```sh
docker exec health-monitoring-helmet python /app/container/volume.py backup
docker cp health-monitoring-helmet:/data/backups ./helmet-backups
```

The archive contains SQLite snapshots, imported trace packages, demo seed markers and the first-run credentials file. Generated secrets and TLS private keys are deliberately excluded. The archive is created with mode 0600 and contains operator/responder tokens in the credentials file; treat every exported archive as a secret. The manifest contains SHA-256 file digests and each included database's `PRAGMA user_version`.

## Restore

Restore must run in a one-off container while the service is stopped. For the Compose deployment:

```sh
docker exec health-monitoring-helmet mkdir -p /data/backups
docker cp ./helmet-backup.tar.gz health-monitoring-helmet:/data/backups/restore.tar.gz
docker compose stop helmet
docker compose run --rm --no-deps --network none --entrypoint python helmet /app/container/volume.py restore /data/backups/restore.tar.gz
docker compose start helmet
```

Replace the archive name with the exact file inside `/data/backups`. Restore verifies archive paths, rejects links and special files, verifies the complete file inventory and SHA-256 digests, runs SQLite integrity checks, validates database schema versions, and preflights supported migrations on staged copies before touching live files. An unsupported legacy schema or failed migration leaves live data unchanged. A backup with a schema version newer than the running image supports is rejected to prevent a silent downgrade. Older schemas are accepted only when the running application's normal startup migration path supports them.

Restore preserves the existing generated secrets and TLS identity in the original `/data` volume and restores the first-run credentials file from the archive. A backup containing central state or first-run credentials cannot be restored into a new volume without the original identity bundle; the command refuses that operation. After restore, the existing local tokens remain valid.

## Update and rollback

Update to the current Compose image:

```sh
docker compose pull
docker compose up -d
```

Keep the named data volume. Prefer an immutable version tag or digest for reproducibility. Before rolling back an image, create and export a backup. If the current database schema is newer than the older image supports, restore will refuse that backup; do not bypass the guard or manually edit `PRAGMA user_version`. Use a compatible forward release or a backup made before the schema upgrade.

## Reset and uninstall

Reset is destructive. Export a backup first. Then stop the stack, identify the exact volume created by this Compose project, inspect it, and remove only that volume:

```sh
docker compose down
docker volume ls
docker volume inspect EXACT_COMPOSE_VOLUME_NAME
docker volume rm EXACT_COMPOSE_VOLUME_NAME
docker compose up -d
```

Never use a wildcard or `docker compose down -v` as a casual troubleshooting step. Uninstall without deleting local data is simply:

```sh
docker compose down
```

## Boundaries

- Diagnostics, backup integrity, restart recovery and local operations are software checks only.
- A successful restore or container health check does not establish physical hardware support, HIL, physiological accuracy, clinical effectiveness, or safety certification.
- Reset deletes local data; there is no remote reset endpoint and no automatic data upload.