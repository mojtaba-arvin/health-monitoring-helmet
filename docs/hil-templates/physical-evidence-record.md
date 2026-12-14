# Physical HIL evidence record template

**Status: NOT_RUN — TEMPLATE ONLY.** This document contains no physical observations and cannot be submitted as a passing HIL manifest.

## Profile and assembly identity

- Profile ID / revision: UNVERIFIED
- Board / PCB revision: UNVERIFIED
- MCU / silicon revision: UNVERIFIED
- Fitted device roles, vendor, model, revision and lot: UNVERIFIED
- Assembly serial / controlled drawing revision: UNVERIFIED
- Wiring, pin map, rails and level translation: UNVERIFIED
- Firmware commit SHA: UNSET
- Driver/configuration SHA: UNSET

## Procedure and personnel

- Procedure ID / revision / SHA-256: UNSET
- Operator role and qualification evidence: UNVERIFIED
- Site / environment: UNVERIFIED
- Start/end timestamps and clock source: UNSET
- Deviations and stop events: NONE RECORDED — NOT RUN

## Instruments and calibration

| Instrument role | Manufacturer/model/serial | Calibration certificate | Validity at test | Status |
|---|---|---|---|---|
| Voltage measurement | UNSET | UNSET | UNSET | NOT_RUN |
| Current measurement | UNSET | UNSET | UNSET | NOT_RUN |
| Temperature measurement | UNSET | UNSET | UNSET | NOT_RUN |
| Timing / logic measurement | UNSET | UNSET | UNSET | NOT_RUN |
| Reference measurement (if applicable) | UNSET | UNSET | UNSET | NOT_RUN |

## Test result register

| Test ID | Profile applicability | Input / load / stimulus | Observable | Acceptance source and revision | Result | Evidence reference |
|---|---|---|---|---|---|---|
| HIL-IDENTITY | Required | Exact assembled profile | Identity and revision match | Controlled profile | NOT_RUN | UNSET |
| HIL-ELECTRICAL | Required | Approved safe procedure | Rails, polarity, levels, isolation, back-power | Profile design + component datasheets | NOT_RUN | UNSET |
| HIL-DRIVER | Per fitted role | Startup, self-test and typed sample | Validity, units, timestamps, faults | Sensor contract + datasheet | NOT_RUN | UNSET |
| PWR-NORMAL | Required | Normal operating states | Synchronized rail/current trace | Selected component/profile limits | NOT_RUN | UNSET |
| PWR-PEAK | Required | Concurrent peak load | Transient and reset behavior | Selected component/profile limits | NOT_RUN | UNSET |
| PWR-BROWNOUT | Required | Approved controlled supply profile | POF/BOR/reset ordering and recovery | Exact silicon errata + approved procedure | NOT_RUN | UNSET |
| PWR-CHARGE | If fitted | Charge/USB/battery scenarios | Reverse current, temperature, safe stop | Selected power-path specifications | NOT_RUN | UNSET |
| PWR-STORAGE | If persistent storage fitted | Interrupted writes/restarts | No partial record accepted | Selected storage specification | NOT_RUN | UNSET |
| IRDA-SIR | Only if profile includes IrDA SIR | Approved TX/RX stimulus | Electrical/timing/jitter conformance | Exact transceiver/controller specifications | NOT_APPLICABLE_PENDING_PROFILE | UNSET |

## Failure and preservation

- Failed/interrupted run references: NONE — NOT_RUN
- Raw instrument data location and controlled access reference: UNSET
- Derived summary hashes: UNSET
- Deviation / incident record: UNSET
- Evidence manifest path and SHA-256: UNSET
- Reviewer / acceptance disposition: UNSET

Never replace a failed or interrupted run with a clean result. Do not put raw human data, direct identifiers, credentials or uncontrolled instrument dumps in GitHub or CI artifacts. Host tests and Renode are not physical HIL.
