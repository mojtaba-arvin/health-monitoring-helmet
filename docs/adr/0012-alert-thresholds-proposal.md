# ADR 0012: Alert thresholds, state transitions, and fault precedence

- Status: PROPOSED — EVIDENCE-GOVERNED NON-NUMERIC SEMANTICS
- Date: 2026-11-25
- Decision authority: delegated engineering decision for non-numeric state semantics; numeric thresholds and operational alert activation remain disabled until validated evidence exists
- Scope: proposed alert-state semantics and conditions for enabling physiological/fall thresholds
- Decision task: M1-ALERT-THRESHOLDS (#58)

## Context

The product is specified as a non-medical occupational monitoring aid. No target population, final sensor placement, validated sampling rate, validated physiological algorithm, reference instrument protocol, or false-alarm acceptance target has yet been established. A published normal range is not automatically an alert threshold, and a sensor datasheet is not evidence of measurement accuracy on the helmet. The non-numeric state structure in this ADR is agent-owned and may be implemented through documented research, rationale, and tests without a manual approval ceremony; numeric physiological/fall thresholds and operational activation remain disabled until their scientific and safety evidence is sufficient.

The FDA identifies factors that can affect pulse-oximeter accuracy, including circulation/perfusion, skin pigmentation, skin temperature, and motion. The American Heart Association's commonly cited adult resting heart-rate range describes a population-level reference range, not a safe/unsafe occupational alarm threshold. IEC 60601-1-8 is a collateral standard for alarm systems in medical electrical equipment and systems; it is cited only as a design reference for consistent alarm priorities and controls, not as an applicable compliance claim for this non-medical project. SisFall's older-adult fall data are too limited to justify a universal fall threshold: the study included 15 older adults, but only one older participant performed the simulated falls.

## Proposed decision

**Keep all numeric HR, SpO2, and fall thresholds disabled and UNSET.** Numeric thresholds remain UNSET until validated evidence exists. This is the default safety boundary for the non-numeric state machine. Do not enable physiological or fall danger alerts until the algorithm acceptance ADR, target-population rationale, reference measurement protocol, sensor validity rules, false-positive/false-negative evaluation, documented hazard analysis, and exact-head verification are complete.

### Proposed threshold table

| Signal/event | Entry threshold | Recovery threshold | Debounce/window | Default state |
|---|---|---|---|---|
| High/low heart rate | UNSET | UNSET | UNSET | Disabled |
| Low SpO2 | UNSET | UNSET | UNSET | Disabled |
| Fall-event confidence | UNSET; owned by ADR 0015 after sensor decision | UNSET | UNSET; derived from validated algorithm windows | Disabled |
| Sensor stale/disconnect/FIFO/self-test fault | UNSET timeout; derive only after validated sampling and driver contract | UNSET valid-sample recovery window | UNSET | Fault reporting only after fault contract is documented and tested |

The AHA resting-rate reference and any published SpO2 guidance must not be copied into this table as product thresholds. Threshold values require an explicit target population, use context, measurement validity, and validated algorithm.

## Proposed alert state machine

### States

- INFO: informational event; non-latching.
- WARNING: non-emergency condition; separate entry and recovery thresholds; numeric values remain UNSET.
- DANGER: high-priority event; latching.
- FAULT: measurement path is unavailable, stale, invalid, saturated, overrun, or failed self-test.

### Debounce and hysteresis

- Evaluate physiological conditions only on valid, fresh samples/windows.
- Use consecutive valid windows for entry debounce; the window length and count remain UNSET until sample rates and algorithm windows are validated.
- Use separate entry and recovery thresholds. Recovery must include a validated hysteresis margin; its numeric value remains UNSET.
- Invalid or stale samples must not be interpreted as a normal value and must not clear WARNING or DANGER.
- Do not use a single noisy sample to create a physiological DANGER event.

### Latching and acknowledgement

- DANGER remains latched after its triggering condition until the condition is shown to have cleared using valid data for an validated recovery window and the event is acknowledged.
- Acknowledgement silences/records the acknowledgement; it does not by itself clear the condition or remove the latch.
- A lost sensor signal must not clear an existing DANGER event.
- INFO is non-latching. WARNING clear behaviour uses the validated recovery rule. FAULT remains visible until the source fault is resolved and valid samples resume for an approved recovery window.

### Fault precedence

- An active DANGER is never overwritten or cleared by a later FAULT.
- FAULT may coexist with DANGER and must identify which measurement path became invalid.
- When no DANGER is active, FAULT takes precedence over WARNING and INFO because the system cannot safely evaluate physiological conditions from invalid data.
- While a relevant sensor is faulted or stale, suppress new physiological threshold evaluations from that sensor; preserve existing latched events.
- A fault in one sensor must not silently invalidate unrelated sensor channels.

## Conditions required before enabling numeric thresholds

1. M1-ALGORITHM-DECISIONS (#56) is completed and its acceptance method is approved.
2. The exact sensor candidates, placement, sample rates, quality flags, and calibration procedure are validated.
3. A reference measurement protocol and target population are approved before any participant data collection.
4. The algorithm is evaluated against the approved datasets and reference measurements, with sensitivity, specificity, latency, and false-alert burden reported.
5. A documented hazard analysis defines the consequence of missed, delayed, duplicate, or false alerts; any material change to accepted risk requires documented hazard rationale and verification.
6. Numeric entry/recovery thresholds, physiologically meaningful debounce/recovery windows, fault timeouts, and operational alert activation are selected through an ADR, validated against the target population and reference measurements, tested, and versioned. No peer review is required.

Until all conditions are met, the runtime must not ship active physiological or fall danger thresholds. This ADR proposes state semantics only; it does not authorize a medical claim, emergency response promise, or clinical decision.

## Helmet-mounted IMU limitation

The proposed IMU is mounted in the helmet, so it observes head kinematics rather than whole-body centre-of-mass or posture. Published fall-detection datasets commonly place inertial sensors at the waist, pelvis, thigh, chest, wrist, ankle, or neck; those results cannot be transferred directly to a helmet-only installation. UP-Fall used five body-worn IMUs (including neck and waist) with 17 healthy young participants performing simulated falls. SisFall used a waist-mounted device; only one older participant performed the simulated falls. A 2024 sensor-placement study included head-mounted IMUs among 12 body locations, but its most effective configuration combined lower-body sites, and participants performed simulated falls. These studies do not validate helmet-only fall classification in occupational use.

Until the algorithm decision task and an appropriate placement-specific validation plan are approved, a helmet IMU may emit only a generic motion/impact candidate for software evaluation. It must not emit a confirmed fall classification or a physiological/emergency alert. Whether the product should add a body-worn sensor or retain helmet-only event candidates is a separate evidence-backed product decision.

## Alternatives considered

- Copy adult resting HR or home SpO2 guidance into firmware: rejected because those values are not validated occupational alarm thresholds and do not account for the helmet's sensor site or measurement uncertainty.
- Use a single raw-acceleration threshold for falls: rejected because sensor mounting, impact range, activity context, and the target population change the signal distribution; the available fall datasets do not justify a universal value.
- Let FAULT replace DANGER: rejected because loss of measurement must never erase an already active high-priority event.
- Clear DANGER on acknowledgement alone: rejected because acknowledgement is not evidence that the underlying condition resolved.

## Sources

- FDA, Pulse Oximeter Basics (accuracy factors and general-wellness limits): https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics
- FDA, Pulse Oximeters for Medical Purposes — January 2025 Draft Guidance (non-binding; medical-purpose scope): https://www.fda.gov/regulatory-information/search-fda-guidance-documents/pulse-oximeters-medical-purposes-non-clinical-and-clinical-performance-testing-labeling-and
- ISO 80601-2-61:2026, Edition 3 (current published standard; scope reference only, no compliance claim): https://committee.iso.org/standard/84595.html
- American Heart Association, Target Heart Rates: https://www.heart.org/en/healthy-living/fitness/fitness-basics/target-heart-rates
- IEC 60601-1-8:2006+AMD1:2012+AMD2:2020, alarm systems for medical electrical equipment: https://webstore.iec.ch/en/publication/67388
- SisFall dataset paper and supplementary-material reference: https://www.mdpi.com/1424-8220/17/1/198
- UP-Fall Detection Dataset paper: https://www.mdpi.com/1424-8220/19/9/1988
- Teng et al., Analyzing Optimal Wearable Motion Sensor Placement for Accurate Classification of Fall Directions (2024): https://www.mdpi.com/1424-8220/24/19/6432

Sources accessed: 2026-11-25. ISO 80601-2-61:2017 is withdrawn and superseded by the 2026 third edition. The 2025 FDA guidance remains a draft and is not a binding requirement.
