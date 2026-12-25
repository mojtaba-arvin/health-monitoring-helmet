# CI admission controls (no billing-budget enforcement)

This document defines the repository's CI admission policy. ADR 0014 records the owner-authorized two-slot policy. ADR 0013 is retained as historical research only and is superseded by the owner decision dated 2026-11-24.

## Owner decision

The project will not build or operate a project-specific billing integration, Actions usage meter, monthly spend cap, or automated budget guard. GitHub-native Actions controls are sufficient for current development. Do not request billing tokens, add billing secrets, or gate M0/M1 on billing usage.

`CI_MODE` is an operational admission variable, not a billing measurement and not evidence of budget utilization. It is maintained through repository administration; no daily billing workflow refreshes it.

## CI_MODE

- `normal`: at most two T1 slots.
- `lean`: at most one T1 slot.
- `frozen`: no new T2/T3 hosted slots; T1 is admitted only on `ci-slot-1` with the existing `ci-allow` exception label.
- missing or invalid: no new T1/T2/T3/T4 admission (fail closed).

The owner previously verified `CI_MODE=lean`. Re-check live value before scheduling expensive or parallel CI. Never infer minutes, costs, entitlements, or remaining allowance from this variable.

## T1 admission

- Draft PRs do not run T1.
- Normal admits `ci-slot-1` and `ci-slot-2`; lean admits `ci-slot-1` only; frozen admits only `ci-slot-1` requests carrying `ci-allow` for T1, while T2/T3 remain closed.
- `.orchestrator/ci_slots.json` declares the two persistent slot labels. The orchestrator reserves labels before marking a PR ready and reconciles stale reservations if CI_MODE tightens.
- `ci-pr`, `ci-docs`, and `authorized-merge` use PR-scoped concurrency groups with `cancel-in-progress: true`: a newer revision/event cancels obsolete validation or a stale merge-gate wait for that same PR.
- **Never use a shared cross-PR T1 concurrency group.** GitHub Actions retains at most one running and one pending run in a concurrency group; when another run becomes pending, it replaces the previous pending run even if `cancel-in-progress: false`. That is not FIFO and can silently displace the oldest valid request.
- Cross-PR T1 ordering is implemented by `tools/ci_t1_queue.py`. Each non-docs T1 job uses its GitHub Actions run ID as a durable queue ticket and waits until every older valid `ci-pr` request for the same slot reaches a terminal T1 job state. Run IDs provide deterministic FIFO ordering; no shared concurrency group can replace an older pending request.
- On every poll, one live open-PR snapshot supplies both current-request validation and the FIFO candidate set. The queue revalidates PR state, draft status, exact head SHA, exact base SHA, `main` target, and slot label against the workflow-start `CI_MODE` snapshot. A `CI_MODE` change during an already-running workflow applies to subsequent runs; trigger a new PR event/re-run after changing the repository variable. The queue ignores closed, draft, stale-head, stale-base, removed-label, no-longer-admitted, and docs-only requests. Changed-path classification is cached per PR/head SHA for the lifetime of the waiter, rather than fetched on every poll. Check-suite state is read lazily only when a successful classify check exists but its T1 check has not yet appeared; a completed/skipped/failed classify or T1 check releases the slot.
- FIFO waiters poll every 90 seconds by default. GitHub primary/secondary API rate limits trigger bounded exponential backoff (up to 300 seconds) and fail-closed retry; no slot is granted while queue state cannot be verified. The optional exact-head reuse lookups in both `ci-pr` and `ci-docs` are fail-safe: if an API response is unavailable or malformed, the workflow runs the full required T1 or documentation integrity/traceability validation rather than failing or reusing unknown evidence.
- The queue uses only the target workflow's read-only `GITHUB_TOKEN` with `checks:read` and `pull-requests:read`. It reads `ci-pr` check suites/check runs, groups `classify` and `t1` jobs by check-suite ID, and extracts the workflow run ID from the GitHub Actions check-run details URL. The Actions runs/jobs REST endpoints returned `403 Resource not accessible by integration` despite an explicit `actions:read` permission, so the queue deliberately avoids that API. It requires no PAT, write token, external service, self-hosted runner, manual label toggle, or direct push. The per-PR concurrency group remains responsible for cancelling stale revisions of the same PR.
- **Runner admission is a separate condition.** A workflow can remain queued before any job starts because GitHub has not assigned a hosted runner; that is distinct from a concurrency-group pending-run replacement. The FIFO gate prevents the latter after the T1 job starts; it does not claim to control GitHub's hosted-runner scheduler.
- Before expensive validation, T1 and docs check the GitHub Checks API for a successful result bound to the same PR number, exact head SHA, and exact base SHA. If found, the required job exits successfully without repeating the test suite. `evidence-required` PRs bypass T1 reuse so their claims/evidence gate is always re-evaluated. Missing PR/base metadata fails closed to a fresh validation. This is safe result reuse, not a billing meter.
- A first run for a new head must execute the full applicable validation; reuse is only available to a later event after a successful exact-head result exists. The trusted merge gate also requires the canonical Supervisor T0 step to have completed successfully on a code-bearing PR head.
- Docs-only PRs receive a lightweight exact-head `ci-pr / t1` result without reserving a T1 slot. The separate `ci-docs` workflow runs documentation integrity and requirements/hazard traceability; both paths respect CI_MODE.

