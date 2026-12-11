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

The workflow verifies that the PR is merged, that its head and base still match the supplied SHAs, and that the merged mainline tree represents the exact admitted source head (including squash-merge tree equivalence). It checks out and tests the exact supplied `head_sha`, not an arbitrary current branch tip.

For each post-merge M2 firmware evidence run, use a protocol-bearing source PR whose tree retains the already-merged firmware implementation from PR #445 and includes this protocol document. Record that PR's exact number, head SHA, original base SHA, and merge commit in the report. Do not assume the earlier implementation PR's head contains this protocol document. The report must record all of the following separately:

- admitted protocol-bearing PR number, exact head SHA, and original base SHA;
- PR #447 merge commit SHA (the mainline source snapshot used as the manifest `run.commit_sha`);
- PR #445 implementation head SHA `6d43f7168da523d749a4c4a8f7651f8381ebe88f` and merge commit `acab277b3ae3b5a20709f7330eb2caf27f84c6ef`;
- the workflow-dispatch `head_sha` on `main`, if it differs from the admitted PR merge commit;
- workflow run ID, URL, start/completion times, and conclusion.

The manifest's `run.commit_sha` must be the admitted PR's merged mainline commit that contains this protocol, the tested firmware tree, the workflow configuration, and the lockfile. The report separately records the exact PR head that the workflow checked out. Do not substitute a later main SHA or a PR head that is not represented in main history.

## Exact workflow procedure

The workflow performs the following repository-owned checks on the admitted source:

1. Verify the PR number, exact head/base SHAs, merged state, and merge-tree equivalence.
2. Check out the exact admitted PR head SHA.
3. After loading the ELF and setting `VectorTableOffset` to the linker-defined vector-table address, issue `machine Reset` so the Cortex-M reset sequence loads the initial SP and reset PC from the vector table before they are sampled.
4. Install Rust toolchain 1.83.0 and target `thumbv7em-none-eabihf`.
5. Install the trace-test dependencies from `requirements-trace.txt`.
6. Run the repository's full CI check (`bash tools/ci_check.sh full`).
7. Run locked firmware library tests:
   `cargo test --manifest-path firmware/Cargo.toml --locked --lib`.
8. Build the nRF52840 release firmware for `thumbv7em-none-eabihf`, retaining the `HELMET_BOOT_TICKS` symbol:
   `cargo rustc --manifest-path firmware/Cargo.toml --locked --target thumbv7em-none-eabihf --features nrf52840 --release --bin helmet-firmware -- -C link-arg=--undefined=HELMET_BOOT_TICKS`.
9. Install `binutils-arm-none-eabi`, then run:
   `HELMET_RENODE_TEST=1 python3 -m unittest discover -s tests -p test_firmware_boots_in_renode.py`.

Renode is pinned by the workflow to version 1.17.1 and its downloaded archive is checked against the committed SHA-256 digest. The runner is GitHub-hosted `ubuntu-24.04`; record the exact tool versions and run duration from the successful workflow logs in the evidence report.

## Required pass conditions

The workflow and `tests/test_firmware_boots_in_renode.py` must establish all of the following:

- The ELF exposes the linker-defined `__vector_table` symbol and contains an executable `LOAD` segment.
- The `HELMET_BOOT_TICKS` symbol is present and retained in the firmware image.
- Renode loads the ELF, applies the linker-defined vector-table address, and resets the machine before sampling the initial SP and reset PC.
- The initial Cortex-M stack pointer is within nRF52840 RAM `0x20000000..0x20040000` and is 8-byte aligned.
- The reset/program counter is nonzero and within nRF52840 flash `0x00000000..0x00100000`.
- The observed program counter changes during the bounded emulation interval.
- Renode emits `RENODE_BOOT_OK`.
- The final boot-counter value is greater than two.

The evidence report must preserve the observed SP, PC-before, PC-after, and final boot-counter values from the successful run. Do not invent values or infer a pass from workflow startup, skipped tests, an older run, or a run on a different source SHA.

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
