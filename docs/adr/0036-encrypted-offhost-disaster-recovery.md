# ADR-0036: Encrypted Off-Host Disaster Recovery

- **Status:** Accepted for implementation; RPO/RTO values remain unvalidated candidates
- **Date:** 2026-12-28
- **Owners:** Repository engineering
- **Related issue:** [#977](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/977)
- **Supersedes:** None
- **Related decisions:** [ADR-0009](0009-privacy-retention.md), [ADR-0016](0016-private-evidence-archive-and-backup.md), [ADR-0021](0021-offline-delivery-and-recovery.md)

## Context

The product has durable SQLite state on the Gateway and Central service paths. The Gateway data volume contains the gateway event/outbox database plus profile and device registries; the Central service owns a separate SQLite database and its own mTLS identity material. Existing `container/volume.py` already snapshots the local SQLite databases through SQLite's online backup API, writes a manifest with per-file hashes, validates schema versions and integrity, and restores into a protected data volume. `gateway/data_lifecycle.py` separately exports deletion tombstones and can reconcile them during restore.

Those mechanisms are useful but do not yet provide an operational disaster-recovery system: there is no scheduled off-host copy, no encryption step, no independent current deletion/replay ledger, no scheduled non-destructive restore drill, and no single inventory/runbook with measurable recovery observations. The Central store also has deletion and retention watermarks that must not move backwards when an older database snapshot is restored.

The repository's production `compose.yaml` runs the Gateway application; Central is deployed separately. PostgreSQL, Mosquitto, and Valkey appear only in the integration harness. The harness configures Mosquitto with `persistence false`, Valkey with RDB snapshots and AOF disabled, and tears down its test services/volumes. There is no production MQTT broker, PostgreSQL service, or Valkey persistence contract to back up today. These test-only services must not be presented as production recovery coverage.

## Decision

1. **Reuse the existing SQLite backup engines.** Extend `container/volume.py` so its existing Gateway-volume snapshot and restore functions can use an explicit tmpfs staging/backup root without changing their default CLI behavior. Use the existing online backup API and manifest rather than copying live SQLite database files.
2. **Preserve deletion state independently of full snapshots.** Extend the Gateway recovery ledger to include active deletion tombstones plus event- and sensor-replay watermarks. Add a Central recovery ledger for device tombstones and event-retention watermarks. Recovery ledgers are exported more frequently than full database snapshots and merged monotonically before a restored service is exposed. Older ledger formats remain readable.
3. **Encrypt every off-host artifact.** Use the external `age` CLI with a configured public recipient. The private identity is held offline or on a separate recovery host and is never committed, logged, copied into the database archive, or stored in GitHub. The destination is an operator-provided mounted encrypted off-host filesystem; the repository does not create a private backup repository or select a cloud provider.
4. **Keep plaintext staging ephemeral.** Snapshot, decrypt, verify, and restore staging must be on tmpfs. The automation fails closed if the staging directory is not tmpfs, the off-host destination is not mounted, the `age` executable/recipient is unavailable, the destination overlaps the live data directory, or integrity/ledger checks fail. Plaintext bundles are removed after encryption or restore validation.
5. **Schedule three independent jobs.** Full encrypted snapshots run every 15 minutes; encrypted recovery ledgers run every minute; a daily verification job decrypts the latest full snapshot into scratch space, validates every database and ledger, and performs a non-destructive restore/read-back drill. The drill measures scratch database restore-and-validation duration only; it does not start a service or measure reconnect/outbox drain. A freshness check reports the age of the last successful off-host snapshot, ledger, and scratch restore drill.
6. **Preserve identity and privacy boundaries.** Database archives exclude private keys, certificates, runtime secrets, and first-run credentials. The Central mTLS identity bundle remains a separately provisioned prerequisite and must be preserved during restore. Restoring a database is not complete until the newest independent ledger (when captured after the snapshot), or otherwise the checksum-verified embedded ledger, has been reconciled and schema/integrity checks pass. Production service health, reconnect, and read-back are verified after the service is started. Backups have bounded retention and are never published as GitHub release assets.
7. **Do not invent broker backup coverage.** The current production deployment has no MQTT broker. The integration Mosquitto service has persistence disabled; PostgreSQL and Valkey are test-only, and Valkey persistence is disabled. They are explicitly out of production backup scope. Any future production broker or persistent PostgreSQL/Valkey service requires its own storage inventory, backup adapter, restore drill, and ADR before deployment.

## Recovery objectives (candidates, not service-level guarantees)

| Service/state | Candidate RPO | Candidate RTO | Measurement |
|---|---:|---:|---|
| Gateway volume (gateway, profiles, devices SQLite) | 20 minutes | 60 minutes (production candidate) | Snapshot age is observed by the CLI; production restore-to-healthy must be measured from incident declaration through service health, Gateway/Central reconnect, and outbox read-back. Daily automation measures scratch restore duration only. |
| Central SQLite service | 20 minutes | 60 minutes (production candidate) | Snapshot age is observed by the CLI; production restore-to-healthy must be measured through Central health and Gateway reconnect. Daily automation measures scratch restore duration only. |
| Gateway/Central deletion and replay ledgers | 2 minutes | Included in service RTO | Age of last completed encrypted ledger; monotonic merge and replay-blocking tests |
| MQTT broker / PostgreSQL / Valkey | Not applicable in current production topology | Not applicable | Test-only services are ephemeral and have no production persistence contract |

The full-snapshot schedule is 15 minutes, with a 5-minute freshness allowance for scheduling, upload, and verification. The ledger schedule is one minute. These values are engineering candidates only: they are not validated production SLAs, capacity claims, or dedicated-host admission evidence. The tool records observed snapshot age, ledger age, and scratch restore-and-validation duration. The 60-minute scratch duration is a candidate for the automated drill, not a production RTO measurement. A deployment may claim production RPO/RTO objectives only after a representative restore on the actual host and storage also starts the service and verifies health, reconnect, and outbox drain.

The Gateway outbox continues to retain unacknowledged deliveries and replay them idempotently after Central recovery. This reduces the data-loss window for a Central-only failure, but it does not replace off-host backups: simultaneous loss of the Gateway and Central hosts is bounded by the last successful off-host snapshot.

## Backup and restore contract

- Full snapshots use the existing SQLite online-backup implementation and retain its schema-version, per-file SHA-256, and integrity checks.
- Every SQLite database is checked with `PRAGMA integrity_check` and `PRAGMA foreign_key_check`; its `user_version`, required tables, and file hash are recorded and revalidated.
- Recovery ledgers are canonical JSON envelopes with a schema version, creation timestamp, row counts, and SHA-256. Merge operations use maximum deletion timestamps, maximum expiry/sequence watermarks, and never reduce a watermark.
- Full encrypted snapshots are retained for 30 days by default. Full-backup retention must not exceed the configured Gateway/Central tombstone-retention window. Recovery ledgers are retained for at least 90 days and never less than either full-backup retention or the configured tombstone-retention window. Operators must increase ledger retention or reduce full-backup retention if their deployment retention configuration is longer. Restore refuses a snapshot older than its configured retention because the latest ledger may no longer contain expired tombstones.
- Restore requires the service to be stopped, a separately available Central identity bundle where applicable, a verified encrypted archive, and a recovery ledger at least as recent as the restored snapshot. The restored service remains unavailable until integrity, schema, tombstone, watermark, health, and read-back checks pass.
- The daily drill restores only into a scratch directory; it never replaces the live database or starts a production service.

## Failover and recovery sequence

1. Detect and classify the failed component; stop writes to the affected service and preserve the original data volume for forensic recovery.
2. Confirm the off-host mount and decryption identity are available. Select the newest complete snapshot whose manifest and encrypted checksum verify.
3. Decrypt only into tmpfs; validate the manifest, database hashes, schema versions, SQLite integrity, and foreign-key checks.
4. Restore the Gateway database set from the verified staging area into the stopped data volume; restore the Central database to a new file and atomically replace its live database. Merge the newest independent recovery ledger captured after the selected database snapshot. If the newest full snapshot has no newer independent ledger, select the previous full snapshot within retention. Fail closed if no safe snapshot/ledger pair exists.
5. Preserve the existing Central mTLS identity bundle; do not generate a new identity merely to make a restored database start.
6. Start the recovered service, verify health and read-back, then replay Gateway outbox deliveries idempotently and confirm audit/deletion invariants.
7. Record the observed RPO, restore duration, snapshot identifier, schema versions, and verification results without recording patient/device identifiers or payloads.

## Alternatives considered

- **Copy live SQLite files:** rejected because WAL state can make a raw file copy inconsistent. Use SQLite's online backup API.
- **Keep only the existing local archive:** rejected because it is on the same host/volume and is not an off-host disaster-recovery copy.
- **Use GitHub Releases or a second private repository:** rejected because release assets are not backups and the repository has no approved private backup destination or backup credentials.
- **Select a cloud backup provider:** deferred because no provider, account, region, or credentials are selected by the deployment contract. The tool accepts an operator-provided encrypted mount instead.
- **Back up test PostgreSQL/Mosquitto/Valkey as production stores:** rejected because these services are only in the integration harness and their persistence is disabled or ephemeral.

## Consequences

The repository gains a provider-neutral, encrypted, scheduled recovery path while retaining existing SQLite migration and restore behavior. The backup host still depends on an operator-provided encrypted off-host mount and age key custody; neither is provisioned by this repository. RPO/RTO remain candidates until measured on representative deployment hardware. No production MQTT broker or other external persistence service is implied.

## Source register

1. SQLite Online Backup API — https://www.sqlite.org/backup.html. Supports consistent live database snapshots without raw file copying.
2. SQLite `integrity_check` and `foreign_key_check` pragmas — https://www.sqlite.org/pragma.html#pragma_integrity_check and https://www.sqlite.org/pragma.html#pragma_foreign_key_check. Defines database integrity validation.
3. Python `sqlite3.Connection.backup` — https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup. Documents the API used by the existing Python backup code.
4. age encryption — https://github.com/FiloSottile/age. Supports recipient-based encryption and separate private identities.
5. systemd timer units — https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html. Defines calendar timers and persistent catch-up behavior.
6. NIST SP 800-34 Rev. 1 — https://csrc.nist.gov/pubs/sp/800/34/r1/upd1/final. Establishes contingency-planning and recovery-objective concepts; it does not prescribe universal RPO/RTO values.
7. Mosquitto configuration — https://mosquitto.org/man/mosquitto-conf-5.html. Documents broker persistence configuration; the repository's integration config explicitly disables persistence.
8. Repository evidence: `compose.yaml`, `tests/integration/compose.yaml`, `tests/integration/mosquitto.conf`, `container/volume.py`, `gateway/data_lifecycle.py`, and `central/store.py`.