## Validation levels

- T0 / local: run the repository's focused checks (`just check`) before publishing a revision; local execution consumes no GitHub Actions minutes. The same canonical validation script is run by T1 when a hosted merge check is required.
- T1 / targeted PR CI: exact-head classification plus the required implementation or docs-only check, admitted through CI_MODE and the slot labels.
- T2/T3 / extended CI: simulation, focused fuzzing, and broader regression only when the task and CI_MODE admit them; do not run them for documentation-only changes.
- T4 / evidence: dedicated, provenance-bound workflows only; never use ordinary PR CI as a substitute for evidence acceptance.
- T1 runs format, clippy, Rust tests, Python tests, evidence/claims checks, traceability, docs integrity, and size guard as applicable.

## Higher tiers and evidence

- T2/T3 are automatically admitted when `CI_MODE=normal` or `lean`; T3 requires `normal`. No per-task owner label or yes/no is required. Pathless milestone gates do not consume a T1 slot. This is an admission policy, not billing-budget enforcement.
- T4 confirmatory/physiological experiments remain disabled until their signed protocol, OpenTimestamps proof, dataset/data rights, ethics approvals, versioned manifest, and dedicated evidence workflow are satisfied.
- M1-EVAL (#64) is a bounded implementation-verification path within the dedicated T4 evidence workflow: its only registered command is `just check`, it uses repository-contained synthetic fixtures only, and it does not collect human data, download datasets, access hardware, or conduct experiments. It requires exact source/protocol/configuration/lockfile provenance and a schema-v2 manifest, but no cryptographic protocol signature or external timestamp. This exception does not relax the prerequisites for any confirmatory or physiological work.
- Temporary Actions artifacts are transfer-only and must not contain raw human data, health recordings, secrets, or large logs.
- Approved sanitized derived evidence may be attached to GitHub Releases with source SHA, protocol/version where applicable, manifest, evidence classification, and SHA-256 checksums. Release assets do not expire under the Actions artifact retention policy, but they are not immutable backups and may be deleted by a write-authorized actor.
- No private backup repository, encrypted backup automation, or restore drill is an M0 exit gate.
- No merge queue is assumed. `tools/merge.sh` is the only serialized squash-merge path.

## Verification state

The owner confirmed the two-slot admission policy and `CI_MODE=lean` in the live repository. This is not a measurement of Actions minutes or billing usage. The project intentionally does not measure or enforce billing budgets.
