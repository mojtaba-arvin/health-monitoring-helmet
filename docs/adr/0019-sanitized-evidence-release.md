# ADR 0019: Manual publication of sanitized evidence through GitHub Releases

- Status: Accepted
- Date: 2026-11-28
- Deciders: Repository owner-authorized engineering agent under Issue #85
- Related: ADR 0016, ADR 0018, M5-ENTRY (#82), M5-ETHICS (#83), M5-PREREG (#84)

## Context

The project needs a reproducible way to distribute small sanitized derived evidence without treating GitHub Releases as archival or immutable storage. The release workflow must be separate from experiment execution, manually invoked, least-privilege, and fail closed on invalid or incomplete evidence.

ADR 0018 permits implementation and CI verification of this T1 infrastructure before M5 entry, but it does not permit publication before the runtime milestone gate.

## Decision

Implement a manual-only, main-branch GitHub Actions workflow with two jobs:

1. A read-only validation job checks the exact source SHA, manifest, evidence index, file hashes/sizes, asset allow-list, content scan, and applicable milestone/external approval states.
2. A separate publisher job repeats the complete validation and receives contents: write only for creating the Release and uploading the validated assets.

The workflow accepts a full source SHA, an indexed manifest path, and a constrained release tag. The source SHA must be in main history and match both the manifest and evidence index. The manifest must be indexed with a successful run. Failed, cancelled, skipped, and incomplete runs remain in the evidence index but cannot be released.

Only small text assets (.json, .md, .txt) classified as sanitized-metadata, derived-summary, or test-report may be uploaded. Every artifact must have a matching SHA-256 and byte count. The publisher rejects raw recordings/datasets, personal identifiers, credentials, tokens, private keys, non-redistributable datasets, non-successful runs, incomplete inventories, and failed claims gates.

Every publication requires M5-ENTRY (#82) to be closed. Simulation/physiological or confirmatory evidence additionally requires M5-ETHICS (#83) and M5-PREREG (#84) to be closed, plus protocol/version and timestamp provenance. The corresponding issue closures represent evidence-backed milestone/external prerequisites; no owner yes/no or delegated-attestation ceremony is required.

The Release contains the original manifest, allow-listed artifacts, a generated sanitized metadata summary, and SHA256SUMS. Release notes identify the exact source SHA, manifest hash, protocol/version where applicable, classifications, and checksums. They explicitly state that GitHub Release assets are distribution copies, not immutable backups.

## Alternatives considered

1. Publish automatically from experiment execution. Rejected because publication must be a separate explicit action and must not run when experiments fail or produce incomplete evidence.
2. Upload all workflow artifacts. Rejected because Actions artifacts may contain raw logs or intermediate data and do not provide the required manifest allow-list.
3. Use GitHub Releases as the only evidence archive. Rejected; Releases are not immutable backups and do not replace the indexed repository evidence or a separately approved backup destination.
4. Block implementation of the workflow until M5-ENTRY. Rejected by ADR 0018; implementation is safe before M5, while the runtime publication gate remains mandatory.

## Consequences

- The workflow is manually triggered on main only and never executes experiments.
- Validation and publication are separated by least-privilege job permissions and repeated validation.
- Release tags are unique and constrained; an existing tag or Release is never overwritten.
- The release validator and tests are the executable allow-list and sensitive-content boundary.
- No Release is published by this implementation PR.
