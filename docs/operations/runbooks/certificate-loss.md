# Certificate loss or revocation

## Detection

A Gateway may fail Central mTLS authentication after a certificate is lost, expired, revoked, mismatched, or no longer registered. Central rejects a stale identity revision before writing events. Record the service identity, certificate fingerprint, revision, and bounded TLS/authentication error; never attach private key material.

## Triage

Confirm the Central endpoint and system clock, inspect Central service logs, and compare the presented certificate fingerprint with the trusted tenant/site/Gateway registration. The certificate is bound to exactly one registered Gateway identity; an HTTP header or caller-supplied tenant field is not an identity source.

Review docs/deployment/central-service.md for the current mTLS contract. Confirm whether the failure is certificate expiry, missing trust chain, revocation, or an identity-revision mismatch before changing registration.

## Safe action

Do not copy private keys into GitHub, logs, Issues, or chat. Do not re-enable a revoked fingerprint, reuse a certificate across sites, disable mTLS, or trust a client-supplied identity header. Keep local warnings and durable Gateway outbox records intact while upstream authentication is unavailable.

## Recovery

Provision a replacement certificate through the deployment's approved secret-management process. The trusted local Central administrator must rotate the fingerprint using the current expected identity revision; there is no public certificate-registration endpoint. If the secure provisioning path or current revision cannot be established, leave the old identity revoked and keep upstream delivery pending. Do not invent a CLI or provider-side recovery command that the repository does not supply.

## Validation

Confirm the new fingerprint is bound to the intended tenant/site/Gateway identity, the identity revision advanced, and the old fingerprint remains rejected. Send a synthetic test event and require the Central durable-commit acknowledgement before the Gateway removes the event from its outbox. Run:

    python -m unittest discover -s tests -p test_central_service.py -v

Evidence: tests/test_central_service.py covers revision-checked certificate rotation and revocation fencing. This verifies software identity behavior, not a production CA or hardware certificate ceremony.
