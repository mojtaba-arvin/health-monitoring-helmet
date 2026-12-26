# Agent orchestration protocol

This file defines the execution protocol. Canonical requirements remain in ENGINEERING.md, ENGINEERING-CONTRACT.md, HUMAN-GATES.md, and CI-BUDGET-CONTROLS.md.

## Admission
- Evaluate readiness per objective from its own plan dependencies, native GitHub `blockedBy` edges, evidence prerequisites, authorization, exact path/interface ownership, parallel-group availability, and CI tier admission. A blocked objective does not suppress independently ready objectives.
- Do not use `human-gate` or `blocked-human` labels as task-admission conditions.
- A blocked external prerequisite affects only the dependent operation; continue independent research, design, software, simulation, and documentation work.

## Decision quality
- Agents may make engineering, architecture, algorithm-design, protocol, and research decisions without owner yes/no attestations.
- Material decisions require authoritative sources, exact versions, alternatives, trade-offs, assumptions, uncertainty, an ADR, acceptance criteria, tests, and a review of failure modes.
- Never operationalize a decision beyond the evidence level established. A literature-backed design is not physical validation; a simulation is not a clinical result.
- External ethics/consent/data-owner/legal approvals and procurement/payment authorization remain prerequisites for the corresponding real-world actions.

## Execution and integration
- Preserve task DAG ordering, exclusive path ownership, resource-aware scheduling, and exact task scope. Do not impose a numerical repository-wide or per-worker branch/PR capacity ceiling; independent dependency-ready work may proceed concurrently.
- Run the relevant tests before requesting hosted CI. Record NOT RUN / UNVERIFIED honestly when execution is unavailable.
- The canonical merge path is `tools/merge.sh`; require exact-head CI, supervisor T0 evidence, dependency closure, ADRs, and mergeability.
- No peer-review runner is used. No delegated owner attestation or approval scope is required.
- Report objective status separately from shared integration readiness; continue safe independent objectives.

## Objective-level scheduling, ownership, and readiness

The controller MUST compute readiness per objective from its own plan dependencies, native `blockedBy` edges, evidence prerequisites, authorization, exact path/interface ownership, and permitted action. Maintain a criterion-level ledger with one current disposition per objective as defined in `AGENT-READINESS.md`: `PASS`, `FAIL`, `WAITING_DEPENDENCY`, `BLOCKED`, or `NOT-RUN`. Record evidence and attempt identity; do not infer a disposition from the parent task or worker summary.

- A dependency wait or hard gate applies only to objectives that consume it. Continue every independently authorized, dependency-satisfied objective with available paths/interfaces. A worker/session with runnable objectives remains active; report the blocked/waiting objectives and their exact resume conditions without stopping unrelated work.
- A `WAITING_DEPENDENCY` record names the unsatisfied plan dependency/evidence key, affected objective, and event needed to resume. A `BLOCKED` record names the hard human/safety/policy/permission/resource gate, prohibited action, affected paths, and allowed preparation/escalation. Never use `BLOCKED` merely because an ordinary dependency is incomplete.
- Path ownership remains exclusive. A collision, `shared_write: false`, protected path, or normative shared interface blocks writes only to the overlapping slice. Do not write that slice without its assigned owner/coordination; continue disjoint module-private objectives only when their dependencies and interfaces are independently satisfied. Independence does not authorize parallel edits to shared paths or bypass an ADR.
- Preserve canonical DAG ordering, transitive milestone ENTRY/GATE dependencies, and sequential subtasks. A blocker on one branch of the DAG must not suppress a separate ready branch, but no dependent objective may start early and no gate may be skipped.
- Preparation on human-gated objectives is limited to the explicit scope in `AGENTS.md` and the governing plan. Normative decisions, operationalization, procurement, participant activity, protocol signing/timestamping, T4 execution, and publication remain prohibited until their existing approvals and prerequisites pass.
- `implementation_ready` is an implementation checkpoint, not a statement that shared integration, independent QA, feature acceptance, or milestone completion has passed. It requires the command's owned implementation objectives to pass with criterion-level evidence and reconciliation against current `main`; list any outstanding shared-integration slice.
- `integration_ready` is published only after all required shared changes are merged on current `main` and compatibility evidence is recorded, or evidence demonstrates no shared integration is required. The legacy `acceptance_ready` marker means `integration_ready` only.
- Independent QA (if explicitly defined) remains a separate downstream outcome and is not silently folded into either readiness marker. Feature acceptance and project/milestone completion retain their own criteria and gates. A partial checkpoint never closes an Issue or establishes acceptance.

