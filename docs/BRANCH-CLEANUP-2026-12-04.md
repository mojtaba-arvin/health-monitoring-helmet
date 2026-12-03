# Branch cleanup audit — 2026-12-04

This is a one-time audit record for Issue [#356](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/356), not a live branch-status ledger. Live GitHub refs, Issues, PRs, and Actions remain authoritative. Every SHA below is the exact branch head observed during this audit; re-check it immediately before any deletion.

## Inventory snapshot

- Repository: `mojtaba-arvin/health-monitoring-helmet`
- Default branch: `main` at `6bb9a7a512df43b62b2ecc3d08caa9b830aa8410`
- Initial inventory: 50 refs (including `main`), 30 `agent/*` refs.
- Cleanup branch created for this audit: `docs/issue-356-agent-branch-cleanup-policy` (created after the initial snapshot; current inventory is 51 refs including `main`, still 30 `agent/*` refs).
- Open PR heads at inventory: #338, #339, #340, #353. None uses an `agent/*` head.
- Active Actions runs at inventory: none.
- Do not infer branch safety from age or prefix alone. The following classification must be revalidated against live state before deletion.

## Legacy `agent/*` refs

### Retire after per-branch safe-cleanup verification

These 27 refs have no open PR head and no active workflow run in the inventory snapshot. Their related work is closed, superseded by merged PRs, or an obsolete orchestration prototype. Preserve this audit record and the exact head SHA; keep any associated Issue state independent of branch retirement.

| Branch | Exact head SHA | Classification / evidence |
|---|---|---|
| `agent/chat-approval-only-governance-20261125` | `e50934db1595dd073b014bc24dac84974238567f` | Obsolete governance prototype; no open PR or matching active Issue |
| `agent/4-budget-and-experiment-gates` | `ddbde21e18bd1a3b64031cc570f43fd6922406e3` | Old orchestration/budget prototype; no open PR or active Issue |
| `agent/4-ci-admission` | `1d30cb33c9c7beeec65b1956b4078d20bed9670b` | Old orchestration/CI prototype; no open PR or active Issue |
| `agent/4-ci-scheduler` | `ddea39bb8a5a8e5ca53577d4abbfc103c29227eb` | Old CI scheduler prototype; no open PR or active Issue |
| `agent/4-evidence-manifest` | `9a36144da52ae970bda5504db09946c4cefcfce2` | Old evidence-manifest prototype; no open PR or active Issue |
| `agent/4-evidence-manifest-mainline` | `78a054656b27aecc461628f3371b91f1cef431e1` | Duplicate/alternate old evidence-manifest prototype |
| `agent/4-master-orchestration-plan` | `d0911e56c36877cebda5e22d1f7a9a2b950ba1bf` | Old orchestration plan; no open PR or active Issue |
| `agent/4-merge-gate` | `951f3ff93dc2472746c6bee7d37f2fe4ffbb2add` | Old merge-gate prototype; no open PR or active Issue |
| `agent/4-orchestrator-core-clean` | `700983c28fe65dc082c81d5bd41d40d90da23b96` | Superseded orchestration implementation |
| `agent/4-orchestrator-core-v2` | `15055793510f44542c6436bb6121cab74ea047d6` | Superseded orchestration implementation |
| `agent/4-orchestrator-worker` | `aad942c39449effcdda23f9ded0f20f8f5583fc3` | Superseded worker prototype |
| `agent/4-plan-graph` | `e55db7430caa0bb5772286a9dee0aeb3ac670a8c` | Old plan graph prototype |
| `agent/4-plan-seeder` | `b3cb7a64eb9ad737ad0ce327f7fc4efbcbafbe69` | Old plan seeder prototype |
| `agent/4-status-sync-orchestration-evidence` | `c912422545033ce65e54405f9c8101290624aed4` | Old status/evidence synchronization prototype |
| `agent/6-specification-alignment` | `15db54cefad5aa425f92b5b03b5de8856ce0c398` | Old specification alignment; no open PR or active Issue |
| `agent/67-mcu-selection-research` | `d00c83c4c33193b3f371f4a31276122098a3cea0` | PR #299 closed unmerged; MCU research refresh merged in PR #308 |
| `agent/68-protocol-wire-contract` | `4d0d88cf28e89bbbc9127b381060f43e8ee26d45` | PR #300 closed unmerged; protocol decision merged in PR #310 |
| `agent/69-rust-python-codec-current-parent` | `f51e8c1a45056e84fe926aae7c64d1d0efd9f9ce` | PR #311 closed unmerged; codec implementation merged in PR #316 |
| `agent/69-rust-python-protocol-codec` | `9ab4ca61b8e8fe9a509ee43d548d121019f61202` | PR #309 closed unmerged; codec implementation merged in PR #316 |
| `agent/69-rust-python-protocol-codec-current-main` | `37f1dcc7c0bc7962ed121d96471fbae73cb8b7c0` | PR #313 closed unmerged; codec implementation merged in PR #316 |
| `agent/70-embassy-firmware` | `ba9056e8e2a45fbe6626fedd121d33898fa47ddf` | PR #312 closed unmerged; later firmware/Renode implementation merged in PR #320 |
| `agent/70-firmware-current-main-v2` | `d5544bffdf6285de03799459aa0ce484e85fbf4d` | PR #317 closed unmerged; later firmware/Renode implementation merged in PR #320 |
| `agent/85-sanitized-release-current-main` | `820aeb061ee1d1610e86835acb413b950bf71942` | PR #240 closed unmerged; sanitized release implementation merged in PR #262 |
| `agent/131-status` | `dfa51bfa3629b33f22f2834f4546b756bbd4a2e2` | Obsolete status snapshot; no open PR or active Issue |
| `agent/140-sustained-worker-execution` | `546e83045c249c9a58b255f612b4e9aef7b7eaad` | PR #302 closed unmerged; sustained worker execution merged in PR #341 |
| `agent/167-m1-eval-runner` | `a2dd242ce7cbf0e18016b75526cde0a78ef2b49f` | Historical M1 evaluation runner branch; Issue no longer open and no open PR |
| `agent/188-offline-delivery-recovery` | `3331d268e89aec845cebb8fd902993cff85f9b0c` | Offline delivery contract merged through PR #210; Issue no longer open |

### Retain temporarily; do not delete until the linked work is explicitly reconciled

| Branch | Exact head SHA | Why retained |
|---|---|---|
| `agent/73-privacy-retention-adr` | `e6463a89174ba405084e98c96474faad5fa29c01` | Issue #73 remains open. This branch also contains `tests/test_privacy_retention.py`, which is not part of active docs PR #340. Reconcile that test work before retiring the ref. |
| `agent/80-hil-driver-conformance` | `368bd19d6fcf5c05127727d2400f53a667cbd1dd` | Issue #80 remains open; this is the only identified pre-PR HIL implementation checkpoint. Decide whether to port its work into a fresh issue branch or explicitly abandon it. |
| `agent/87-paper-freeze-audit` | `a4c3a4b397ed12c69c1f120ebbaf4d044dfcdbdd` | Issue #87 remains open; this contains a paper-freeze audit checkpoint with no PR. Decide whether to port it into a fresh issue branch or explicitly abandon it. |

No new work may be added to these legacy refs. If the retained work is continued, start a new standard branch from current `main` and explicitly port only the still-valid changes.

## Non-agent branch classification

### Keep

- `ci/issue-342-197-hosted-runner-fallback` — temporary recovery workflow for #197/#342; retain until hosted runner allocation is restored and exact-head acceptance is complete.
- `docs/issue-73-privacy-retention-policy-current-main-v2` — open PR #340 head.
- `docs/issue-79-hardware-research-current-main-v3` — open PR #339 head.
- `fix/issue-199-tier3-manifest-publish-commit` — open Draft PR #353 head.
- `fix/issue-325-renode-runtime-checksum-v2-renode-runtime-checksum-current-main-v2` — open PR #338 head.
- `evidence/m1-eval-46860483425` and `evidence/m1-eval-46862252297` — unique historical evidence manifests/reports; do not delete as ordinary feature branches.
- `fix/docs-only-merge-no-human-t0`, `fix/scientific-gates-no-owner-attestation`, and `relax-human-gate-policy` — divergent, unmerged history without a conclusive replacement mapping in this audit. Keep until their diffs are reviewed; do not infer safety from their age.

### Retire candidates after per-branch verification

- `docs/issue-67-mcu-research-mainline-v2` — fully behind main; related research refresh merged in PR #308.
- `docs/issue-68-protocol-wire-contract` and `docs/issue-68-protocol-wire-contract-mainline` — older closed-unmerged iterations; final protocol decision merged in PR #310.
- `docs/issue-79-hardware-research-current-main` — older closed-unmerged iteration; newer PR #339 is the active candidate.
- `feat/issue-292-m1-m2-gate-automation` — PR #293 closed unmerged; current-main implementation merged in PR #294.
- `fix/issue-278-one-shot-m1-evaluation-dispatch` — PRs #280/#301 closed unmerged; replacement dispatch work merged in PRs #283–#287.
- `fix/issue-336-msrv-aware-lock-refresh` — PR #336 closed unmerged; later MSRV lock-refresh fix merged in PR #344.
- `fix/m2-gate-evidence-trigger-boundary` — PR #321 closed unmerged; replacement M2 gate evidence boundary merged in PR #329.
- `ci/issue-343-dispatch-firmware-lock-refresh` — Issue #343 is closed and PR #344 merged a later MSRV-aware lock-refresh fix. Verify its workflow file has no unique remaining caller before deletion.

## Deletion procedure

The GitHub connector used for this audit can read refs and update files but does not expose the GitHub DELETE-ref operation. Therefore no branch deletion is claimed here. Use the exact-SHA-guarded cleanup commands supplied with the Issue #356 handoff (or an equivalent one-at-a-time process).

For every ref, immediately before deletion:
1. Re-read the branch and require the exact head SHA recorded above.
2. Confirm no open PR uses it.
3. Confirm no queued or in-progress Actions run uses it.
4. Confirm the supersession/abandonment decision and preserved evidence are recorded.
5. Delete only that one ref, then verify it is absent before proceeding.

Never delete an open-PR head, active recovery branch, evidence branch, default branch, or unclassified branch. Keep Issues open when their remaining scope is still valid; retiring an old branch does not close an Issue.
