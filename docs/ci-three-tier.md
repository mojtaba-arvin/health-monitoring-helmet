# Three-tier hosted CI

This document defines the hosted execution contract. No local command, test, build, or validation is a prerequisite for this architecture.

## Tier 1 — required PR admission

- `ci-pr` remains the required exact-head PR validation entry point.
- `tools/ci_paths.py` selects the smallest complete supported suite; unknown, mixed, firmware, protocol, simulator, workflow, and build/configuration paths fail closed to `full`.
- `ci-docs` remains the canonical documentation integrity and traceability check. For mixed code/documentation PRs, the path classifier emits `docs_changed=true`; T1 retains evidence checks but delegates `docs_check.py` and `trace.py` to `ci-docs`, avoiding duplicate execution. Code-only T1 runs retain both checks; docs-only PRs use the lightweight T1 placeholder plus `ci-docs`.
- T1 keeps the two labelled global slots in `.orchestrator/ci_slots.json`, PR-scoped stale-run cancellation, run-ID FIFO queue admission per slot (ADR 0032), exact PR/head/base/check reuse, and evidence-required reuse bypass. It does not use a shared cross-PR Actions concurrency group because newer pending runs can replace older pending runs.
- No Tier 1 success is evidence of HIL, scientific, medical, physiological, or safety acceptance.

## Tier 2 — budget-admitted cross-component regression

- The only PR admission path is an explicit `workflow_dispatch` of `ci-tier2.yml` from `main`.
- The PR must be open, non-draft, target `main`, carry `ci-tier2`, and match the supplied full head and base SHAs exactly.
- The workflow checks the PR metadata again after the regression run. A changed head/base makes the result non-current.
- One repository-wide non-cancelling concurrency group provides a single Tier 2 slot. A newer PR cannot cancel an already admitted Tier 2 run.
- A weekly schedule exists but is inert unless repository variable `CI_TIER2_SCHEDULE_ENABLED=true`; scheduled execution also requires `CI_MODE=normal`.
- Manual PR dispatch is admitted only when `CI_MODE` is `normal` or `lean`. Frozen/unset modes do not run it.
- Tier 2 runs the complete canonical `tools/ci_check.sh full` sequence plus simulator regression tests. It is intentionally separate from T1: there are no overlapping PR, push, or workflow_run triggers.

Example manual dispatch after adding the `ci-tier2` label:

```bash
gh workflow run ci-tier2.yml \
  --repo mojtaba-arvin/health-monitoring-helmet \
  --ref main \
  -f pr_number=123 \
  -f head_sha=<exact-pr-head-sha> \
  -f base_sha=<exact-main-base-sha> \
  -f admission_reason="cross-subsystem change requiring full regression"
```

The example is a template; substitute the actual PR number and current full SHAs. Do not dispatch with stale values.

## Tier 3 — release/evidence/hardware acceptance provenance

- `ci-tier3.yml` is workflow_dispatch-only and runs from `main`; it is not attached to PR, push, or workflow_run events.
- It checks that the source SHA is reachable from `main`, the schema-v2 manifest exists at that source SHA, the manifest names this repository and exact source SHA, the originating run concluded successfully, and the requested review scope is compatible with the evidence level.
- The first Tier 3 dispatch on 2026-12-12 (run #48952975266) caused GitHub to create the `tier3-acceptance` Environment automatically. Gateway GH-019 inventory and exact GET read back `protection_rules: []`, `deployment_branch_policy: null`, and `can_admins_bypass: true` (configuration SHA-256 `026381b7fc24c170a4baec113715d83e3f78fbd7f3a4e19329481ea23bf54ffc`, updated `2026-12-12T08:34:37Z`). The Environment is an execution boundary only; no generic reviewer/owner approval gate is configured or required.
- If an Environment is later configured, its actual protection rules must be read back through the authorized GitHub Environment API before claiming that any reviewer approval or other protection applies. Do not infer protection from the workflow YAML or Environment name.
- `authorization_reference` must identify the Issue or PR recording the accepted scope and applicable authorization context. It is a durable traceability record, not a request for a new generic owner-approval ceremony.
- GitHub behavior reference: https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments
- This workflow is a provenance/review gate only. It does not execute HIL, control hardware, or establish scientific, medical, physiological, or safety validity. Those claims require their own authorized physical/scientific process and evidence.

## Trigger and result deduplication

- T1 is PR-triggered; docs integrity is handled by the single `ci-docs` workflow.
- T2 is manual PR admission or an explicitly enabled controlled schedule; it has no PR/push/workflow_run trigger.
- T3 is manual only and isolated behind the `tier3-acceptance` environment.
- No result is copied or synthesized between tiers. T1 exact-result reuse remains limited to the same PR, head SHA, base SHA, and check identity; evidence-required gates rerun.
- For mixed PRs, documentation integrity/traceability has one canonical execution in `ci-docs`; the T1 implementation step skips only those two duplicated documentation commands while retaining evidence validation.
- Tier 2 and Tier 3 have separate non-cancelling repository-wide concurrency groups. They cannot cancel T1 or another PR's slot.
- Runner-allocation failures are infrastructure failures, not test results. Do not retry whole workflows blindly or reinterpret a zero-step failure as success.


### Operational proof for cross-run reuse

- A successful check is reusable only when a later, distinct GitHub Actions workflow-run ID belongs to the same PR number, exact head SHA, exact base SHA, and check identity.
- The first run must execute the applicable validation path. The second run must log the exact-head reuse decision and skip the validation steps; a rerun of the same workflow-run ID is not sufficient evidence.
- Reopening the same PR without changing its head or base is an acceptable way to produce a second eligible event for this qualification. Record both run IDs and compare their PR/head/base identity.
- Evidence-required PRs must execute their evidence gate and are not eligible for T1 result reuse.
- Per-PR concurrency cancellation, successful-check reuse, and duplicate webhook-delivery suppression are separate behaviors. Evidence for one must not be used to claim another. Duplicate-delivery suppression remains unverified unless the same event delivery is independently correlated and shown not to create a second run.
- Do not infer Actions-minute savings from a skipped validation step; report only durations or usage that GitHub exposes directly.


The docs-only probe exercises the shared T1 exact-result lookup and docs workflow. It does not execute the code-bearing `Supervisor T0: just check` path. A separate code-bearing qualification must demonstrate that the first run executes T0 and that a later distinct run reuses that successful result; the merge gate also requires the prior T0 evidence before accepting reuse for code changes.
