# M4 physical verification coverage matrix

**Status: DOCUMENTED PREPARATION — PHYSICAL EXECUTION NOT RUN.** Numeric limits remain profile-specific and UNSET until an exact reviewed assembly and revision-pinned sources exist.

| Requirement / Issue | Physical test family | Inputs and setup | Observable / evidence | Acceptance source | Applicability and current state |
|---|---|---|---|---|---|
| #80 profile identity | HIL-IDENTITY | Exact assembly, controlled drawings, component labels | Board/MCU/device revisions, serials, wiring, rails, profile hash | Approved profile and controlled design records | Required for any physical M4 profile; NOT_RUN |
| #80 electrical safety review | HIL-ELECTRICAL | Exact profile and approved safe procedure | Polarity, rail tolerance, level translation, isolation, back-power, reset defaults | Component datasheets, schematic and approved review | Required before power-on; NOT_RUN |
| #80 driver conformance | HIL-DRIVER | Each fitted sensor/link role, startup/self-test | Typed samples, units, timestamps, sequence, invalid/fault propagation, saturation and recovery | Role contract and exact device datasheet revision | Only fitted roles; NOT_RUN |
| #195 normal/peak power | PWR-NORMAL / PWR-PEAK | Normal, startup, sleep, radio, alert and concurrent-load profiles | Synchronized voltage/current/temperature traces, reset causes | Exact board, regulator, battery and silicon specifications | Exact profile only; NOT_RUN |
| #195 brownout/recovery | PWR-BROWNOUT | Approved controlled supply ramp/transient procedure | POF/BOR ordering, reset reason, no uncontrolled loop, safe-stop | Exact silicon revision/errata and reviewed procedure | Exact profile only; numeric thresholds UNSET |
| #195 charge/power path | PWR-CHARGE | USB/charge/battery insertion/removal only if present | Reverse current, thermal response, charge state and safe stop | Selected charger/protection/battery datasheets | Conditional on fitted power path; NOT_RUN |
| #195 storage recovery | PWR-STORAGE | Interrupted writes and power-loss points | Atomicity, recovery, no partial record acceptance | Selected storage part specification and journal contract | Only selected storage; software tests do not prove physical behavior |
| #196 IrDA SIR | IRDA-SIR | Exact IrDA transceiver/controller and approved TX/RX setup | Pulse timing/position, receive envelope/jitter, capture load, reset/resync | Exact component datasheets and selected timing profile | Conditional: only if selected profile includes IrDA SIR; otherwise profile-scoped NOT_APPLICABLE with evidence |
| #80/#195/#196 evidence integrity | HIL-MANIFEST | Exact firmware/profile/procedure/instrument provenance | Manifest schema, hashes, failure preservation | hil/physical-evidence.schema.json and validator | Required for claimed physical result; no manifest currently accepted |

## Required record fields

Every physical run must bind the exact profile/assembly and firmware SHA, procedure revision, operator role, instrument serials and calibration validity, environment, timestamps, raw observation references, derived result, deviations, failures and manifest hashes. Unknown values remain UNVERIFIED. A missing source limit is not permission to invent a numeric acceptance threshold.

## Evidence-class separation

- Host unit/property tests: SOFTWARE.
- Renode: EMULATOR.
- Simulator-backed HIL harness: SOFTWARE CONFORMANCE.
- Identified assembled hardware with calibrated instruments and approved procedure: PHYSICAL-HIL.

Only the last category can satisfy physical M4 acceptance. No physiological, clinical, PPE, safety, runtime, BER, range or deployment claim follows from this matrix.
