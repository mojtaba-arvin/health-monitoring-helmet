# M2 firmware Renode implementation-verification protocol

Protocol ID: `m2-firmware-renode`
Protocol version: 1
Validation level: `implementation`
Status: protocol definition only; no run result is asserted here.

## Purpose and evidence boundary

Define the repeatable software-only Tier 2 procedure for verifying that the merged nRF52840 Cortex-M firmware image has a valid vector table, executable image segment, initial stack pointer, progressing program counter, and advancing boot counter under Renode.

A successful result establishes only the tested firmware/software implementation at the exact recorded source tree. It does **not** establish physical-board boot, HIL, electrical behavior, sensor accuracy, physiological or clinical validity, safety, regulatory compliance, production readiness, or customer acceptance.

## Source and run binding

The canonical workflow is `.github/workflows/ci-tier2.yml`. It is dispatched on `main` with:

- `pr_number`: the exact admitted source PR number;
- `head_sha`: the full 40-character PR head SHA;
- `base_sha`: the full 40-character PR base SHA;
- `admission_reason`: the approved M2 verification reason;
- `gateway_request_id`: the Gateway correlation ID.

The workflow verifies that the PR is merged, its head matches the supplied `head_sha`, a merge commit exists, and the merged mainline tree represents the exact admitted source head (including squash-merge tree equivalence). While a PR is still open, the workflow also verifies that its current base matches the supplied `base_sha`. After merge, GitHub's PR `base.sha` follows the moving base branch and is no longer the original base; therefore the original base must be captured from the pre-merge PR snapshot and preserved as provenance. The workflow checks out and tests the exact supplied `head_sha`, not an arbitrary current branch tip.

For each post-merge M2 firmware evidence run, select the exact **protocol-bearing source PR** admitted by the Tier 2 workflow. That PR must be merged into `main`, and its merged tree must contain this protocol, the tested firmware implementation, the Tier 2 workflow, and the lockfiles used by the run.

Record these provenance values separately from live GitHub PR and workflow metadata:

