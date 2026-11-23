# Milestone acceptance checklist
## M0 — Foundation
- [ ] Agent contract, status, ownership, and initial ADR are present.
- [ ] Rust workspace and Python package smoke tests run.
- [ ] CI runs on Ubuntu 24.04 with least-privilege permissions.
- [ ] Size guard rejects tracked files above 200 KiB and raw-data formats.
- [ ] Changes are delivered through a draft PR; no direct push to main.
- [ ] CI and lockfile limitations are explicitly recorded.

## M1 — Core and simulator
- [ ] Deterministic core interfaces and timestamp semantics reviewed.
- [ ] Sensor contracts and simulator generators agree.
- [ ] Safety transitions and fault cases have acceptance tests.
- [ ] Differential tests use an independent reference.
- [ ] Simulation is labelled implementation verification, not accuracy validation.

## M2 — Protocol and firmware
- [ ] Protocol schema and golden vectors reviewed through an ADR.
- [ ] Rust and Python codecs agree byte-for-byte.
- [ ] Fuzzing and fault-injection results are reproducible.
- [ ] Firmware boots in a documented emulator; no hardware claim from emulator alone.

## M3 — Gateway and dashboard
- [ ] Local-first storage, replay, authentication, fault/stale states tested.
- [ ] End-to-end replay produces deterministic alert events.
- [ ] Privacy and retention decisions receive human review.

## M4 — Hardware-ready
- [ ] Simulator and real-driver conformance suites are defined.
- [ ] Bring-up/calibration procedures documented; synthetic recording round-trips.
- [ ] Physical tests remain pending until the board is available.

## M5 — Scientific evidence
- [ ] Preregistration, ethics approval, and data permissions recorded.
- [ ] Confirmatory evaluation uses approved real data and reference instruments.
- [ ] Every paper claim links to reproducible manifests and immutable outputs.
- [ ] Human review approves scientific claims before submission.
