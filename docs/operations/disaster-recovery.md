# Disaster recovery and off-host backup operations

**Status:** Implemented in software; host installation and representative restore measurement remain deployment tasks.  
**Decision:** [ADR-0036](../adr/0036-encrypted-offhost-disaster-recovery.md)  
**Tracking:** [Issue #977](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/977)

## 1. Recovery inventory

| Component | Current persistence | Recovery treatment |
|---|---|---|
| Gateway event store and outbox | `/data/gateway.sqlite3` | Included in the Gateway volume snapshot; latest Gateway deletion/replay ledger is merged after restore |
| Profile registry | `/data/profiles.sqlite3` | Included in the Gateway volume snapshot |
| Device registry | `/data/devices.sqlite3` | Included in the Gateway volume snapshot |
| Central service | `CENTRAL_DB_PATH` (default `/data/central.sqlite3`) | Backed up independently on the Central host; its tombstone and event-retention ledger is exported separately |
| Gateway/Central identity material | `/data/secrets` or the Central deployment's separately provisioned identity volume | Not included in database archives; preserve and provision separately |
| Trace-import and demo seed markers | Gateway data volume, when present | Included by the existing volume archive allow-list |
| PostgreSQL | Integration test service only | No production backup contract; ephemeral test data |
| Mosquitto | Integration test service only; `persistence false` | No production broker state to back up |
| Valkey | Integration test service only; RDB snapshots and AOF disabled | No production cache persistence to back up |
| Production MQTT broker | None in the current production compose topology | Not applicable; a future broker requires a new inventory, adapter, restore drill, and ADR |

The Gateway volume archive is created by the existing SQLite online-backup implementation in `container/volume.py`. The Central host uses the corresponding read-only-source online backup helper in `central/store.py`. Do not copy a live SQLite database file with `cp` as a substitute: WAL state may not be represented by the main database file alone.

## 2. Security and deployment prerequisites

The host-side scheduler is Linux-specific and expects:

- Docker Engine and the Docker CLI, with a named service container whose image contains `tools/dr/worker.py`.
- Python 3.11 or newer, `age`, and systemd.
- A real tmpfs staging root, normally `/run/helmet-dr`.
- An operator-provided mounted off-host destination, normally `/mnt/helmet-backups`. The CLI checks that this path is a mount point; the operator remains responsible for ensuring that it is genuinely off-host and available during recovery.
- An age public recipient for encryption. The private identity must be held separately from the backup destination, with mode `0600` or stricter. It is not stored in Git, the data volume, the backup archive, or the public manifest.
- The service's identity/certificate bundle provisioned separately. Restoring a database must not generate a new Central mTLS identity or overwrite the existing identity bundle.

Backups may contain sensitive operational and worker telemetry in a real deployment. Treat the encrypted artifacts and recovery ledgers as sensitive. The public sidecar manifests contain artifact hashes, sizes, timestamps, role, and candidate objectives; the database payload and identifiers remain inside the age-encrypted archive.

The Gateway identity bundle includes the CA certificate and private key, server/client certificates and keys, and operator/responder tokens. The Gateway volume restore refuses to proceed if any required original identity file is missing. For a Central-only restore, the database file is replaced without modifying the separately provisioned identity files; preserve those files and verify them before starting Central.

The tool does not create cloud accounts, remote mounts, private GitHub repositories, or backup credentials. It does not publish backups as GitHub Releases. Plaintext snapshot/decryption/restore staging is restricted to tmpfs and is removed when each command exits.

## 3. Install on each service host

Install the repository at `/opt/health-monitoring-helmet` or adjust the paths in the systemd units. Build and deploy the current service image first:

- Gateway image: the repository root Dockerfile includes `tools/dr` and `container/volume.py`.
- Central image: `central/Dockerfile` now includes `tools/dr`; it retains the Central and Gateway modules required by the worker.

Install the host dependencies using the distribution's approved package sources. Verify that `docker`, `python3`, and `age` are on PATH.

Mount the off-host backup filesystem at `/mnt/helmet-backups`. The path must be the mount point itself, not merely a subdirectory below a mount. Confirm that it is available after reboot and that the host can write to it.

Generate or provision an age identity on a restricted recovery runner. For a new identity:

```sh
sudo install -d -m 0700 /etc/helmet
sudo age-keygen -o /etc/helmet/dr.agekey
sudo chmod 0600 /etc/helmet/dr.agekey
sudo age-keygen -y /etc/helmet/dr.agekey
```

Copy only the public recipient (the `age1...` value) into the backup host configuration. Keep the private identity outside the backup filesystem and repository. The daily verification runner needs access to the private identity; if it is separate from the service host, install the same service image locally, create a stopped image-holder container for the worker, and use `dr-verify.env.example` as `/etc/helmet/dr-verify.env`. The verification unit reads this separate file. The verification worker does not mount or read the live data volume and uses scratch-only placeholder identity files.

Create the configuration:

```sh
sudo install -d -m 0700 /etc/helmet
sudo install -m 0600 tools/dr/systemd/dr.env.example /etc/helmet/dr.env
# On the separate verification runner:
sudo install -m 0600 tools/dr/systemd/dr-verify.env.example /etc/helmet/dr-verify.env
sudoedit /etc/helmet/dr.env
# On the separate verification runner:
sudoedit /etc/helmet/dr-verify.env
```

Set the role and container name for the host:

- Gateway host: `HELMET_DR_ROLE=gateway`, `HELMET_DR_CONTAINER_NAME` set to the running Gateway service container.
- Central host: `HELMET_DR_ROLE=central`, `HELMET_DR_CONTAINER_NAME` set to the Central service container.

Set `HELMET_DR_AGE_RECIPIENT` to the public recipient, `HELMET_DR_DESTINATION=/mnt/helmet-backups`, and `HELMET_DR_AGE_IDENTITY` to the restricted private identity path on the verification/recovery runner. The backup and ledger commands use only the public recipient; verify and restore require the private identity. Set `HELMET_DR_DATA_DIR` to the data mount path inside the service container and `HELMET_DR_CENTRAL_DB_PATH` to the exact `CENTRAL_DB_PATH` used by Central. The CLI passes only these explicit paths to the one-off worker; it does not inherit the service container's arbitrary environment or secrets. A manual restore runs on the host that owns the stopped service container and its Docker volume; if the private identity is held only on a separate verification runner, transfer it to that service host through an approved secure mechanism for the restore, then remove it.

For a separate verification runner, create a stopped container from the same service image (for example, `docker create --name helmet-dr-worker <the-deployed-image>`) and set `HELMET_DR_CONTAINER_NAME=helmet-dr-worker` in the verification runner's environment. The verify worker does not attach that container's volumes. It only uses the image to run the scratch restore. Keep the actual service container name in the backup/ledger host configuration.

Copy and enable the units:

```sh
sudo cp tools/dr/systemd/helmet-dr-*.service /etc/systemd/system/
sudo cp tools/dr/systemd/helmet-dr-*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now helmet-dr-backup.timer helmet-dr-ledger.timer helmet-dr-health.timer
```

Enable the daily verify timer on the runner that has the age identity and worker image:

```sh
sudo systemctl enable --now helmet-dr-verify.timer
```

The sample units assume `/opt/health-monitoring-helmet`, `/mnt/helmet-backups`, and `/run/helmet-dr`. Adjust `ExecStart`, `ReadWritePaths`, `RequiresMountsFor`, and `ConditionPathIsMountPoint` together if the installation uses different paths. The services run as root only for Docker socket access and tmpfs staging ownership; the worker itself runs with the image's unprivileged user.

## 4. Schedule and retention

| Job | Schedule | Purpose |
|---|---|---|
| Full snapshot | Every 15 minutes | Online SQLite snapshot, manifest, per-file hashes, age encryption, off-host write |
| Recovery ledger | Every minute | Independent Gateway tombstones/replay watermarks and Central tombstones/retention watermarks |
| Restore verification | Daily at 02:15 | Decrypt latest snapshot and ledger into tmpfs; restore into scratch; verify integrity, schema, watermarks, and read-back |
| Freshness health | Every 5 minutes | Report observed snapshot age, ledger age, and last successful restore-drill freshness |

Default retention is 30 days for encrypted full snapshots and 90 days for encrypted recovery ledgers. Full-backup retention must not exceed the configured Gateway/Central tombstone-retention window; recovery-ledger retention must be at least as long as both full-backup retention and tombstone retention. The CLI enforces a 90-day minimum for ledgers and requires ledger retention to be no shorter than full-backup retention, but cannot infer every deployment-specific tombstone TTL. Increase `HELMET_DR_LEDGER_RETENTION_DAYS` when tombstones are retained longer, and reduce `HELMET_DR_BACKUP_RETENTION_DAYS` or increase tombstone retention when needed. Restore fails closed if the selected full backup is older than its configured retention, because the newest ledger may no longer contain expired tombstones.

The initial objective candidates are:

- Gateway/Central full-snapshot RPO: 20 minutes.
- Independent deletion/replay ledger freshness: 2 minutes.
- Scratch database restore-and-validation duration candidate: 60 minutes. This is not a production restore-to-healthy RTO.

These are not service-level guarantees. The freshness command reports observed ages, and the daily drill reports measured scratch database restore-and-validation duration. This does not start the service or measure reconnect/outbox drain, so it is not a production restore-to-healthy RTO. Measure production RTO from incident declaration through service health and successful Gateway/Central reconnect on the actual deployment host. CI fixtures and scratch drills are not dedicated-host capacity evidence.

## 5. Operator commands

Run these commands from the installed repository on the relevant host:

```sh
# Create an encrypted full snapshot
sudo python3 tools/dr/cli.py backup

# Export and encrypt the independent recovery ledger
sudo python3 tools/dr/cli.py ledger

# Check snapshot, ledger, and restore-drill freshness
sudo python3 tools/dr/cli.py health

# Run a non-destructive scratch restore drill (requires age identity)
sudo python3 tools/dr/cli.py verify

# Restore the latest snapshot and newest valid ledger (service must already be stopped)
sudo python3 tools/dr/cli.py restore
```

The CLI prints a JSON result and exits non-zero on missing mounts, stale or corrupt artifacts, missing keys, unavailable Docker images, failed integrity checks, or an unmet freshness/scratch-restore candidate. Inspect service logs with:

```sh
sudo journalctl -u helmet-dr-backup.service -u helmet-dr-ledger.service -u helmet-dr-verify.service -u helmet-dr-health.service
```

## 6. Recovery runbook

### Detection

- Alert when the `health` command exits non-zero, a service health check fails, the off-host mount is unavailable, or backup/ledger freshness exceeds its candidate.
- Declare the affected role (Gateway, Central, or both), record the incident start time, and preserve the failed host/volume where possible.
- A successful scratch drill is not evidence that production service-to-healthy RTO has been met.

### Recovery-point decision

- Use the newest full snapshot for which a fresh independent recovery ledger was captured after the database snapshot.
- If the newest full snapshot is newer than the latest independent ledger, select the previous full snapshot within retention. Do not substitute the embedded baseline ledger for post-snapshot deletion/replay state.
- If no safe snapshot/ledger pair exists within retention, fail closed and keep the service stopped.

### Validation and return to service

- Keep the service stopped until schema, SQLite integrity, foreign-key, tombstone, replay-watermark, and read-back checks pass.
- After starting the service, verify the health endpoint, mTLS identity, Gateway/Central reconnect, outbox drain, and audit/deletion invariants.
- Record production restore-to-healthy duration from incident declaration through successful health and reconnect; do not report scratch restore duration as production RTO.

### Gateway host or volume loss

1. Declare the Gateway service unavailable and stop the service container. Preserve the failed host/volume for forensic analysis where possible.
2. On the replacement or recovered host, mount the off-host backup destination and provision the same Gateway image and the existing Gateway/Central identity bundle separately.
3. Confirm that the full backup manifest and encrypted checksum verify. The CLI selects the newest Gateway full snapshot with a fresh independent recovery ledger captured after it; if the newest snapshot is newer than the ledger, it selects the previous full snapshot within retention. The embedded baseline ledger is verified but is not a substitute for post-snapshot deletion/replay state.
4. Run `tools/dr/cli.py restore` with `HELMET_DR_ROLE=gateway` and the stopped service container name. The worker restores the verified volume archive, then merges the selected Gateway ledger and any Central ledger present in that volume.
5. Keep the service stopped until the restore result reports successful schema, SQLite integrity, foreign-key, tombstone, replay-watermark, and read-back checks.
6. Start the Gateway service. Confirm health and that pending outbox deliveries replay idempotently to Central. Check audit/deletion invariants before returning the service to normal operation.

### Central host or database loss

1. Stop the Central service container and preserve the failed host/volume where possible.
2. Mount the off-host backup destination and provision the same Central image. Preserve the existing Central mTLS identity/certificate bundle separately; do not generate a replacement identity as part of database recovery.
3. Confirm the latest Central full snapshot and newest Central recovery ledger. The CLI selects the newest full snapshot with a fresh independent ledger captured after that snapshot. If the newest full snapshot is newer than the latest independent ledger, it automatically selects the previous full snapshot within retention. The embedded ledger is also verified but is not a substitute for post-snapshot deletion/replay state; if no safe pair exists, restore fails closed.
4. Run `tools/dr/cli.py restore` with `HELMET_DR_ROLE=central` and the stopped Central container name. The worker restores to a new database file, reconciles device tombstones and event-retention watermarks monotonically, validates it, and atomically replaces the live database.
5. Keep Central stopped until the restore result reports successful integrity, schema, foreign-key, tombstone, watermark, and read-back checks.
6. Start Central, verify its health and preserved mTLS identity, then allow Gateway outbox deliveries to replay idempotently. Confirm event deduplication and deletion invariants.

### Simultaneous Gateway and Central loss

Restore both services from their independently encrypted snapshots and fresh independent recovery ledgers captured after each selected database snapshot. Restore Central first when Gateway outbox delivery depends on it; then restore Gateway and replay pending outbox deliveries. If both hosts are lost, the data-loss boundary is the last completed off-host full snapshot. The current candidate is 20 minutes, not a guarantee.

### Failed verification or stale recovery data

Do not start a service from a partially restored database. Keep it stopped, preserve the failed volume, and select the newest earlier snapshot whose encrypted checksum, manifest, schema, and SQLite checks all pass. The selected full snapshot must contain a valid embedded baseline ledger and have a fresh independent ledger captured after its database snapshot. If no such pair exists within retention, fail closed; do not bypass the check or start the service with potentially stale deletion state.

## 7. Integrity and privacy invariants

- Every SQLite backup is made through the online backup API, then checked with `PRAGMA integrity_check` and `PRAGMA foreign_key_check`.
- Restore verifies schema versions, required tables, manifest inventory, per-file hashes, and post-restore read-back.
- Gateway recovery state includes active deletion tombstones, event replay watermarks, and sensor replay watermarks. Central recovery state includes active device tombstones and event-retention watermarks.
- Reconciliation is monotonic: restore may advance a deletion/retention watermark, never reduce it. Tombstones are applied before service exposure; expired tombstones are not reactivated.
- Private keys, certificates, runtime secrets, and first-run credentials are not copied into backup archives. The Central identity bundle is a separate recovery prerequisite.
- The integration Mosquitto, PostgreSQL, and Valkey services are not production persistence. If a production broker or persistent SQL/cache service is added, extend the inventory and implement its backup/restore adapter before enabling it.
- Never put patient/worker identifiers, event payloads, private keys, or credentials into public manifests, logs, GitHub Issues, or Release assets.

## 8. Operational boundary

The repository code and CI can verify backup/restore logic with synthetic fixtures. They cannot configure a real host's off-host mount, age key custody, container name, storage capacity, or network availability. Those are deployment configuration tasks, not owner-approval blockers for the software implementation. Production RPO/RTO claims require a measured restore drill with representative data on the actual deployment host and storage.
