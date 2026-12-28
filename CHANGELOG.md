# Changelog

## [0.1.3] - 2026-12-19

### Added
- Incident-scoped responder roster and atomic same-site handoff with authenticated actor and recipient audit identity.
- Recipient-bound in-app handoff notifications and safe idempotent retry after reassignment.
- Responder team activity timeline and provisioned-recipient selection in the phone-first PWA.
- Cursor-expiry recovery with an explicit retained-event snapshot and restart-safe resume behavior.

### Changed
- Align the product, Python package and default OCI image build version at 0.1.3.
- Show the authenticated actor and receiving responder in the authorized team activity history.

### Fixed
- Revoke the former responder's incident and notification-history access immediately after handoff.
- Preserve recipient identity during offline retries and surface stale or revoked-assignment updates as visible conflicts.

### Known limitations
- Physical sensor integration, target firmware and HIL acceptance remain separate; this release makes no clinical or emergency-dispatch claim.
- Notification delivery remains provider-neutral and is not proof of receipt by an external emergency service.

All notable product changes are documented here. This project follows the versioning and publication policy in [docs/release/versioning.md](docs/release/versioning.md). Product releases use Semantic Versioning; Git tags, GitHub Releases, and OCI images are bound to the same source commit.

## [0.1.2] - 2026-12-19

### Added
- Source-free Docker run installation guide with backup, restore, update, diagnostics, reset and uninstall procedures.
- BME280 metadata in the native resolver catalog shipped inside the OCI image.
- A local central HTTPS service with persistent CA/server/Gateway TLS identity and a deterministic synthetic mTLS uplink.
- Role-scoped operator incident routing, audit history, notification outbox and responder workflows.
- A phone-first installable responder PWA with offline-safe updates, conflict handling and scoped acknowledgement receipts.
- Dashboard live telemetry streaming with bounded replay, Last-Event-ID resume, freshness states and simulated-source labeling.
- Central SQLite state and synthetic cursor markers in backup/restore while preserving the original local identity bundle.

### Changed
- Container smoke acceptance now verifies all three bundled resolver entries, including the BME280 environmental driver metadata.
- Align the product, Python package and default image build version at 0.1.2.
- Bundle the central service, synthetic uplink and OpenSSL TLS bootstrap tooling in the source-free OCI image.
- Keep browser connections restricted to same-origin assets and the configured central API origin.

### Known limitations
- BME280 remains HOST_TESTED metadata only; target firmware, physical integration and HIL acceptance are not claimed.
- The image contains resolver metadata, not dynamically executable driver plugins or firmware blobs.

## [0.1.1] - 2026-12-18

### Added
- Versioned profile and driver support catalog served from the OCI image at `/v1/hardware/catalog`.
- Bilingual Dashboard maintenance workflows for diagnostics, logs, backup, restore, update, reset and uninstall.

### Changed
- Runtime Python image moved to Debian Trixie and image builds pull the current base.
- Container CI scans OS and library vulnerabilities with a time-bounded acceptance policy.

### Fixed
- Backup archives no longer include SQLite WAL sidecars.
- Restore validates database schema versions and preflights supported migrations on staged copies before replacing live data.
- Container smoke tests require clean SIGTERM exit and validate catalog, backup, restore and replay behavior.

### Security
- CRITICAL and fixable HIGH image vulnerabilities block acceptance. Unfixed HIGH findings require exact issue-backed exceptions expiring within 30 days; see [vulnerability policy](docs/security/VULNERABILITY-POLICY.md) and [tracking issue #792](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/792).

### Known limitations
- The catalog contains software metadata and non-production example, compile-only and simulator profiles; no physical sensor assembly is supported or HIL-accepted.
- Temporary unfixed HIGH findings remain tracked in issue #792 and must be re-scanned and resolved or renewed before expiry.
- This remains a software/research preview, not a certified medical device.

## [0.1.0] - 2026-12-18

### Added
- Initial versioned public-preview distribution of the software-only Amin-Negar (سامانه ایمن‌نگر) occupational safety monitoring platform.
- Docker/OCI installation through GitHub Container Registry, including a local synthetic demonstration dashboard.
- Guided operator-first dashboard with English as the default language and Persian as an optional language.
- Version-bound OCI image metadata, SBOM, build provenance, and a release manifest.

### Changed
- The default operator experience starts with the synthetic demo rather than engineering diagnostics.
- Release identity is defined by a canonical `VERSION` file and synchronized Python package metadata.

### Known limitations
- This is a research and engineering preview, not a certified product or medical device.
- Synthetic records are not human measurements and do not establish physiological accuracy or safety performance.
- Real sensor hardware, physical acceptance, HIL, clinical validation, and production deployment are not claimed.
- The initial OCI distribution targets `linux/amd64`; other architectures are not advertised.
- Public APIs and data contracts may change during the 0.x preview series.
