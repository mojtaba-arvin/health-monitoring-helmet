# Encryption-at-rest boundary for sensitive records

## Decision and scope

The repository provides an application-level envelope-encryption boundary for sensitive operational records. Callers must explicitly use `EncryptedRecordStore` or an equivalent store adapter before persisting a sensitive payload. The package does not silently change existing Gateway or Central databases, and this document does not claim that existing SQLite files, SQLite pages, WAL files, volumes, backups, or deployments are encrypted.

The reference store persists only an authenticated ciphertext envelope, an external key identifier, opaque tenant/record scope, schema metadata, and minimal deletion tombstones. It never persists a plaintext data-encryption key (DEK) or key-encryption key (KEK). A production `KeyProvider` must delegate wrap/unwrap operations to an externally managed KMS/HSM or equivalent key-custody boundary; the application receives only the wrapped DEK and the unwrapped per-record DEK needed for payload encryption.

This is a software storage boundary, not a legal determination, DPIA, certification, or authorization to collect human or health data. ADR-0009 remains controlling: use synthetic fixtures by default, minimize fields, apply purpose-specific retention, and do not place health payloads, direct identifiers, credentials, or key material in logs or evidence.

## Cryptographic profile

- Payload encryption: AES-256-GCM, 256-bit per-record DEK, 96-bit nonce, 128-bit authentication tag.
- Each record receives a fresh random DEK and a fresh random nonce. A DEK is used for one payload encryption; updating a record creates a new DEK.
- The record context (opaque tenant ID, opaque record ID, schema version, and envelope/AAD versions) is canonicalized and authenticated as AES-GCM additional authenticated data (AAD). Moving ciphertext between tenants, records, or schema versions therefore fails authentication.
- DEK wrapping is delegated through the `KeyProvider` protocol. The envelope stores the provider's stable wrap-algorithm identifier and external `key_id`, not the KEK.
- The explicit local-development provider uses HKDF-SHA-256 to derive a per-record wrapping key and AES Key Wrap (AES-KW). It is ephemeral and requires `enabled=True`; it is not a production key provider and is not suitable for durable data.
- Unknown envelope versions, algorithms, fields, malformed encodings, wrong key references, authentication failures, and provider failures fail closed.

### Standards and dependency provenance

| Component | Exact reference | License / use |
|---|---|---|
| AES-GCM | NIST SP 800-38D, *Recommendation for Block Cipher Modes of Operation: Galois/Counter Mode (GCM) and GMAC*, final, November 2007. https://csrc.nist.gov/pubs/sp/800/38/d/final | Algorithm specification; this project makes no FIPS validation claim. |
| AES Key Wrap | NIST SP 800-38F, *Recommendation for Block Cipher Modes of Operation: Methods for Key Wrapping*, final, December 2012. https://csrc.nist.gov/pubs/sp/800/38/f/final | Used by the explicit local-development key provider only. |
| HKDF | RFC 5869, *HMAC-based Extract-and-Expand Key Derivation Function (HKDF)*, May 2010. https://www.rfc-editor.org/rfc/rfc5869 | Used to derive a context-bound local wrapping key. |
| Python cryptography | `cryptography==51.0.1`, pinned in `pyproject.toml`; PyCA source tag `51.0.1`. https://github.com/pyca/cryptography/tree/51.0.1 | Dual-licensed under Apache-2.0 or BSD-3-Clause; see the tagged `LICENSE`, `LICENSE.APACHE`, and `LICENSE.BSD` files. |

## Key custody and rotation

- Production code injects a `KeyProvider`; there is no default production key, embedded key, repository secret, or automatic fallback.
- The provider exposes an external key identifier and wrap/unwrap operations. A KMS/HSM adapter should keep KEK material inside the managed key boundary and bind the supplied context to the key operation.
- Rotate by unwrapping each existing DEK with the old provider and wrapping it with the new active key. The payload ciphertext and data nonce remain unchanged. Do not delete or disable an old managed key until all dependent records and retained backups have been migrated or expired and recovery has been tested.
- If a referenced key is unavailable, decrypt/rewrap fails closed. Do not fall back to plaintext or a local test key.
- The local-development provider generates an ephemeral key in memory and uses a `local-dev:` key identifier. Restarting the process loses that key by design; it is only for local fixtures and tests.

## Persistence, backup, restore, and erasure

- `EncryptedRecordStore` stores a versioned envelope in SQLite. The sensitive payload is ciphertext before it is written to SQLite; the clear fields are limited to opaque tenant/record identifiers, schema version, timestamps, and the external key reference.
- Backups contain ciphertext envelopes and minimal deletion tombstones. They do not contain plaintext payloads, DEKs, KEKs, or provider credentials.
- Restore applies tombstones before records and will not restore a record whose tenant/record identity is tombstoned. Before exposing a restored database, the operator must also replay the latest external deletion ledger/tombstones, including deletions newer than the selected backup.
- Delete is idempotent and leaves a minimal tombstone so an older backup cannot silently resurrect the same record identity. Tombstone expiry must be coordinated with the maximum backup/replica retention window; this package does not invent a retention duration.
- SQLite secure-delete and WAL settings reduce some residual logical data but do not prove physical media erasure. Old backups may retain ciphertext until their approved expiry. Cryptographic erasure is claimable only when the actual KMS key hierarchy, backup coverage, key destruction, and restore path have been verified.
- The reference store is a bounded implementation example. Existing Gateway and Central stores remain outside this encryption boundary until their owners explicitly adopt it and add store-specific migration, backup, restore, retention, and authorization tests.

## Operational rules

1. Use pseudonymous, opaque tenant and record identifiers; never place names, email addresses, health readings, raw sensor samples, or credentials in the clear context.
2. Keep the production KEK in an external KMS/HSM or equivalent. Do not put key bytes in Git, environment examples, logs, traces, crash reports, CI artifacts, or backup manifests.
3. Use a distinct managed key scope per deployment/tenant as required by the deployment security design; never use one shared development key across production tenants.
4. Test recovery with the exact key-provider version and a restored encrypted backup before rotating or revoking a production key.
5. Keep local fixtures synthetic and use `LocalDevelopmentKeyProvider(enabled=True)` only in explicitly local development/test code.
6. Do not interpret successful encryption tests as GDPR, FIPS, medical-device, or production-security certification.
