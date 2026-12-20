# Software supply-chain policy

## Scope and evidence

The repository scans three distinct software surfaces:

- OCI image: Syft emits an SPDX 2.3 SBOM for the exact locally built image; Trivy and Grype scan it. The evidence manifest binds the source SHA, image-config digest, SBOM SHA-256 and scan-report SHA-256.
- Firmware build bundles: the profile build emits a locked Cargo SPDX SBOM, exact artifact hashes, profile/toolchain/lockfile provenance and a third-party notice bundle. Grype scans each profile SBOM. The bundle evidence binds the exact source SHA and build-manifest digest.
- Source dependencies: the source file inventory is emitted separately by pinned Syft; a package-level SPDX SBOM is generated from Cargo metadata for the root and firmware workspaces, including dependency relationships and package URLs. License policy and Grype scan the Cargo SBOM. The OCI SBOM covers installed Python and operating-system runtime dependencies. The OCI SBOM covers the installed Python and operating-system runtime dependencies. The source evidence manifest binds the Git tree SHA, SBOM digest and scan-report digest.

Buildx SBOM and provenance remain enabled for immutable OCI releases. A successful software scan or simulator build is not physical, clinical, safety, regulatory or certification evidence.

## Pinned tooling

- Syft action: anchore/sbom-action commit dfcb83b97731532d72be422cbc51ee64adb6fd56, Syft v1.58.0 (source file inventory and OCI image inventory).
- Grype action: anchore/scan-action commit 11983a512817154c80a9db660c1a184be7513ed6, Grype v0.124.0.
- Trivy action and binary remain pinned in container-image.yml; do not replace them with mutable tags or unpinned versions.
- GitHub Actions are pinned to immutable commit SHAs.

## Vulnerability policy

- CRITICAL findings always block.
- HIGH findings with an available fix block and must be upgraded.
- Unfixed HIGH findings require an exact package/CVE exception with a repository Issue, rationale and expiry no more than 30 days away.
- Exceptions are scoped to a scan surface. Unused, expired, malformed, duplicate or overlong exceptions fail.
- Lower-severity findings remain in the machine-readable report for review.
- Never suppress findings with broad ignore rules, scanner exclusions or fabricated fixed versions.

## License policy and notices

security/license-policy.json is the allowlist for SPDX identifiers and SPDX exceptions. NOASSERTION, NONE, unlisted licenses, and LicenseRef identifiers fail unless an exact, time-bounded package exception is added with an Issue and rationale. License expressions are evaluated token-by-token; an OR expression is acceptable only when every offered license is on the allowlist. Non-SPDX vendor aliases require a separate exact-package mapping with an authoritative source URL and rationale; they are not added to the SPDX identifier allowlist. The NIST-PD mapping is limited to the three listed NIST FIPS source packages and is grounded in NIST's publication copyright policy. The RFC 10024 ScanCode LicenseRef remains a 30-day, issue-backed exception until the precise package contents and required IETF notice are verified.

Firmware bundles copy every declared Cargo license_file and conventional upstream LICENSE/COPYING/NOTICE files that exist, and record each copied file's SHA-256 in THIRD_PARTY_NOTICES.json. A declared but missing license_file fails the build. The project's root MPL license and LICENSES/README.md are included. The OCI runtime uses the Wolfi Python 3.11 base to preserve the repository's pinned Python runtime; the public Chainguard Python 3.11 tag is unavailable. The image consolidates base OS license/copyright files under `/usr/share/licenses/third-party`, retains Python dependency distribution metadata and notices in `/opt/python`, and includes the project license map. The allowlist explicitly includes the runtime's GPL/LGPL, PSF, NIST-PD, bzip2, SQLite blessing and GCC-exception identifiers. The only temporary non-SPDX exception is the exact empty `PQC-RFC-10024` Wolfi metapackage, scoped only to the `container-image` SBOM, tracked by Issue #975 and expiring 2027-01-19. SBOM license exceptions are scope-bound so an image-only exception cannot silently affect source or firmware SBOMs.

Do not remove or rewrite upstream notices. A package without a redistributable license or verifiable source remains untrusted and must not be activated. The allowlist is an engineering gate, not a legal opinion.

## Dependency update policy

Dependabot is the single automated updater for Cargo (root and firmware workspace), pip, Docker and GitHub Actions. It runs weekly. Patch/minor version updates may be grouped within each ecosystem; security updates remain individually actionable and are not delayed by version-update groups. No dependency update is auto-merged.

Every update PR must pass the same repository CI, source SBOM/license check, Grype vulnerability scan, container scan when the image changes, and firmware matrix build/scan when Cargo or firmware files change. Runtime, cryptographic, firmware, toolchain and security-sensitive dependencies require human review. Unsupported ecosystems and vendor toolchains remain manually pinned and reviewed; Dependabot coverage must not be inferred for them.

## Retention and trust boundaries

SBOMs, scan reports and evidence manifests are uploaded as 30-day Actions artifacts. They are verifiable transfer evidence, not a permanent archive. Release provenance is bound to the immutable source commit and OCI digest. No live credentials are stored in the repository.