None of these scheduling rules changes M0–M5, safety, human, hardware, ethics, privacy, data-rights, T4, ADR, or scientific approval requirements. Numeric physiological/fall thresholds remain UNSET and disabled.


## Branch lifecycle and integration cadence (mandatory)

- Before admitting work, inventory all remote branches and open PRs; map each branch to PR, Issue, owner, head SHA, base SHA, last commit, workflow activity, and disposition. Live GitHub state wins over a prior ledger.
- Every new task branch requires an open Issue, satisfied dependencies, disjoint owned paths, a recorded current-main base SHA, a defined acceptance result, and the exact `<type>/issue-<number>` ref with no slug or retry suffix. Use `work/issue-<number>-execution` only for the reserved atomic execution workflow; arbitrary `work/` refs are prohibited. Existing `agent/*` refs are legacy cleanup candidates, not a grandfathered naming convention; preserve useful work and retire them only after safe-cleanup checks.
- Create from latest main immediately before work. Open a Draft PR as soon as a coherent reviewable slice exists; do not keep completed work hidden on an untracked branch.
- Reconcile with main at least once per working day and immediately before requesting final CI. Target merge or explicit close within two working days. If blocked more than one working day, stop accumulating commits and record the precise resume condition.
- CI wait does not, by itself, block independent dependency-ready work. No numerical repository-wide or per-worker branch/PR capacity ceiling exists; continue only when paths/interfaces are disjoint and execution resources and integration risk permit.
- Integrate each independently complete slice promptly through the authorized merge gate; do not wait for unrelated branches. Stacked PRs require native dependency edges and an explicit merge order.
- After merge, verify the merged SHA is reachable from main and Main Guard succeeds. If GitHub has automatically removed the merged PR head under the approved `delete_branch_on_merge=true` setting, record that read-back; otherwise retire the exact merged head through Gateway GH-005. For unmerged work, close/reconcile the PR and preserve evidence before deletion. Never delete main, an open-PR head, an active workflow head, or an explicitly retained recovery branch.
- Never force-push, reset, rewrite existing branch history, bypass exact-head checks, or claim branch protection. Cleanup is per-branch and evidence-based, never bulk.
- At task completion, report branch/PR status, head/base SHAs, checks, merge outcome, and whether safe branch deletion was performed or why it was retained.


## Gateway-only post-merge branch retirement

The authorized merge gate requests native squash Auto-merge only; it must not pass `--delete-branch`, call a direct ref-delete API, or run `git push --delete`. The maintainer intentionally retains GitHub's `delete_branch_on_merge=true` setting, and automatic deletion of merged PR heads is accepted. After the PR is MERGED, verify the exact merge SHA is reachable from current `main` and the post-merge Main Guard succeeds. If the merged head ref remains, submit one Gateway GH-005 request for the exact ref, expected head SHA, and expected default-branch SHA, then read back the branch list to verify absence. All independent, stale, and unmerged branch retirements use Gateway GH-005. Leave the repository setting unchanged.


## Main Guard range integrity

- Every authorized merge-triggered Main Guard run derives its audit range from the triggering merge's exact first parent (or the captured pre-merge main head) through the current `main` SHA.
- A prior successful workflow-run record is not a verified-baseline artifact. In particular, a successful no-op run, skipped run, cancelled run, or failed run must never advance the baseline or hide an earlier failed commit.
- Overlapping runs may audit overlapping ranges; this is intentionally preferred to skipping commits. Only a complete successful audit of the selected range is evidence that the range passed.
- Historical recovery uses `workflow_dispatch` with an explicit full-length `before_sha` and a unique Gateway request correlation ID. The operator must verify the requested SHA is an ancestor of current `main` and read back the exact workflow result.
