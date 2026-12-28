# Product versioning and release policy

## Product and version identity

This repository publishes one product: the Amin-Negar (سامانه ایمن‌نگر) occupational safety monitoring platform. Its product version is independent of telemetry protocol, schema, firmware profile, driver, and database schema versions; those contracts retain their own version identities.

- **Canonical version source:** root `VERSION`, containing exactly `MAJOR.MINOR.PATCH[-PRERELEASE]` without a leading `v`.
- **Mirrored package metadata:** `pyproject.toml [project].version`. CI validates the PEP 440 equivalent of the canonical SemVer value: `0.2.0-dev.3` maps to `0.2.0.dev3`, `0.2.0-alpha.1` to `0.2.0a1`, `0.2.0-beta.1` to `0.2.0b1`, and `0.2.0-rc.1` to `0.2.0rc1`. Stable versions are identical. CI rejects any mismatch.
- **Git tag:** `v` + canonical version, for example `v0.1.0`.
- **Runtime/container identity:** OCI labels `org.opencontainers.image.version` and `org.opencontainers.image.revision`, plus `org.opencontainers.image.source`.
- **Release record:** GitHub Release in this repository, with title exactly equal to its tag, plus a release-manifest asset that records source SHA, OCI digest, platform, and channel.

The product version does not replace independent protocol/schema/firmware version fields.

## Semantic Versioning

Use SemVer 2.0.0 with a leading `v` on Git tags:

- **MAJOR:** incompatible product-level operator, configuration, persistence, or public integration contract change.
- **MINOR:** backward-compatible capability addition.
- **PATCH:** backward-compatible defect, security, or documentation correction.
- **Pre-release:** `-dev.N`, `-alpha.N`, `-beta.N`, or `-rc.N`; never promoted by relabeling an existing tag.

This project is in the 0.x public-preview series. It does not promise a stable public API or data migration compatibility across MINOR versions. Consumers must pin an exact version or digest for controlled deployments. A 1.0.0 decision requires explicit public-contract review and migration guarantees; it does not imply medical certification, physical-hardware acceptance, or clinical validation.

Never reuse, move, or force-update a published tag. A correction requires a new version. Configure a GitHub tag ruleset for `refs/tags/v*` that restricts updates and deletions while permitting creation by the release workflow; the workflow itself never force-pushes a tag. Versioned OCI tags identify the release channel; the immutable OCI digest recorded in the release manifest is the canonical artifact identity. The `stable` tag is a convenience pointer to the most recently verified stable release, not a reproducible pin.

## Publication destinations

| Deliverable | Canonical destination | Policy |
|---|---|---|
| Source | Git commit and protected `vX.Y.Z` tag | Tag resolves to the exact release commit. GitHub source archives are generated from that tag. |
| Release announcement | GitHub Releases | One Release per tag; title equals tag; notes come from the matching CHANGELOG section. |
| Runnable application | GHCR: `ghcr.io/mojtaba-arvin/health-monitoring-helmet` | Publish exact SemVer tag, major/minor convenience tags for stable versions, `stable`, and `sha-<full-commit>`; record digest. |
| SBOM and provenance | OCI image attestations | Buildx emits SBOM and max-mode provenance with the published image. |
| Release metadata | GitHub Release assets | Attach `release-manifest.json` and its SHA-256 checksum. |
| Language package registries | Not applicable | This repository is distributed as an application container, not a published Python/Rust library. |
| Binary downloads | Not applicable | No standalone desktop/mobile or firmware binary is currently offered as a user download. |

The initial OCI target is `linux/amd64`. Do not advertise additional platforms until each has its own build and smoke-test evidence. GHCR package visibility follows the package's configured visibility; the release workflow does not silently change package access settings.

## Release transaction and gates

1. A release change updates `VERSION`, `pyproject.toml`, and the matching dated `CHANGELOG.md` section in a reviewed pull request.
2. Exact-head PR checks must pass, including unit tests, documentation validation, and the container build/offline smoke test.
3. After merge, the `main-guard` push audit must succeed for the exact current `main` commit. The release workflow listens only for a successful `main-guard` run whose source event was a push to `main`; it independently rechecks that the audited SHA is still the current main head.
4. The release workflow validates SemVer syntax, version-file/PEP 440 package-metadata equality, tag equality, and a non-empty dated changelog section. Locally, run `python tools/release_metadata.py validate --tag v$(cat VERSION)` and `python3 -m unittest discover -s tests -p test_release_metadata.py -v`.
5. The workflow creates an annotated `vVERSION` tag on that exact main commit. It never force-updates a tag; an existing tag pointing elsewhere is a hard failure.
6. It builds and smoke-tests the release image, publishes versioned OCI tags with SBOM/provenance, and records the image digest.
7. It creates a GitHub Release whose title equals the tag and whose notes are the matching changelog section. The release manifest and checksum are attached.
8. The workflow reads back the tag target, Release title/tag/prerelease status, attached assets, and published OCI digest before reporting success.

A successful merge, tag creation, image push, or Release API response alone is not proof of a complete release. The release is complete only after all required destinations have been read back and verified.

## Recovery, rollback, and support

- If the tag exists at a different commit, never move or recreate it. Verify the existing Release manifest against the tag's commit and verify the OCI digest; treat a complete matching release as an idempotent no-op. If the tag has no matching Release or its manifest is inconsistent, fail closed and resolve with a new version.
- If image publication succeeds but GitHub Release publication fails, preserve the image digest and tag. Reconcile the incomplete transaction; do not overwrite a published version tag or claim completion.
- Roll back deployments by selecting a previously verified image digest or version. Do not use a mutable alias as a rollback pin.
- The current stable release is the supported application line. Security corrections are prioritized for the current stable release; older 0.x versions are best-effort and may require upgrading to the current release.
- The 0.x series does not promise data-schema migration compatibility across MINOR releases. Back up the persistent `helmet-data` volume before upgrades and retain a tested restore point.
- A release or deployment is not evidence of physical sensor support, HIL, physiological validity, regulatory compliance, or safety certification.
