# Agent orchestration (M0–M5)

This file defines the execution protocol. The canonical technical and safety requirements remain in ENGINEERING.md, ENGINEERING-CONTRACT.md, HUMAN-GATES.md, and CI-BUDGET-CONTROLS.md.

## Authority and scope

- The owner authorized M0–M5 planning and implementation on 2026-11-24 (Issue #4 comment; ADR 0014).
- Authorization does not waive milestone entry/exit gates or any human gate.
- The orchestrator may prepare every human-gated task once ordinary milestone and dependency prerequisites are met. Preparation is not approval or permission to perform gated external actions.
- Every human-gated worker receives HELMET_PREPARE_ONLY=1 and HELMET_PROPOSAL_ONLY=1. It must produce only a non-normative decision packet and must not operationalize the decision.
- Human-gated PRs remain marked by their Issue labels and may be merged only when tools/merge.sh verifies an owner-authenticated delegated approval attestation for the exact task, Issue, PR, head SHA, and PR-declared Approval scope.

## Roles

- Controller: reads docs/plan/plan.yaml and live Issues/PRs, computes the ready set, owns global slot admission and serialized merge sweep.
- Research worker: uses official sources, records access dates, marks unverified facts UNVERIFIED, and produces the ADR/proposal named by its Issue.
- Implementer: writes acceptance tests first, owns only the task's declared paths, and works in an isolated git worktree.
- Verifier: runs T0, reports exact command/SHA/files/deviations, and does not claim tests it did not execute.
- Independent reviewer: a separate session reviews safety-relevant code, reproduces at least one test, and posts an agent-independent-review comment from a GitHub identity different from the PR author. It is not human approval.

## Ready set and path ownership

A task is ready only when its plan dependencies and native GitHub blockedBy issues are closed, it has no path overlap with in-progress work, its parallel_group is not already active, and its area is not blocked-human. Human-gated tasks of every kind are eligible for agent-owned preparation; the worker is explicitly restricted to a non-normative decision packet until approval. Future milestone tasks must depend transitively on their milestone ENTRY gate.

Paths are exclusive across concurrent tasks. Contracts/, proto/, evidence/protocols/, and other normative interfaces are serialization points; one task at a time, with an ADR before implementation. Re-seeding reconciles plan-managed labels and native dependency edges without removing operational labels such as ci-allow or CI-slot reservations.

## Worker lifecycle

The controller invokes HELMET_AGENT_COMMAND with task, Issue, branch, worktree, repository, and report-file context. The worker creates agent/<issue>-<slug>, writes acceptance tests first, implements, pushes once, and opens a draft PR with Closes #N. The worker report is untrusted delivery metadata: any t0_passed, t0_command, or t0_exit_code fields are ignored. After validating the draft PR, branch, changed paths, and exact remote head SHA, the controller runs T0 itself in a fresh detached Git worktree at that SHA. The supervisor verifies the remote branch SHA and checked-out HEAD, executes just check with a 30-minute timeout, captures the actual exit code and output, stores a SHA-256-digested log plus JSON record under .orchestrator/t0-evidence/, and only then emits the SHA-bound t0-passed label/comment. Failed, timed-out, missing-tool, or stale-SHA runs cannot mint evidence or admit the PR. As a second independent gate, ci-pr checks out the PR head SHA (not GitHub's synthetic merge ref) and runs the same canonical just check command; the merge gate requires the successful Supervisor T0: just check step on that exact PR head. Docs-only PRs, which do not run ci-pr, retain the local supervisor attestation requirement. Worker claims alone are never sufficient.

This repository code supports an external isolated-worktree worker adapter. The current ChatGPT GitHub connector session has no local shell or configured HELMET_AGENT_COMMAND, so it cannot itself execute just check or spawn the external worker process; this is an environment limitation, not completed autonomous execution.

## Independent review, CI slots, and merge sweep

For safety-relevant paths, sweep invokes tools/review_runtime.py. It requires HELMET_REVIEW_COMMAND to launch a distinct reviewer session and, when needed, HELMET_REVIEW_GH_TOKEN for a separate GitHub identity. The reviewer must reproduce a test, return a report bound to the exact PR SHA with reviewer_id different from implementer-id, and post a review: agent-independent-review comment containing independent: true, reviewer_id, implementer_id, reviewed_sha, test_result: passed, and test_command. The controller verifies the comment is from a non-author identity and adds the required label. Missing runner, identity mismatch, dirty review worktree, failed test, or stale SHA blocks merge.

- normal: at most two T1 slots (ci-slot-1 and ci-slot-2).
- lean: one T1 slot (ci-slot-1).
- frozen: zero new T1 slots unless ci-allow; then ci-slot-1 only.
- unverified: zero new T1 slots.
- Draft PRs do not run T1. Docs-only PRs use ci-docs and do not reserve a T1 slot; CI_MODE still applies.
- Branch concurrency cancels stale revisions on the same PR. Slot concurrency serializes jobs sharing each persistent slot label. Active jobs finish before new capacity is admitted.
- Sweep checks green exact-head PRs and calls tools/merge.sh serially. The merge script updates the branch, rechecks exact-head evidence, squash-merges, closes linked Issues through PR closure, and deletes the branch.
- Human-gated PRs are considered by sweep but tools/merge.sh rejects them unless an exact-head delegated owner approval is present. Missing approval is a pending decision, not a request for owner research or execution. The worker may prepare implementation and draft documents within its declared paths, but preparation mode rejects generated experiment runs, evidence indexes/claims, and final results. It must not execute experiments, collect data, procure hardware, sign/timestamp protocols, or publish claims. Once exact-head CI is green, the controller reports the prepared decision packet and stops for the owner's yes/no.

## Evidence and safety

T2/T3 require explicit manual invocation and CI_MODE admission; no project-specific billing budget gate exists. Every experiment directly depends on a protocol task. T4 additionally requires human-approved data rights and ethics, a signed protocol tag, OpenTimestamps proof, a versioned manifest, and the dedicated evidence workflow. Raw human data never enters Git, Actions artifacts, or Releases. Simulation is implementation verification, never physiological validation.
