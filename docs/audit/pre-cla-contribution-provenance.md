# Pre-CLA contribution provenance inventory

**Status:** Preliminary inventory; rights basis and relicensing authority remain unverified  
**Audit date:** 2026-12-06  
**Repository baseline:** `main` at `c45c64bdf0b085096e2218f8f5c2737eb69be6b7`  
**Canonical task:** [Issue #360](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/360)

## Executive disposition

The reachable `main` history and pull-request metadata show one human contributor account, `mojtaba-arvin`, and one automation-authored evidence PR. This establishes an account-level provenance starting point; it does **not** establish whether any contribution was created within employment, assigned to an entity, derived from confidential work, or otherwise subject to third-party rights.

Until those questions and the package-license inconsistencies below are resolved:

- Do not offer pre-CLA contributions under alternative, commercial, proprietary, or other additional terms.
- Do not treat `CLA.md` version 1.0 as retroactive.
- Preserve third-party dependency, standards, vendor, and asset licenses.
- Do not infer employer/entity permission from the GitHub author account or repository ownership.

This is a technical inventory, not a legal opinion or a completed rights clearance.

## 1. CLA boundary and history inventory

The prospective CLA process was introduced by [PR #359](https://github.com/mojtaba-arvin/health-monitoring-helmet/pull/359), merged at **2026-12-04 03:28:54 UTC**. The merge commit is `757e6343b43a9c9210bd9584d3f3e01469183955`; the PR head was `981cf1704dea291de81f48b636f353320141cf43`. The CLA file's history contains that introduction; no earlier `CLA.md` version is recorded.

GitHub's reachable `main` commit history at the audit baseline contains **143 commits**:

| Period | Count | GitHub author account |
|---|---:|---|
| Before the CLA-introduction commit | 132 | `mojtaba-arvin` |
| CLA-introduction merge commit | 1 | `mojtaba-arvin` |
| After the CLA-introduction commit | 10 | `mojtaba-arvin` |

All 143 commit records resolve to the same GitHub author account. The repository's 224 pull-request records (three API pages) show 223 PRs authored by `mojtaba-arvin` and one automation-authored PR, #373, by `github-actions[bot]`. PR #373 is an evidence-generation proposal, not an additional human contributor. No other human GitHub account was identified in the inspected main history or PR metadata.

**Coverage boundary:** these counts describe the history reachable from the audited `main` SHA and PR metadata. Unmerged branch contents are not included in the 143-commit count; their transfer and provenance remain tracked separately by [Issue #356](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/356).

### CLA history and current merge policy

The historical introduction of `CLA.md` version 1.0 is recorded as provenance context. Issue #401 was merged on 2026-12-09 and removed the mandatory per-contributor CLA acceptance comment as a repository merge condition. This audit does not require a CLA acceptance statement or use one as a PR gate.

No pre-CLA contribution is treated as having received a retroactive license grant. GitHub account identity, commit authorship, repository ownership, and removal of the acceptance gate do not establish copyright ownership, employment scope, entity assignment, or third-party rights. Those rights questions remain separate from the repository's merge policy.

## 2. Material and provenance inventory

| Material class | Observed evidence | Rights/provenance disposition |
|---|---|---|
| Pre-CLA human-authored project work | 132 main-history commits attributed to `mojtaba-arvin` before the CLA-introduction commit | Original author account is identified; copyright ownership, employment scope, entity assignment, and third-party derivation are **UNVERIFIED**. Exclude from alternative/commercial relicensing until documented. |
| Post-CLA project work | 10 later main-history commits, all attributed to the same account | The repository no longer requires a per-contributor CLA acceptance comment. Do not infer ownership, employment scope, or entity authority from commit metadata; separate rights obligations remain. |
| CLA/licensing policy change | PR #359 and merge commit above | Policy/template material; does not grant retroactive rights over earlier work. |
| Automation-generated evidence | `evidence/runs/` contains run manifests, reports, and test inventories, including M1 runs `46863264729` and `47263788501` and M2 protocol run `46973802445` | Treat as generated evidence with source/run provenance, not as an independent human contributor. Preserve the source commit, workflow/run identity, and upstream data terms. Do not use generated output to expand project rights over its inputs. |
| Direct third-party software dependencies | `crates/helmet-proto` pins `chacha20poly1305 = 0.10.1`; `firmware/Cargo.toml` pins `cortex-m 0.7.7`, `cortex-m-rt 0.7.5`, `defmt 1.0.1`, `defmt-rtt 1.0.0`, `embassy-executor 0.9.1`, `embassy-nrf 0.8.0`, `embassy-time 0.5.0`, `embassy-time-driver 0.2.1`, `embassy-time-queue-utils 0.3.0`, `embassy-usb-driver 0.2.0`, and `panic-probe 1.0.0` | External packages, not project-authored contributions. Preserve each upstream license and notice. A complete transitive dependency license inventory has **not** been performed. |
| Python dependencies | Root `pyproject.toml` declares no runtime dependencies | No direct third-party Python runtime package is declared there; this does not audit development tools or external build environments. |
| Vendor/standards research | ADRs link to official Nordic, ADI, TDK, Vishay, privacy, and standards sources | References are not project-owned source material. Preserve source terms and attribution; any copied excerpt or asset requires separate review. |
| Vendored/media material | A structural scan of the 266-entry main tree found no `vendor/`, `third_party/`, `third-party/`, or `external/` directory and no PDF, image, archive, ELF, HEX, UF2, or other scanned binary asset | No such vendored/binary material was identified by this scan. This is not proof that every text excerpt or generated file has been provenance-reviewed. |
| Hardware design source | `LICENSES/README.md` says no complete hardware-design source directory is currently designated under CERN-OHL-S-2.0; the scanned tree contains no schematic/PCB/CAD design files | No current design source is asserted to be covered by CERN-OHL-S-2.0. Do not apply that license to unrelated firmware, HIL, or research documents. |

## 3. License metadata requiring reconciliation

The repository policy in `LICENSES/README.md` states MPL-2.0 for software, CC-BY-4.0 for original documentation, CERN-OHL-S-2.0 only for explicitly designated hardware design source, and the original terms for third-party material.

The inspected package metadata is not fully consistent with that policy:

| Path | Declared license | Observation |
|---|---|---|
| Root `Cargo.toml` and `crates/helmet-core`, `helmet-hal`, `helmet-proto`, `helmet-py` | MPL-2.0 (workspace-inherited) | Consistent with the software default. |
| Root `pyproject.toml` | MPL-2.0 | Consistent with the software default. |
| `firmware/Cargo.toml` | Apache-2.0 | Differs from the repository's stated MPL-2.0 software default. Confirm whether this is an intentional separate license or a metadata error; do not silently change or override it. |
| `hil/Cargo.toml` | UNLICENSED | Differs from the repository's stated software default and leaves the HIL crate's redistribution status unclear. Resolve explicitly before representing it as generally licensed. |

These declarations require a maintainer decision and, where ownership or relicensing is involved, qualified legal review. This audit does not change any license declaration.

## 4. Unresolved rights questions and required actions

1. **Employer/entity ownership:** the public Git history cannot establish whether any of the 132 pre-CLA commits were created within employment, using employer resources, under an assignment, or on behalf of another entity. The maintainer must confirm the rights basis or obtain separate written entity authorization.
2. **Third-party derivation:** no vendored source directory or binary asset was found, but the complete source/text review is not finished. Review any copied snippets, standards excerpts, generated fixtures, and externally sourced content before making broader rights claims.
3. **Dependency licenses:** generate and review a complete direct and transitive license inventory from the locked dependency graph. Preserve upstream licenses; do not imply those packages are covered by the project's CLA.
4. **Package-license consistency:** resolve the `firmware` Apache-2.0 and `hil` UNLICENSED declarations against the repository license map through an explicit, reviewed decision.
5. **Unmerged work:** complete the branch/content provenance reconciliation in Issue #356 before treating this main-history inventory as a complete repository-wide contribution inventory.
6. **Written permissions:** where material is employer-owned, entity-owned, third-party, or otherwise not covered by the maintainer's rights, obtain the appropriate written permission or explicitly exclude/isolate/remove it. Do not publish private contact details or confidential agreements in this repository.

## 5. Current decision

**Alternative/commercial relicensing status: NOT CLEARED.** The current evidence identifies the main-history contributor account and material classes, but does not establish employer/entity ownership, complete dependency licensing, or complete branch-level provenance. Existing project and third-party license notices remain in force. No retroactive CLA coverage, additional license grant, or commercial relicensing authority is asserted.

This document should be updated only when new primary evidence is obtained. It must not be used as a substitute for a written rights confirmation or jurisdiction-specific legal review.
