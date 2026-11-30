# M5 paper-freeze and publication decision packet

- Task: M5-PAPER
- Issue: #87
- Repository baseline: `main` at `ac1bdd7670fc24ff72f4c29e743f932f88c05332` (2026-11-30 snapshot)
- Packet state: **PREPARATION ONLY — NOT FROZEN — NOT APPROVED FOR PUBLICATION**
- Scientific validation state: **BLOCKED / NOT ESTABLISHED**
- External publication or DOI action: **NOT AUTHORIZED**

This packet records the current evidence boundary and the decisions/evidence still required. It is not a manuscript, final claim registry, result table, figure, DOI deposit, or owner approval.

## 1. Executive decision

**Decision: DO NOT FREEZE OR PUBLISH.**

The current repository contains no indexed schema-v2 experiment manifest, no scientific experiment registered in the experiment registry, no evidence claim registry, no paper/result/figure artifacts, and no DOI archive record. The sole indexed run is M1 core-contract CI provenance (schema v1). It establishes only software implementation verification for the exact tested source SHA; it is not an experiment and cannot support scientific or physiological claims.

No numerical scientific result can currently be admitted. Do not copy values from unit-test fixtures, synthetic examples, simulator output, CI summaries, or test reports into a paper, figure, abstract, or DOI metadata.

## 2. M5 evidence dependency graph

The live plan in `docs/plan/plan.yaml` defines this sequence:

