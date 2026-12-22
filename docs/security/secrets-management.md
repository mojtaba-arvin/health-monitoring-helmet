# Deployment secret management

## Security boundary

Repository configuration is not a secret store. Never commit plaintext
credentials, private keys, Vault tokens, decrypted SOPS files, or runtime secret
mounts. Encrypted configuration may be versioned only when its recipients and
rotation owner are documented. Public age recipients are safe to publish;
private identities and Vault tokens are not.

The application image is built from an explicit Dockerfile copy list. The root
`.dockerignore` excludes `deploy/secrets/`, local runtime secret directories,
environment files, and private key files so they are not sent to the build
context. The root Compose file contains no credential values. Use the
`deploy/secrets/compose.secrets.yaml.example` override to mount a decrypted
file from an absolute host directory outside the repository.

## SOPS and age

Use SOPS with age for encrypted YAML configuration. Install the pinned tool
versions listed in `deploy/secrets/tool-versions.env`. Generate an identity
outside the repository and keep it in a user-owned secret location, for example
`$HOME/.config/sops/age/keys.txt`. Create the directory and identity with
restrictive permissions:

```sh
install -d -m 0700 "$HOME/.config/sops/age"
umask 077
age-keygen -o "$HOME/.config/sops/age/keys.txt"
chmod 0600 "$HOME/.config/sops/age/keys.txt"
```

`age-keygen` creates private identity material; never paste its private output
into Issues, logs, or repository files. Record only the public recipient. The
public recipient may be placed in a local `deploy/secrets/.sops.yaml`; run SOPS
from `deploy/secrets/` when relying on that config. Never place the private
identity in Git, an image, a Compose environment value, or a build argument.

SOPS resolves the decryption identity through external key sources such as
`SOPS_AGE_KEY_FILE`; the key file must be readable only by the operator or
deployment process. The repository helper requires this variable explicitly
and refuses to write plaintext inside the checkout. Use `umask 077`, atomic
writes, and mode 0600 for runtime files.

Example workflow:

1. Copy `deploy/secrets/app.secrets.yaml.example` to an ignored local plaintext
   file and substitute values retrieved from a secret manager.
2. Encrypt with the operator's public recipient:
   `sops --encrypt --age "$SOPS_AGE_RECIPIENTS" --input-type yaml deploy/secrets/app.secrets.yaml > deploy/secrets/app.secrets.enc.yaml`.
3. Review the encrypted output for SOPS metadata and `ENC[AES256_GCM,...]`
   values; do not stage the plaintext source.
4. Decrypt outside the checkout with
   `SOPS_AGE_KEY_FILE="$HOME/.config/sops/age/keys.txt" bash deploy/secrets/decrypt-secrets.sh deploy/secrets/app.secrets.enc.yaml "$HOME/.local/share/helmet/runtime-secrets"`.
5. Mount the output using the Compose override and restrict access to the
   deployment identity.

## Local self-hosted Vault

For development, a Vault dev server may run on loopback with a clearly
nonproduction root token. Use only dummy values from
`deploy/secrets/dev.env.example`. Never expose dev mode to a network, reuse its
root token, or treat dev-mode storage as durable.

For a self-hosted non-development Vault deployment:

- Enable an appropriate audit device before writing application secrets.
- Use KV v2 with a narrowly scoped policy per service and environment.
- Prefer short-lived AppRole or workload identities over long-lived root tokens.
- Deliver only the required secret fields to the process or a read-only runtime
  mount; never put them in Docker build arguments or image layers.
- Keep Vault storage, unseal material, recovery keys, and audit logs outside the
  application repository and under separate operator custody.

Local smoke-test commands (dummy values only):

```sh
vault server -dev -dev-root-token-id=local-dev-only
export VAULT_ADDR=http://127.0.0.1:8200
export VAULT_TOKEN=local-dev-only
vault secrets enable -path=helmet kv-v2
vault kv put helmet/dev api_token=development-only-placeholder
vault kv get helmet/dev
```

The dev token and value above are deliberately nonproduction placeholders.

## Rotation and revocation runbook

1. Open a tracking Issue and identify the affected environment, secret name,
   operator, consumers, and rotation window. Do not include secret values.
2. Generate a new age identity outside the repository. Add its public recipient
   to the local SOPS creation rule; transfer the private identity through the
   approved secret-delivery channel.
3. Re-wrap the data key for every encrypted file with
   `sops updatekeys --yes <encrypted-file>`. Verify decryption with the new
   identity in an isolated temporary directory before removing the old
   recipient.
4. Roll the application credential itself. Re-encrypt and deploy the updated
   file, restart or reload consumers, and verify health without logging values.
5. Remove the old SOPS recipient, retire the old private identity, and rotate
   any Vault token or downstream credential that may have been exposed.
6. For Vault KV v2, write and verify a new version with `vault kv put`, roll
   consumers, then destroy superseded versions with
   `vault kv destroy -versions=<n> <path>`. Revoke obsolete tokens with
   `vault token revoke <token>` or the appropriate accessor workflow.
7. Verify old credentials fail, new credentials work, and audit events exist.
   Record the issue, key identifiers, versions, timestamps, affected consumers,
   and verification result without recording secret material.

SOPS cannot revoke ciphertext already copied by an attacker who retained an
old private key. Re-encrypting and removing a recipient protects future
distribution; rotate the underlying application credential as well. Treat
previously exposed ciphertext and key material as compromised.

## Evidence boundary

The repository tests verify secret-file hygiene, the external-key SOPS workflow,
dummy development fixtures, and the documented rotation procedure. They do not
prove production Vault availability, operator key custody, deployment access
controls, incident response readiness, or legal/regulatory compliance.
