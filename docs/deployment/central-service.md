# Self-hosted central Gateway service

## Scope and trust boundary

The central service accepts bounded operational Gateway batches over mutually authenticated TLS. It binds each client-certificate SHA-256 fingerprint to exactly one tenant, site and Gateway identity. The caller cannot select a site or impersonate another tenant by changing the JSON tenant field. Certificate-to-site registration is performed by a trusted local administrator through the CentralStore provisioning method; no public registration endpoint exists.

The first protocol version reuses the existing Gateway HTTPS envelope: protocol version 1, one explicit tenant ID, and a bounded list of allow-listed operational events. Only protocol-v1 synthetic events with human_data=false are accepted, matching the existing Gateway HTTPS exporter exactly. HUMAN and UNKNOWN sources, raw physiological samples, free-form fields and unknown schema keys are rejected. This is not a legal determination or proof that a source is synthetic.

## Durable ingestion and replay

The service uses SQLite WAL, foreign keys, synchronous FULL, bounded transactions and commit-before-ACK. Schema version 2 migrates version-1 databases by adding an identity revision to each registered Gateway. Certificate rotation and revocation increment that revision; a transaction rechecks it before writing, fencing stale identities. The response matches the existing Gateway transport contract and reports acknowledgement=durable-commit only after the transaction commits. Event IDs are immutable within a site; identical retries return the previous accepted result, while conflicting event-ID or device-sequence reuse is rejected. Out-of-order batches are stored without fabricating missing sequences. Replay uses a bounded ingestion cursor and remains tenant/site scoped.

Device deletion removes the site's stored events and creates a finite tombstone so delayed offline replays cannot silently recreate deleted state. Fleet and device views include last receipt age, a freshness state, a conservative recently-seen/no-recent-events connectivity label, source class and the count of sequence gaps visible in retained history. These labels do not claim a live socket or physical connectivity. Event retention and tombstone retention are explicit configuration; the tombstone lifetime must be at least the event retention lifetime. SQLite backup uses the online backup API.

## Mutual TLS deployment

Build the image from the repository root with the central Dockerfile. The process requires explicit CENTRAL_DB_PATH, CENTRAL_RETENTION_SECONDS, CENTRAL_TOMBSTONE_TTL_SECONDS, CENTRAL_SERVER_CERT_FILE, CENTRAL_SERVER_KEY_FILE and CENTRAL_CLIENT_CA_FILE settings. CENTRAL_FRESHNESS_SECONDS is an explicit operational freshness window (default 120 seconds); it is not a medical threshold. CENTRAL_HOST defaults to loopback; change it only when the deployment network and firewall are intentionally configured. TLS 1.2 or newer and a trusted client certificate are mandatory. The server extracts the peer certificate from the TLS connection; it never trusts an HTTP header supplied by the caller as certificate identity.

Provision each Gateway by recording its tenant ID, site ID, Gateway ID and SHA-256 certificate fingerprint through the trusted local CentralStore registration method. Keep private keys and certificate material outside the repository and image. Use distinct client certificates per site Gateway. A Gateway certificate may not be reused across site identities.

## API

- POST /v1/events — authenticated bounded batch ingestion with durable acknowledgement.
- GET /v1/fleet — site-scoped device summary and latest sequence/state.
- GET /v1/replay?after_id=0&limit=100 — bounded site-scoped replay; limit is at most 1000.
- GET /healthz — non-sensitive local storage health.

No cloud account, external broker, managed database, DNS name, hosted notification provider or physical hardware is required for loopback acceptance tests. The initial single-node service caps request bodies, batch event counts, replay pages and concurrent request threads (16). It does not claim production-scale capacity, multi-node consensus, clinical validity or physical support.


## Recovery and resource evidence

A version-1 SQLite database is migrated in place to schema version 2 and keeps its committed event rows. The automated tests reopen the same database to prove restart recovery, exercise certificate rotation/revocation fencing, and restore an online backup. A deterministic two-site synthetic load test records elapsed time and peak traced memory for its fixed event set; those measurements are CI evidence only and are not generalized into a capacity or throughput claim.