| Task | Dependency | Current evidence/state | Publication consequence |
|---|---|---|---|
| M5-ENTRY | M4-GATE | M4 exit is not established by the current status; M5 entry remains unverified | M5 scientific execution is not admitted |
| M5-ETHICS (#83) | M5-ENTRY | Open, human-gated; ethics, consent, legal basis, data rights and access decision packet is outstanding | No participant-data use or scientific publication permission established |
| M5-PREREG (#84) | M5-ETHICS | Open, human-gated; signed protocol and external timestamp proof absent | No confirmatory protocol freeze or experiment authorization |
| M5-RELEASE-WORKFLOW (#85) | M5-ENTRY | Open; sanitized Release workflow not verified as implemented | No derived-evidence publication route established |
| M5-EXPERIMENT (#86) | M5-PREREG and M5-RELEASE-WORKFLOW | Open, T4 and human-gated; no authorized experiment execution or indexed experiment result is evidenced | No scientific result is available for this paper task |
| M5-PAPER (#87) | M5-EXPERIMENT | Open, T4 and human-gated | This packet is preparatory only; paper freeze is blocked |
| M5-GATE | M5-PAPER | Not satisfied | M5 cannot be accepted |

Issues #83–#87 are currently open. In particular, #83 and #84 require explicit human decisions; #86 prohibits T4 execution until the required prerequisites exist and are approved. This task does not override those dependencies.

### Task contract discrepancies to resolve

- `docs/plan/plan.yaml` additionally declares `docs/proposals/M5-PAPER.md`, while Issue #87 declares `docs/paper/`, `docs/results/`, and `evidence/claims.yaml`. The current PR writes only under `docs/paper/`, which is within the Issue #87 path ownership; the extra plan path should be reconciled before any future work writes `docs/proposals/M5-PAPER.md`.
- The current Issue #87 and plan both name `test_paper_claims_require_evidence_review`; the earlier reported `human_review` / `owner_approval` mismatch is not present in the current snapshots. No acceptance-test rename is needed based on current records.

## 3. Indexed evidence inventory

### Sole indexed run

| Field | Verified value |
|---|---|
| Manifest | `evidence/runs/m1-core-contracts/manifest.json` |
| Manifest schema | v1 |
| Manifest SHA-256 | `4a99c30264471c314a8df97fe9165a0080aa8355bb3eb288ada93bd3683a70b5` |
| Workflow run | `ci-pr`, run `45616560422` |
| Tested code SHA | `4fea87865957bd0c648edcc3202e76eb765cb067` |
| Run conclusion | success |
| Artifact | `evidence/runs/m1-core-contracts/report.md` |
| Artifact classification | `test-report` |

The report documents formatting, clippy, Rust tests, Python tests, evidence validation, result-table consistency, and traceability checks. Its stated scope is implementation verification only. The manifest is schema v1 and has no experiment object, preregistered protocol, dataset provenance, scientific metrics, or reference instrument.

**Admissible use:** engineering provenance and evidence-tooling verification only.

**Not admissible:** HR accuracy, SpO2 accuracy, fall-detection performance, physiological validation, hardware performance, participant outcomes, safety efficacy, or any other scientific result.

### Registry and paper artifacts

- `eval/experiments/registry.json`: schema v1; contains only `m1-baseline` (`just check`, validation level `implementation-verification`). It contains no scientific experiment.
- `evidence/claims.yaml`: absent.
- `docs/results/`: no generated result tables.
- `docs/paper/`: no manuscript, figures, captions, or paper bibliography.
- DOI/archive record: absent; no archive provider or DOI has been selected or approved.

The existing result generator is designed to derive tables from indexed validated schema-v2 experiment manifests and claims. It must not be used to manufacture a non-empty table when there are no eligible claims.

## 4. Claim and methodology boundary

The current accepted algorithm boundary recorded in the M1 status and ADR 0015 is deliberately conservative:

| Subject | Permitted description | Prohibited inference |
|---|---|---|
| Heart rate | Proposed/implemented non-diagnostic, quality-gated trend scope, subject to the applicable approval and later validation | Accuracy, clinical utility, occupational fitness, or validated helmet-site performance |
| SpO2 | Raw optical acquisition and signal-quality handling only; numeric output is deferred | Numeric SpO2 result, calibration, accuracy, or threshold claim |
| Helmet IMU | Generic motion/impact candidates | Confirmed fall classification or validated fall-detection performance |
| Simulator/core CI | Deterministic software implementation behavior for tested inputs | Physiological accuracy, hardware performance, or real-world safety |

The owner decision recorded for the M1 algorithm scope does not establish scientific validation. Numeric physiological/fall thresholds remain unset and disabled. No medical, diagnostic, emergency-response, regulatory-compliance, or worker-performance claim is supported.

## 5. Numerical result admission rules

A numerical value may enter a paper claim or figure only when all applicable checks below are satisfied:

1. It is calculated by a declared, versioned analysis command from source evidence—not typed or copied into manuscript content.
2. The source run is an indexed schema-v2 experiment manifest whose manifest bytes and SHA-256 match the append-only index.
3. The run is successful; the manifest's run ID, source commit SHA, conclusion, protocol identity, configuration, dataset identity/licence/digest, lockfiles, tool versions, runner, seeds, and output artifact hashes validate.
4. The source code SHA is present in main history and matches the claim's code SHA.
5. The experiment is authorized under the required human, ethics, consent, data-rights and protocol gates.
6. The evidence classification matches the result. Simulation/implementation evidence must never be labelled physiological validation.
7. Metric definitions, units, denominators, split strategy, exclusions, uncertainty/confidence intervals, and analysis population are traceable to the approved protocol and source output.
8. The result can be regenerated from the exact retained source evidence and analysis implementation; generated tables/figures pass a stale-artifact check.
9. Any physiological claim additionally has the required human approval, ethics approval, and identified reference instrument in the validated evidence record.
10. The exact paper claim, figure and limitations receive explicit owner review before freeze.

Failed, cancelled, skipped, incomplete, or superseded runs remain part of the evidence history but cannot support positive claims. A manifest hash establishes byte identity, not scientific correctness or human authorization.

## 6. Figures and DOI archive

No paper figure is currently admissible because no eligible experiment outputs exist. Figures must be generated from the same validated source manifests and analysis code as the numerical claims; no manually drawn or fixture-derived result figure is permitted. Each future figure needs a source-manifest locator, script/command, output hash, units, population/denominator, uncertainty representation, caption, and limitations.

No DOI archive is currently recorded. Selecting an archive, creating a DOI/deposit, uploading manuscript or derived assets, and making an external publication are owner-controlled external actions. GitHub Release assets are not immutable backups and do not themselves establish a DOI archive. Before any deposit, the owner must approve the archive destination, exact artifact set, metadata, licences/permissions, author list, version, and public visibility. No DOI should be invented, reserved, minted, or stated as forthcoming in the manuscript.

## 7. Paper-freeze checklist

The following are release blockers, not implied completions:

- [ ] M5 entry and upstream M4 gate verified.
- [ ] Ethics, consent, legal basis, data rights, access, and publication permissions recorded and approved.
- [ ] Confirmatory protocol signed and timestamp proof independently verified.
- [ ] T4 experiment explicitly authorized and executed under the approved protocol.
- [ ] Every successful and failed run indexed; schema-v2 manifests and all output hashes verified.
- [ ] Reproducible rerun completed and compared against the original outputs.
- [ ] Claim ledger resolves every claim to exact indexed manifest(s), code SHA and evidence classification.
- [ ] All numeric tables generated from manifests; no hand-entered results.
- [ ] All figures generated from source evidence and visually checked against the data.
- [ ] Methodology, denominators, exclusions, uncertainty, citations, limitations and claim language reconciled.
- [ ] Software implementation verification and scientific validation reported as separate evidence levels.
- [ ] DOI archive provider, licence, metadata, artifact set and public visibility approved by the owner.
- [ ] Exact manuscript, figures, generated tables, bibliography and archive deposit preview reviewed by the owner.
- [ ] Explicit owner approval recorded against the exact PR head SHA and exact paper-freeze/publication scope.

## 8. Required decision record

Before any freeze or publication transition, request explicit owner decisions on:

1. Whether the exact manuscript and claim set may be frozen.
2. Whether each proposed scientific/physiological claim is approved within the evidence boundary.
3. Whether the exact archive destination, deposit contents, metadata, licence and public visibility are approved.
4. Whether an external publication/submission action is authorized.

An affirmative decision must be recorded using the repository's delegated-attestation mechanism, bound to the task, Issue, PR, exact head SHA and explicit scope. A changed head or scope requires a new decision. Silence, general M0–M5 authorization, successful CI, or a human approval for an upstream task is not approval of this paper.

## 9. Verification status and stop conditions

- Repository inventory and source-document inspection: completed for this preparation pass.
- Existing evidence/claim/result tooling inspection: completed.
- Scientific result reproduction: **NOT RUN / NOT POSSIBLE** — no eligible indexed schema-v2 experiment manifest exists.
- Figure reproduction/visual review: **NOT RUN** — no source-backed paper figures exist.
- DOI metadata/archive verification: **NOT RUN** — no archive record or DOI exists.
- Local tests: **NOT RUN** in this connector session.
- Hosted exact-head CI: pending for the implementation PR; no CI result is claimed here.
- Scientific validation: **NOT ESTABLISHED**.
- Paper freeze: **NOT APPROVED**.
- Publication/DOI deposit: **NOT AUTHORIZED**.

Stop if a required manifest, source artifact, protocol approval, data permission, reference instrument, reproducible command, or exact-head owner decision is missing or inconsistent. Preserve the negative/unknown state; do not fill gaps with fixtures or inferred values.
