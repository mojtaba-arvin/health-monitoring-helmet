# Pre-CLA contribution provenance and rights disposition

**Audit date:** 2026-12-11  
**Audited baseline:** `main` at `acab277b3ae3b5a20709f7330eb2caf27f84c6ef`  
**Status: NOT CLEARED — PRE-CLA MATERIAL EXCLUDED**

## Executive disposition

This is a bounded repository-history and path-provenance inventory. It is **not** a legal opinion, proof of authorship, rights clearance, or a grant of rights. GitHub account attribution, repository ownership, and the prospective CLA do not establish whether pre-CLA work was created within employment, assigned to another entity, copied from third parties, or otherwise encumbered.

Until a documented rights basis is supplied for a specific item, **all pre-CLA material in this inventory is excluded from alternative/commercial licensing or offers**. Third-party dependencies and externally sourced material remain governed by their upstream terms. No existing license or notice is changed by this audit.

## Mainline history snapshot

| Measure | Current result |
|---|---:|
| Mainline commits | 169 |
| Commits preceding the CLA-introduction commit | 132 |
| CLA-introduction commit | `757e6343b43a9c9210bd9584d3f3e01469183955` |
| Commits after CLA introduction | 36 |
| Pull requests in repository history | 256 |
| PR author metadata: `mojtaba-arvin` | 254 |
| PR author metadata: automation accounts | 2 (#373, #427) |
| Main tree entries | 366 |
| Current remote branches | `main` only |
| Open pull requests | 0 |
| Queued or in-progress workflow runs | 0 |

All 169 mainline commits are attributed by GitHub metadata to `mojtaba-arvin`. This is account-level metadata only; it is not evidence of copyright ownership or the absence of employer/entity claims.

## Pre-CLA commit/path inventory

The inventory covers all 132 commits before the CLA-introduction commit. It contains **669 commit/path change records across 202 unique paths**. The 202 unique paths exactly match the GitHub compare API file count for the initial-root-to-CLA-introduction range; no commit had 300 or more file changes, and no path record was missing. Each JSONL record identifies the exact commit SHA, authored date, GitHub author login, commit subject, path, change status, additions/deletions, a conservative path classification, and an explicit alternative/commercial exclusion.

Classification counts (path-based triage):

| Classification | Records |
|---|---:|
| Project-authored software; account attribution only | 356 |
| Project documentation; external-source review required | 208 |
| Generated evidence/output | 30 |
| Third-party dependency metadata | 4 |
| Unclassified; manual review required | 71 |

Every record carries `EXCLUDE_PENDING_DOCUMENTED_RIGHTS_BASIS`. No row is marked as commercially cleared. The 71 unclassified records are deliberately not inferred to be project-owned. Documentation records are not treated as original merely because they are in this repository; copied excerpts, citations, and externally sourced material require separate review.

### Machine-readable inventory

The manifest records the exact baseline, history boundary, chunk blob IDs, counts, classifications, and limitations: [pre-CLA inventory manifest](pre-cla-contribution-provenance-manifest.json).

JSONL chunks (132 commits total):

- [Chunk 001](pre-cla-contribution-provenance.jsonl) — 17 commits, 172 records
- [Chunk 002](pre-cla-contribution-provenance-002.jsonl) — 18 commits, 102 records
- [Chunk 003](pre-cla-contribution-provenance-003.jsonl) — 18 commits, 124 records
- [Chunk 004](pre-cla-contribution-provenance-004.jsonl) — 18 commits, 81 records
- [Chunk 005](pre-cla-contribution-provenance-005.jsonl) — 18 commits, 51 records
- [Chunk 006](pre-cla-contribution-provenance-006.jsonl) — 18 commits, 57 records
- [Chunk 007](pre-cla-contribution-provenance-007.jsonl) — 18 commits, 64 records
- [Chunk 008](pre-cla-contribution-provenance-008.jsonl) — 7 commits, 18 records

The records include historical additions, modifications, and deletions. The inventory is reproducible from the exact commit SHAs and GitHub commit-detail file lists in the manifest; it does not include source contents or claim that a path-based classification is a legal determination.

## Current tree and dependency observations

- The 366-entry main tree contains no `vendor/`, `third_party/`, `third-party/`, or `external/` source directory and no obvious binary/media asset paths under the scanned extensions. This is a structural scan, not a byte-level or content-level review.
- The root Cargo workspace declares `MPL-2.0`; `firmware/Cargo.toml` declares `Apache-2.0`; `hil/Cargo.toml` declares `UNLICENSED`; and the Python package declares `MPL-2.0` with optional `pyarrow==20.0.0`.
- `LICENSES/README.md` describes MPL-2.0 for software, CC-BY-4.0 for documentation, and CERN-OHL-S-2.0 only for explicitly marked hardware sources. These package and policy declarations are not silently normalized by this audit.
- Direct dependencies include cryptographic, Cortex-M, Embassy, defmt, and optional PyArrow packages. A complete transitive dependency license inventory was not performed. Preserve each upstream license and notice; do not assume project ownership of dependencies.

## CLA and rights interpretation

The repository CLA is optional and prospective. It does not retroactively grant rights to earlier contributions, and no per-PR acceptance comment is required or inferred. A GitHub author login, a merge, or repository administration does not establish employment ownership, entity assignment, or permission to relicense.

No employer/entity ownership is affirmatively inferred from the public repository metadata. Any contribution that may have been created under employment, assigned to an entity, copied, generated from externally governed inputs, or derived from third-party material remains excluded until documentary evidence resolves the rights basis.

## Closed, unmerged historical work — separate from mainline inventory

These PRs are closed unmerged, their head refs are absent, and their unique files are not present on current `main`. Their commit objects and diffs remain available through the PR records. They are not silently discarded or treated as merged:

| PR | Unique file | Linked issue / gate | Disposition |
|---|---|---|---|
| #368 | `docs/adr/0010-hardware-selection.md` | #79 / M4 entry #78 | Preserve in PR history; do not recreate or merge before M4 entry is accepted. |
| #378 | `docs/adr/0009-privacy-retention.md` | #73 / M3 entry #72 | Preserve in PR history; do not recreate or merge before M3 entry is accepted. |
| #379 | `tests/test_privacy_retention.py` | #361 / M3 entry #72 and final ADR | Preserve as dependent test work; do not merge before the ADR and M3 gate. |
| #390 | prior version of this report | #360 | Superseded by this refreshed current-main inventory and its machine-readable records. |

Issue #356 is the active reconciliation record for these historical closed-unmerged changes. The #368/#378/#379 content remains gated by M3/M4 dependencies; no branch ref exists to delete. The current-main refresh branch for #360 transfers the independently actionable audit work without reviving stale branch heads.

## Explicit limitations

1. The inventory does not establish whether any pre-CLA contribution belongs to an employer or another entity; all such rights are marked unverified and excluded.
2. Path classification is conservative triage. No exhaustive line-by-line similarity/copying review of all documentation was performed.
3. No complete transitive dependency license inventory was performed; upstream terms remain controlling.
4. No legal opinion, commercial licensing clearance, physical hardware acceptance, or production acceptance is provided.

## Completion condition

This bounded audit is complete only as an **exclusion-based provenance inventory**: every recorded pre-CLA commit/path change has an explicit non-clearance disposition, and no alternative/commercial rights claim is made. If documentary rights evidence becomes available later, reopen the relevant item and update only the affected records; do not retroactively infer clearance from this report.