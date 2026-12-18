# Self-hosted central Gateway service

## Scope and trust boundary

The central service accepts bounded operational Gateway batches over mutually authenticated TLS. It binds each client-certificate SHA-256 fingerprint to exactly one tenant, site and Gateway identity. The caller cannot select a site or impersonate another tenant by changing the JSON tenant field. Certificate-to-site registration is performed by a trusted local administrator through the CentralStore provisioning method; no public registration endpoint exists.

The first protocol version reuses the existing Gateway HTTPS envelope: protocol version 1, one explicit tenant ID, and a bounded list of allow-listed operational events. Only synthetic or explicitly non-human bench events with human_data=false are accepted. HUMAN and UNKNOWN sources, raw physiological samples, free-form fields and unknown schema keys are rejected. This is not a legal determination or proof that a source is synthetic.

## Durable ingestion and replay

The service uses SQLite WAL, foreign keys, synchronous FULL, bounded transactions and commit-before-ACK. The response matches the existing Gateway transport contract and reports acknowledgement=durable-commit only after the transaction commits. Event IDs are immutable within a site; identical retries return the previous accepted result, while conflicting event-ID or device-sequence reuse is rejected. Out-of-order batches are stored without fabricating missing sequences. Replay uses a bounded ingestion cursor and remains tenant/site scoped.

Device deletion removes the site's stored events and creates a finite tombstone so delayed offline replays cannot silently recreate deleted state. Event retention and tombstone retention are explicit configuration; the tombstone lifetime must be at least the event retention lifetime. SQLite backup uses the online backup API.

## Mutual TLS deployment

Build the image from the repository root with the central Dockerfile. The process requires explicit CENTRAL_DB_PATH, CENTRAL_RETENTION_SECONDS, CENTRAL_TOMBSTONE_TTL_SECONDS, CENTRAL_SERVER_CERT_FILE, CENTRAL_SERVER_KEY_FILE and CENTRAL_CLIENT_CA_FILE settings. CENTRAL_HOST defaults to loopback; change it only when the deployment network and firewall are intentionally configured. TLS 1.2 or newer and a trusted client certificate are mandatory. The server extracts the peer certificate from the TLS connection; it never trusts an HTTP header supplied by the caller as certificate identity.

Provision each Gateway by recording its tenant ID, site ID, Gateway ID and SHA-256 certificate fingerprint through the trusted local CentralStore registration method. Keep private keys and certificate material outside the repository and image. Use distinct client certificates per site Gateway. A Gateway certificate may not be reused across site identities.

## API

- POST /v1/events — authenticated bounded batch ingestion with durable acknowledgement.
- GET /v1/fleet — site-scoped device summary and latest sequence/state.
- GET /v1/replay?after_id=0&limit=100 — bounded site-scoped replay; limit is at most 1000.
- GET /healthz — non-sensitive local storage health.

No cloud account, external broker, managed database, DNS name, hosted notification provider or physical hardware is required for loopback acceptance tests. The initial single-node service does not claim production-scale capacity, multi-node consensus, clinical validity or physical support.
