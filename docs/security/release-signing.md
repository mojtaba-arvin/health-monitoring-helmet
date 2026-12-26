# Release artifact signing and build provenance

This package provides the repository's release-signing source foundation for OCI image digests, firmware files, SBOMs, provenance statements, and release manifests. It is separate from the device-side Ed25519 firmware-update signature and anti-rollback mechanism.

## Pinned verification policy

- Cosign is pinned to **v3.1.7** and the new Sigstore bundle format.
- Offline keyless verification uses the vendored Sigstore trusted root at `tools/release_signing/trust/trusted_root.json`. Its SHA-256 is pinned in `tools/release_signing/policy.json`; the file is sourced from `sigstore/root-signing` commit `92988b212293232e4821a54d5dcf89029d80ad4b`, TUF targets metadata version 14.
- The only accepted OIDC issuer is `https://token.actions.githubusercontent.com`. Keyless certificate identities are exact workflow/ref allowlist entries in `policy.json`; wildcard identities are not accepted.
- Protected signing keys are referenced by KMS/PKCS#11 URI only: `awskms://`, `gcpkms://`, `azurekms://`, `hashivault://`, or `pkcs11:`. The tool never reads private-key bytes. Plaintext `COSIGN_PRIVATE_KEY`, `MINISIGN_PRIVATE_KEY`, and `SIGNING_PRIVATE_KEY` environment variables are rejected.
- The test signer creates an explicit `test-only` record. It does not create a cryptographic signature and production manifest validation rejects it.

## Protected mainline commit verification

The release verifier requires the exact source SHA to be on `refs/heads/main` and its GitHub commit API record to report `verification.verified=true`, `verification.reason=valid`, and non-empty signature, payload, and verification timestamp. The maintainer author/committer identity checks remain separately governed by `COMMIT_IDENTITY.md`.

The current `Protect main` ruleset does not enable GitHub's `required_signatures` rule. This package therefore performs an explicit release-time verification of the final protected-mainline merge commit; it does not claim that branch protection itself enforces signed commits. The recent mainline merge commits are GitHub-verified by the GitHub merge service.

Run the check in a release job after confirming that the workflow is operating on the protected branch:

```sh
python -m tools.release_signing verify-mainline \
  --repo "$GITHUB_REPOSITORY" \
  --sha "$GITHUB_SHA" \
  --ref "$GITHUB_REF"
```

The command uses `gh api` and the job's existing GitHub token. It never prints the token or the signature payload.

## Artifact inventory contract

A `release-signing-manifest` schema-v1 document contains:

- the exact repository and full source commit SHA;
- `declared_artifacts`, the authoritative release inventory;
- one artifact record for every declared name, with kind, immutable subject, and `sha256:<hex>` digest;
- an explicit signature state for every record.

A signed record binds `signature.subject_digest` to the artifact digest and records the Sigstore bundle path and SHA-256. Keyless records also bind the exact certificate identity and OIDC issuer. KMS records include the protected key reference and a confined public verification-key path. An unsigned record is permitted only with a non-empty reason; it is never silently inferred from a missing signature. Test-only records cannot pass production validation.

For files, the validator recomputes both the artifact digest and bundle digest from files beneath the manifest directory. For OCI images, the subject must use an immutable `image@sha256:...` reference. Tags alone are rejected. The offline signature is a detached Cosign blob signature over a canonical payload file containing that exact immutable reference; the manifest binds the payload digest as well as the image digest. This avoids a registry lookup during offline verification. A separate registry-attached OCI signature can be added by a workflow integration, but is not claimed by this source-foundation change.

Example validation:

```sh
python -m tools.release_signing validate-manifest --manifest release-signing.json
```

## Build provenance

`create-provenance` emits an in-toto Statement v1 with an SLSA provenance v1 predicate. Its subjects bind the declared artifact digests; its resolved dependencies bind the exact source Git commit and SPDX SBOM SHA-256; and its internal parameters bind the toolchain versions. Builder identity and invocation/timing metadata are mandatory.

```sh
python -m tools.release_signing create-provenance \
  --input provenance-input.json \
  --output provenance.json

python -m tools.release_signing verify-provenance \
  --statement provenance.json \
  --source-sha "$GITHUB_SHA" \
  --sbom-digest "sha256:<64-hex-digest>" \
  --toolchain toolchain.json \
  --artifacts artifacts.json
```

Sign the resulting provenance JSON as a blob and include its digest and bundle in the release inventory. This binds the provenance statement to the source, SBOM, toolchain, and artifact subjects without embedding secrets.

## Signing and offline verification

Keyless signing in GitHub Actions requires job-level `id-token: write` permission. The workflow identity is derived from `GITHUB_WORKFLOW_REF` and must match the exact allowlist. No static signing secret is needed.

```sh
python -m tools.release_signing sign-blob \
  --artifact release-manifest.json \
  --bundle bundles/release-manifest.sigstore.json \
  --mode keyless

python -m tools.release_signing sign-image \
  --image "ghcr.io/mojtaba-arvin/health-monitoring-helmet@sha256:<64-hex-digest>" \
  --payload bundles/helmet-image.digest.txt \
  --bundle bundles/helmet-image.sigstore.json \
  --mode keyless
```

A protected KMS key can be selected without exporting private-key material:

