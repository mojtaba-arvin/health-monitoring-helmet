# Local deployment secrets

This directory contains secret-management templates and tooling only. It must
never contain a decrypted production secret, private key, Vault token, or
runtime secret file. The root Docker build context excludes this directory.

## SOPS with age

1. Install the pinned tools with `bash deploy/secrets/install-tools.sh` (Go is
   required), or install the same pinned SOPS and age versions using your
   operating-system package manager.
2. Generate an operator identity outside the repository:
   `age-keygen -o "$HOME/.config/sops/age/keys.txt"`.
3. Put only the printed public recipient in a local copy of
   `deploy/secrets/.sops.yaml.example`; save it as
   `deploy/secrets/.sops.yaml`. The nested `.gitignore` keeps this local config
   out of Git. When relying on this local config, run SOPS from `deploy/secrets/`.
   The public recipient is not secret. Never commit the private identity.
4. Copy `deploy/secrets/app.secrets.yaml.example` to the ignored
   `deploy/secrets/app.secrets.yaml`, replace placeholders from your secret
   manager, and encrypt it:
   `sops --encrypt --age "$SOPS_AGE_RECIPIENTS" --input-type yaml deploy/secrets/app.secrets.yaml > deploy/secrets/app.secrets.enc.yaml`.
5. Commit only the encrypted `*.enc.yaml` file when a deployment requires it.
   Decrypt to an absolute directory outside this repository:
   `SOPS_AGE_KEY_FILE="$HOME/.config/sops/age/keys.txt" bash deploy/secrets/decrypt-secrets.sh deploy/secrets/app.secrets.enc.yaml "$HOME/.local/share/helmet/runtime-secrets"`.

The decrypt helper refuses to run without an external `SOPS_AGE_KEY_FILE`,
refuses private keys inside the repository, refuses output inside the repository,
uses a restrictive umask, writes atomically, and sets mode 0600. It never prints
decrypted values.

## Local Vault

For local development only, run Vault in dev mode bound to loopback and use
nonproduction dummy values from `dev.env.example`. The example root token is
not a production credential. Never expose a dev server, reuse its token, or
point production workloads at it.

Use KV v2 for versioned values. Read only the required fields into a short-lived
process environment or a runtime secret mount. Do not write retrieved values
to the repository, Compose environment blocks, Docker build arguments, image
layers, logs, or shell history.

## Compose secret mount

Copy `compose.secrets.yaml.example` to a local override file and set
`HELMET_RUNTIME_SECRETS_DIR` to the absolute output directory used by the
decrypt helper. Compose reads the file at container start; the file remains
outside the repository and outside the image build context.

## Rotation and revocation

- Create a new age identity outside the repository and add its public recipient
  to the local SOPS creation rule.
- Re-wrap the data key with `sops updatekeys --yes` for every encrypted file.
- Verify decryption with the new identity before removing the old recipient.
- Remove old recipients, securely retire old private identities, and rotate any
  downstream application credential contained in the file.
- For Vault, write a new KV version, roll consumers, verify the new version, then
  destroy superseded versions and revoke obsolete tokens.
- Record operator, issue, key identifier, affected paths, verification result,
  and rotation time without recording secret values.

SOPS recipient removal does not make previously copied ciphertext unreadable to
someone who retained the old private key. Rotate the underlying application
credential as well; treat previously disclosed ciphertext and key material as
compromised.
