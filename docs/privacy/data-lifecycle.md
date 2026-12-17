# Privacy-aware data lifecycle

## Collection boundary

The Gateway baseline stores only allow-listed synthetic operational events. Physiological measurements and real human data remain disabled. Exports are limited to one explicitly authorized pseudonymous device scope and contain only the event schema fields; raw samples, direct identifiers, credentials and key material are not representable in the export.

## Export and deletion

A privacy operator must hold the explicit `export_operational_metadata` purpose and the exact device scope. Exports are written under a configured local export root with owner-only file permissions, carry a purpose, scope, destination path, timestamp and expiry, and receive a separate export-inventory record plus a payload-free security audit event. The configured operational retention TTL is used as the export TTL; no legal duration is inferred.

Deletion requires `delete_operational_metadata` and the same tenant/device scope. It removes the managed export file and marks the inventory record deleted. The scheduled `expire_exports` operation removes expired managed files and prunes inventory metadata only after the configured audit-retention interval. Copies sent to destinations outside the managed export root are not controlled by this component and must be inventoried and deleted by the deployment controller.

## Backup and restore

`create_backup` uses SQLite's online backup API and checks database integrity; restore requires the exact SHA-256 from the backup manifest and checks it before opening the database. The full database backup can contain identity password hashes, token hashes, operational metadata and audit records; store it encrypted at rest in a separately access-controlled destination. It is not a sanitized export and must never be published to GitHub or committed to the repository.

`export_deletion_ledger` writes active pseudonymous tenant/device tombstones to a separate private file with a SHA-256 corruption check. Keep this ledger independently from the database backup and protect it with equivalent access controls. During restore, the current tombstone ledger is mandatory: active tombstones are merged into the restored database before it is returned, and matching events, cursors and delivery-outbox rows are removed. Restore targets must be new paths; the live database is never overwritten in place. Export artifacts are not part of the SQLite backup, so restored export-inventory rows are marked failed; external export files must be reconciled or deleted separately by the controller.

The embedded SHA-256 detects accidental corruption but does not authenticate the ledger against a malicious writer. The controller must protect the ledger's origin and access independently. A successful software restore test proves only the tested database behavior; it does not prove backup media sanitization, external replica deletion, cloud-copy deletion or legal compliance.

## Operational requirements and limits

- Configure event, tombstone and audit TTLs explicitly; tombstone TTL must be at least event TTL.
- Run export expiry cleanup on a scheduled maintenance path and monitor failures.
- Store database backups, tombstone ledgers and export files outside Git and outside public CI artifacts.
- Do not restore or expose a backup until tombstone reconciliation and SQLite integrity/foreign-key checks pass.
- A deletion tombstone is minimal pseudonymous metadata and expires only after its configured bounded window.
- Immutable/offline backups may retain deleted bytes until expiry. SQL deletion and a passing test are not proof of physical erasure.
- No jurisdiction, controller/processor role, lawful basis, consent model, DPIA, retention duration for human health data, or production deployment is approved by this implementation.