```sh
RELEASE_SIGNING_MODE=protected-key \
COSIGN_KEY_REF="awskms://<protected-key-identifier>" \
python -m tools.release_signing sign-blob \
  --artifact firmware-bundle.zip \
  --bundle bundles/firmware.sigstore.json
```

Offline verification uses the pinned trusted root and the bundle captured with the release:

```sh
python -m tools.release_signing verify-blob \
  --artifact release-manifest.json \
  --bundle bundles/release-manifest.sigstore.json \
  --identity "https://github.com/mojtaba-arvin/health-monitoring-helmet/.github/workflows/product-release.yml@refs/heads/main" \
  --issuer "https://token.actions.githubusercontent.com"

python -m tools.release_signing verify-image \
  --image "ghcr.io/mojtaba-arvin/health-monitoring-helmet@sha256:<64-hex-digest>" \
  --payload bundles/helmet-image.digest.txt \
  --bundle bundles/helmet-image.sigstore.json \
  --identity "https://github.com/mojtaba-arvin/health-monitoring-helmet/.github/workflows/product-release.yml@refs/heads/main" \
  --issuer "https://token.actions.githubusercontent.com"
```

The verifier passes `--offline`, `--new-bundle-format`, and the repository-pinned `--trusted-root` to Cosign. It checks the exact identity/issuer before invoking Cosign and fails closed on a non-zero verification result. Protected-key signatures use the corresponding public verification key instead of a private key.

For local contract tests only:

```sh
RELEASE_SIGNING_MODE=test RELEASE_SIGNING_TEST_MODE=1 \
python -m tools.release_signing sign-blob \
  --artifact sample.bin \
  --bundle unused-test-bundle.json
```

This emits a `test-only` digest record, not a signature. It must not be attached to a production release.

## Protected release workflow integration

The protected release workflow integration is implemented separately from the signing primitives and uses the exact workflow identities already allowlisted in \`policy.json\`.

### Product/OCI release

- \`.github/workflows/product-release.yml\` runs only after the successful Main Guard workflow on the protected \`main\` ref.
- The release job has job-level \`id-token: write\`; it installs pinned Cosign v3.1.7 and generates an SPDX SBOM from the immutable GHCR \`image@sha256:...\` subject.
- The job signs the immutable OCI digest, release manifest, image SBOM, and in-toto/SLSA provenance. It then signs the \`release-signing.json\` inventory itself.
- The release assets include the manifest, checksum, SBOM, \`release-signing-evidence.tar.gz\`, and its SHA-256 sidecar. The archive contains the inventory, inventory signature sidecar, all Cosign bundles, provenance statement, and referenced artifacts.
- After publishing, the workflow downloads the archive again, checks its checksum, extracts it, and performs offline verification of the inventory, each artifact signature, source SHA, SBOM digest, and provenance.
- Existing releases without a signing archive are reported explicitly as **legacy unsigned**. Their tag, manifest, checksum, and OCI digest are verified, but no asset is changed, retroactively signed, or relabeled as signed. If a signing archive exists but its checksum or signature verification fails, the workflow fails closed.

### Firmware matrix

- The \`build\` job has no \`id-token: write\` or \`attestations: write\` permission. Pull-request builds therefore produce CI-only \`firmware-build-*\` artifacts and never request an OIDC token or emit production signatures.
- A separate \`sign\` job runs only for non-PR executions on \`refs/heads/main\`. It downloads the exact build artifact, checks out the same source SHA, re-verifies the build manifest, SBOM license policy, Grype report, and supply-chain evidence, then obtains the OIDC identity.
- The signing job creates a profile-scoped inventory covering the firmware binaries, build manifest, SBOM, license notices, and provenance; signs each declared artifact and the inventory; verifies the signatures and provenance; writes \`SHA256SUMS\`; and uploads a separate \`firmware-signed-*\` artifact with a GitHub build-provenance attestation.
- Each profile disposition explicitly preserves \`physical_status: UNVERIFIED\`. A successful compile and signature do not establish device installation, HIL, secure-boot, or physical acceptance. The unsigned build artifact is an intermediate CI input, not a release candidate.

### Workflow helper commands

Create and verify a product release inventory:

\`\`\`sh
RELEASE_SIGNING_MODE=keyless \
python -m tools.release_signing.workflow product \
  --release-manifest release-manifest.json \
  --sbom image.sbom.spdx.json \
  --image "ghcr.io/mojtaba-arvin/health-monitoring-helmet@sha256:<64-hex-digest>" \
  --output-dir release-signing

python -m tools.release_signing.workflow verify \
  --manifest release-signing/release-signing.json \
  --signature release-signing/release-signing.json.signature.json \
  --source-sha "$SOURCE_SHA" \
  --repository "$GITHUB_REPOSITORY"
\`\`\`

Create a profile-scoped firmware inventory from a verified \`build-manifest.json\`:

\`\`\`sh
RELEASE_SIGNING_MODE=keyless \
python -m tools.release_signing.workflow firmware \
  --build-manifest dist/<profile>/build-manifest.json \
  --output-dir dist/<profile>/signed
\`\`\`

For tests, set both \`RELEASE_SIGNING_MODE=test\` and \`RELEASE_SIGNING_TEST_MODE=1\`. Test-only records cannot pass production manifest validation or the offline production verifier.

The existing firmware OTA Ed25519 trust chain and anti-rollback policy are unchanged. Signed CI artifacts do not imply firmware secure-boot, HIL, or physical acceptance.
