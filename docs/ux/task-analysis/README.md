# Critical task analysis and onboarding failure modes

**Status:** Design-stage task analysis for software and synthetic-fixture acceptance.
**Authority:** M4 UX Stage 5.3, Issue #963.
**Related contracts:** [Stakeholder journeys](../journeys/README.md), [personas](../personas.md), and [machine-readable task analysis](task-analysis.json).

## Evidence boundary

Effort bands and action counts below are design estimates used to compare task complexity. They are not observed task times, usability scores, or participant findings. Automated verification uses synthetic identities, local mock devices, and simulated provisioning/flash outcomes. No physical board is required to validate the software failure and recovery paths, and no real participant data is collected.

Physical flashing, sensor calibration, field performance, clinical/safety thresholds, and real-user usability remain separate acceptance activities. A simulated flash result must never be represented as proof that a physical device was flashed successfully.

## Reference task: first helmet setup

**User goal:** Get the assigned helmet into a clearly understood ready/degraded state without needing to understand firmware, transport internals, or diagnostic logs.

| Stage | Worker action | System responsibility | Main failure boundary |
|---|---|---|---|
| Identify | Scan or enter the assigned device identity | Resolve only the device assigned to this worker | Unknown or unauthorized device |
| Select | Confirm the suggested supported profile | Explain why the profile matches and validate compatibility | Wrong or unsupported profile |
| Preflight | Continue after compatibility checks | Check firmware/profile compatibility before provisioning | Compatibility or authorization failure |
| Provision | Start the approved provisioning path | Show progress and a distinct simulated/physical mode | Flash/provision failure |
| Pair | Connect through a supported transport | Show connection progress, timeout, and retry | Pairing/connection failure |
| Verify | Review device, sensor, battery, and time readiness | Present healthy/degraded/unavailable with freshness | Missing or stale readiness signal |
| Finish | Confirm the assigned device status | Preserve the state and give one clear next action | Offline or partial synchronization |

**Effort estimate:** Low-to-moderate design effort: seven primary stages, two explicit decisions (profile confirmation and retry/recovery), and zero required advanced fields. No target duration is asserted. The estimate is a design hypothesis, not a measured result.

## Failure analysis

- **Wrong profile:** Detect before provisioning; explain the mismatch; let the worker return to profile selection. Never silently substitute a profile.
- **Flash/provision failure:** Distinguish a simulated fixture from a physical flash. Preserve the previous known state, show the failed stage and diagnostic reference, and offer a safe retry/support route. Never show “flashed” without a positive result from the actual execution path.
- **Connection failure:** Show whether discovery, pairing, or heartbeat failed; preserve completed setup steps; offer retry/reselection and an offline support path.
- **Sensor unavailable:** Show the specific missing signal and freshness. Mark the device degraded/unavailable rather than healthy.
- **Battery or time readiness degraded:** Explain the condition and next safe action. Do not hide a degraded state behind a generic success screen.
- **Permission or assignment mismatch:** Fail closed, avoid exposing another worker's device, and route the user to the authorized support path.

Every failure record in `task-analysis.json` includes a trigger, detection signal, prevention, recovery action, and user-facing message.

## Progressive disclosure by skill level

- **Guided (first-time worker):** Show only assigned device identity, profile confirmation, pairing progress, readiness, and one next action. Use plain-language labels and safe defaults. Keep firmware internals, raw logs, and transport tuning hidden.
- **Standard (returning worker):** Add profile details, connection status, sensor freshness, and retry choices. Keep diagnostics collapsed unless requested.
- **Advanced (maintainer/operator):** Expose read-only firmware/profile identifiers, transport state, sensor diagnostics, timestamps, and trace references. Privileged provisioning or destructive operations remain behind explicit authorization and a separately verified workflow; advanced visibility does not grant permission.

Progressive disclosure must never hide critical errors, stale-data indicators, safety-relevant degraded states, or the fact that an SOS/operation is still pending.

## Other high-value task analyses

The machine-readable contract also covers local alert acknowledgement/SOS, responder assignment and closeout, manager triage of stale telemetry, and researcher dataset import/provenance. These analyses reuse the existing journey contracts rather than inventing new role permissions.

## Accessibility and recovery rules

- Do not communicate health/readiness using color alone; include text and an icon/state label.
- Keep labels, focus order, and error summaries explicit; announce asynchronous state changes to assistive technology.
- Preserve completed steps when retrying; do not silently discard user input.
- Distinguish local, queued, sent, acknowledged, synchronized, stale, degraded, and unavailable states.
- Do not claim a task is complete until the relevant service/device acknowledgement exists.

## Traceability

| Task | Journey | Implementation / E2E links |
|---|---|---|
| First helmet setup | `worker-setup-status-alert-sos` | #965, #950 |
| Local alert acknowledgement and SOS | `worker-setup-status-alert-sos` | #965, #950 |
| Responder assignment and closeout | `responder-assignment-ack-route-closeout` | #949, #950 |
| Manager stale-telemetry triage | `safety-manager-live-alert-review-reporting` | #957, #950 |
| Researcher import and provenance | `researcher-import-experiment-provenance` | #1002, #950 |

The acceptance tests verify that these task contracts link to the journey matrix and E2E consumer; they do not claim that those downstream implementations or real-world workflows are already accepted.
