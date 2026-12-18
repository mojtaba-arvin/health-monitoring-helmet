# Changelog

All notable product changes are documented here. This project follows the versioning and publication policy in [docs/release/versioning.md](docs/release/versioning.md). Product releases use Semantic Versioning; Git tags, GitHub Releases, and OCI images are bound to the same source commit.

## [0.1.0] - 2026-12-18

### Added
- Initial versioned public-preview distribution of the software-only Health Monitoring Helmet platform.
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