- admitted protocol-bearing PR number;
- exact PR head SHA supplied as the workflow `head_sha` input;
- original PR base SHA supplied as `base_sha`;
- that PR's merge commit SHA;
- workflow-dispatch event SHA on `main` (the run's `github.sha`), if it differs from the admitted PR merge commit;
- workflow run ID, URL, start/completion times, and conclusion;
- every contributing implementation PR that materially supplies the tested firmware or Renode behavior, with its own exact PR number, head SHA, original base SHA, and merge commit SHA.

The manifest's `run.commit_sha` must be the **admitted protocol-bearing PR's merge commit**: the mainline source snapshot that contains this protocol, the tested firmware tree, workflow configuration, and lockfiles. The report separately records the exact PR head SHA checked out by the workflow and the workflow-dispatch event SHA on `main`. Verify the original base against the merge commit's first parent when equal; if the base advanced before merge, prove that the original base is an ancestor of the merge commit's first parent and record both SHAs. The Tier 2 workflow does not reconstruct the original base from a merged PR's mutable `base.sha`; preserve the pre-merge observation. Do not substitute the PR head, a later unrelated `main` tip, or an earlier implementation PR's merge commit for the admitted protocol-bearing PR's merge commit.

| Provenance value | Capture source | Required use |
|---|---|---|
| PR head SHA | PR `head.sha` captured before merge | Exact Tier 2 `head_sha` input and source checkout |
| Original base SHA | PR `base.sha` captured before merge | Exact Tier 2 `base_sha` input; retain the pre-merge observation |
| PR merge commit SHA | PR `merge_commit_sha` after merge | Manifest `run.commit_sha` for the protocol-bearing source PR |
| Dispatch event SHA | Workflow run's `github.sha` on `main` | Record separately; it is not the PR head or a replacement for the admitted merge commit |

The original firmware implementation and subsequent corrections are implementation lineage, not substitutes for the protocol-bearing source PR. Record each contributing PR separately using live metadata; never hard-code a fixed PR number or mistake an Issue number for a PR number. A later source PR may carry the same protocol and implementation forward, but the evidence must bind to the exact PR admitted for that run.

## Exact workflow procedure

The workflow performs the following repository-owned checks on the admitted source:

1. Verify the PR number, exact head/base SHAs, merged state, and merge-tree equivalence.
2. Check out the exact admitted PR head SHA.
3. Install Rust toolchain 1.88.0 and target `thumbv7em-none-eabihf`.
4. Install the trace-test dependencies from `requirements-trace.txt`.
5. Run the repository's full CI check (`bash tools/ci_check.sh full`).
6. Run locked firmware library tests:
   `cargo test --manifest-path firmware/Cargo.toml --locked --lib`.
7. Build the nRF52840 release firmware for `thumbv7em-none-eabihf`, retaining the `HELMET_BOOT_TICKS` symbol:
   `cargo rustc --manifest-path firmware/Cargo.toml --locked --target thumbv7em-none-eabihf --features renode-sensor-test --release --bin helmet-firmware -- -C link-arg=--undefined=HELMET_BOOT_TICKS -C link-arg=--undefined=HELMET_RENODE_STATUS`.
8. Install `binutils-arm-none-eabi`, then run:
   `HELMET_RENODE_TEST=1 python3 -m unittest discover -s tests -p test_firmware_boots_in_renode.py`.

   The Renode script loads the ELF, sets `VectorTableOffset`, reads the linked vector-table initial-SP and reset-vector words from Renode memory, then issues `machine Reset`. It runs a bounded 1 ms initialization interval to transition the Cortex-M CPU into `Running`, samples CPU SP/PC and the boot counter, then runs a bounded 1 second observation interval and samples SP/PC and the boot counter again.

| Window | Command | Captured values | Required checks |
|---|---|---|---|
| Initialization | `emulation RunFor "0.001"` | CPU SP/PC and boot counter | SP is in RAM and 8-byte aligned; PC is in flash and advanced beyond the ELF reset vector |
| Observation | `emulation RunFor "1"` | CPU SP/PC and boot counter | SP remains valid; PC remains in flash; boot counter increases and is greater than 2 |

Renode is pinned by the workflow to version 1.17.1 and its downloaded archive is checked against the committed SHA-256 digest. The runner is GitHub-hosted `ubuntu-24.04`; record the exact tool versions and run duration from the successful workflow logs in the evidence report.

## Required pass conditions

The workflow and `tests/test_firmware_boots_in_renode.py` must establish all of the following:

- The ELF exposes the linker-defined `__vector_table` symbol and contains an executable `LOAD` segment.
- The `HELMET_BOOT_TICKS` symbol is present and retained in the firmware image.
- Renode loads the ELF, applies the linker-defined vector-table address, reads the vector words, and resets the machine. CPU registers must not be sampled immediately after `machine Reset`: the Cortex-M model initializes VTOR and PC/SP when emulation enters `Running`. A bounded `emulation RunFor "0.001"` initialization window must therefore precede the first CPU-register and boot-counter sample.
- The ELF vector-table initial SP is within nRF52840 RAM `0x20000000..0x20040000` and is 8-byte aligned. The CPU SP after the initialization window must also be within RAM, 8-byte aligned, and no higher than the vector-table initial stack top; it may be lower because startup instructions can already have used the stack.
- The ELF reset vector must select Thumb state and point into nRF52840 flash `0x00000000..0x00100000`. The CPU PC after the initialization window must be nonzero, within flash, and advanced beyond the ELF reset-vector address. The PC after the observation window must remain within flash.
- The boot counter sampled after the 1 second observation window must be greater than its value after the 1 ms initialization window and greater than two.
- Renode emits `RENODE_BOOT_OK`.
- The final boot-counter value is greater than two.

The evidence report must preserve the ELF vector-table initial SP/reset vector, the matching Renode memory words, CPU SP/PC after the initialization window, CPU SP/PC after the observation window, boot-counter values after both windows, and Renode version from the successful run. Do not claim that runtime SP must equal the vector-table initial SP: the CPU may have used stack space during the initialization window. Do not invent values or infer a pass from workflow startup, skipped tests, an older run, or a run on a different source SHA.

## Evidence manifest contract

Publish a schema-version-2 manifest with `experiment.validation_level = implementation`:

- `experiment.id`: `m2-firmware-renode-tier2`;
- `experiment.protocol_id`: `m2-firmware-renode`;
- `experiment.protocol_path`: `evidence/protocols/m2-firmware-renode.md`;
- `experiment.config_path`: `.github/workflows/ci-tier2.yml`;
- `experiment.lockfiles`: the exact source `Cargo.lock` SHA-256 (and any other lockfile actually used);
- `experiment.tools`: exact Rust, Cargo, Renode, Python, and ARM binutils versions observed in the run;
- `experiment.runner`: GitHub-hosted Ubuntu 24.04, x86_64, CPU identified as GitHub-hosted runner, memory left null for implementation evidence;
- `experiment.duration_seconds`: elapsed workflow duration;
- `run.commit_sha`: the admitted PR merge commit described above;
- `run.run_id`, `run.started_at`, `run.completed_at`, and `run.conclusion`: exact workflow-run metadata.

The manifest must hash the sanitized evidence report under `evidence/runs/`. Append its SHA-256, path, run ID, status, and mainline code SHA to `evidence/index.jsonl`. Add only an `implementation-verification` claim tied to the same successful manifest and code SHA. Do not add a physiological-validation claim.

## Interpretation

This protocol is a software implementation check. Renode is an emulator, not the physical nRF52840 board. A passing run does not satisfy M4 HIL, board-level electrical validation, sensor or physiological validation, safety, regulatory, or production acceptance. Those remain separate gates and must not be inferred from this evidence.
