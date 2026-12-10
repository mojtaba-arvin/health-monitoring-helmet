# ADR 0015: M1 physiological algorithm acceptance boundaries

- Status: ACCEPTED — EVIDENCE-BACKED M1 ALGORITHM SCOPE
- Date: 2026-11-25
- Decision method: evidence-backed research and documented trade-offs under ADR 0017
- Depends on: ADR 0005 (dataset rights), ADR 0006 (raw sensor candidates/contract), ADR 0012 (non-numeric alert semantics)

## Decision

Adopt the conservative M1 algorithm scope and evaluation boundary below:

1. **Heart rate:** implement a non-diagnostic HR trend estimator only when the PPG signal-quality gate is satisfied. Benchmark a deterministic adaptive beat/periodicity baseline against a compact learned PPG+IMU alternative using participant-wise splits. Do not assume the simpler model is accurate enough under motion; the 2025 comparative benchmark favours deep-learning methods in dynamic conditions, but it does not validate this helmet placement.
2. **SpO2:** defer numeric SpO2 calculation, display, and alerts. M1 may acquire raw optical channels and report sensor/data quality only. No ratio-of-ratios calibration, numeric output, threshold, or accuracy claim until final optical geometry and a suitable reference validation protocol are approved and executed.
3. **Fall/motion:** a helmet-mounted IMU may emit a generic motion/impact event candidate for software evaluation. It must not emit a confirmed fall classification or trigger a fall-danger alert. Existing public fall datasets do not validate helmet-only classification in occupational use.
4. **Evaluation:** use participant-wise (not overlapping-window random) splits; report per-subject error and coverage for HR, event sensitivity/false alarms/latency for motion events, and no SpO2 performance metric until arterial co-oximetry reference data exist.
5. **Claims and alerts:** No medical, diagnostic, emergency-response, physiological-accuracy, or fall-detection claim; numeric HR/SpO2/fall/sensor-fault thresholds remain UNSET and disabled.

This decision authorizes only the conservative software implementation scope above. It does not validate physiological accuracy, authorize numeric thresholds, or authorize participant studies. Any scope expansion requires updated sources, an ADR revision, acceptance criteria, tests, and exact-head CI. Human-participant research remains subject to applicable external ethics approval, consent, and data rights.

## Context and evidence boundaries

M1 has selected MAX86141 and ICM-42686-P as design-stage preferred candidates. This does not establish final placement, optical geometry, LED wavelengths/current, sample rate, calibration, board/MCU, or power architecture. ADR 0006 defines raw timestamped sensor data; it does not establish a physiological measurement model.

### Heart rate from PPG

- PPG-DaLiA contains wrist BVP at 64 Hz, wrist acceleration at 32 Hz, and ECG reference data for 15 participants during daily activities. It is suitable for non-commercial algorithm prototyping under the conservative rights entry in ADR 0005, but its wrist placement and small cohort do not validate a helmet optical site.
- A 2025 benchmark compared 11 open-source PPG+accelerometer HR algorithms on a common real-world dataset. Deep-learning methods outperformed model-based and non-accelerometer-corrected methods in dynamic conditions; the authors called for broader and more diverse datasets. This is a reason to benchmark both families, not proof that a learned model generalizes to this product.
- BIDMC is an ICU waveform dataset with PPG/ECG and 1 Hz monitor numerics. It may be useful for exploratory signal-processing checks under its conditional rights, but it is not a free-living wearable cohort and monitor-derived SpO2 numerics are not arterial co-oximetry ground truth.

### SpO2

- ISO 80601-2-61:2026, Edition 3, is the current published pulse-oximeter equipment standard. The repository has not licensed or reviewed the full normative text; clause-level requirements and any conformity claim are UNVERIFIED. Referencing the standard does not imply compliance or medical-device status.
- FDA's January 2025 pulse-oximeter guidance is a draft, non-binding, and explicitly not for implementation. When finalized, it will represent FDA's current thinking for medical-purpose pulse oximeters; it does not replace the 2013 final guidance while still in draft. The 2013 guidance describes comparison against simultaneous arterial co-oximetry, but references the older ISO 80601-2-61:2011 edition; it is cited only for the reference-measurement concept, not as the current standard.
- FDA materials describe accuracy limitations associated with factors such as perfusion, skin pigmentation, skin temperature, and other conditions. Public wrist PPG or ICU monitor numerics cannot calibrate a helmet's optical stack or establish SpO2 accuracy.
- A valid SpO2 validation plan requires the final sensor/optical configuration and an appropriate reference protocol using simultaneous arterial co-oximetry across the intended range and relevant participant characteristics. This is not available in M1.

### Helmet IMU and fall classification

- SisFall uses a waist-mounted device; its simulated-fall cohort includes only one older participant performing falls.
- UP-Fall used five body-worn IMUs, including neck and waist, with 17 healthy young participants performing simulated falls.
- A 2024 placement study included head-mounted IMUs among 12 body locations, but its strongest configuration combined lower-body locations and used simulated falls. It does not validate helmet-only fall classification for workers.
- A helmet IMU measures head kinematics, not whole-body centre-of-mass or posture. Normal head movement, helmet impacts, and body falls may produce overlapping signals. Until placement-specific evidence exists, the only defensible software output is a generic motion/impact candidate.

## Proposed signal and output contract

| Signal/output | Canonical unit or representation | M1 behaviour |
|---|---|---|
| PPG input | Raw ADC counts per optical channel; monotonic timestamp in µs; configuration metadata | Acquire only; preserve channel identity and saturation/stale/bus fault flags |
| IMU input | Raw accelerometer/gyroscope counts plus sensor configuration metadata | Acquire only; conversions to m/s² and rad/s require validated scale metadata |
| HR estimate | beats/min (bpm) | Non-diagnostic trend only when quality is acceptable; otherwise no value with an explicit invalid/degraded state |
| SpO2 estimate | percent (%) | No numeric value in M1; output disabled |
| Motion event | Enum: MOTION_OR_IMPACT_CANDIDATE | Candidate only; never label FALL_CONFIRMED |
| Signal quality | GOOD / DEGRADED / INVALID / UNKNOWN | Explicit state; no normative numeric SQI cutoff in this ADR |

No sample rate, filter corner, peak prominence, motion threshold, confidence cutoff, calibration coefficient, debounce duration, or recovery window is selected here. These depend on final sensor configuration, data, and validation.

## Evaluation protocol

### HR
- Compare the deterministic adaptive beat/periodicity baseline with a compact learned PPG+IMU alternative.
- Use participant-wise splits; never randomly split overlapping windows from the same participant across train/test.
- Reference: ECG, aligned by timestamp with documented synchronization and missing-data handling.
- Report per-participant MAE, median absolute error, 95th-percentile absolute error, valid-window coverage, and stratification by rest/activity/motion.
- Do not report aggregate accuracy without coverage and per-participant results.

### SpO2
- No M1 algorithm benchmark or numeric output.
- Before any later SpO2 validation, define simultaneous arterial co-oximetry reference, controlled oxygen-desaturation protocol, intended range, skin-pigmentation representation, perfusion/motion conditions, device configuration, ethics, and applicable regulatory path.
- ARMS/bias/precision metrics are not meaningful without the required reference data and protocol.

### Motion/fall events
- Public simulated datasets may test parser/feature code only where rights permit; they are not real-world validation.
- Use participant-wise splits and report event sensitivity, false alarms per wearer-hour/day, detection latency, and false positives during representative activities of daily living.
- A helmet-only model must not be described as a validated fall detector without placement-specific occupational evidence.

## Alternatives considered

1. **Full SpO2 and confirmed fall detection in M1:** rejected. No final optical configuration, arterial co-oximetry protocol, or helmet-placement fall validation exists.
2. **Helmet IMU directly classifies falls:** rejected for M1. The available literature is dominated by waist/torso/multi-site sensors and simulated falls; head-only occupational validity is unproven.
3. **Choose a fixed HR algorithm solely from published accuracy:** rejected. The 2025 benchmark shows algorithm-family trade-offs under motion, while PPG-DaLiA is small and wrist-mounted. Benchmark both candidate families before selecting a production estimator.
4. **Use a public dataset's monitor SpO2 numerics as calibration ground truth:** rejected. Monitor-derived labels are not simultaneous arterial co-oximetry.

## Evidence and external prerequisites

This ADR records the evidence-backed M1 algorithm scope and evaluation rules. It does not establish or claim:
- No M1 algorithm benchmark or numeric output is approved or claimed by this ADR.
- numeric physiological or fall thresholds;
- operational alert activation;
- final sensor placement, board/MCU, sampling, optical geometry, calibration, or procurement;
- participant recruitment, data collection, or a clinical/occupational study;
- medical-device compliance or external product claims.

Any change to this scope requires updated sources, trade-off analysis, an ADR revision, acceptance criteria, and tests. Human-participant research still requires applicable external ethics approval, consent, and data rights.

## References

All sources accessed 2026-11-25.

1. ISO 80601-2-61:2026, Edition 3, Pulse oximeter equipment — Basic safety and essential performance: https://committee.iso.org/standard/84595.html
2. FDA, Pulse Oximeters for Medical Purposes — Non-Clinical and Clinical Performance Testing, Labeling, and Premarket Submission Recommendations, January 2025 Draft Guidance (non-binding): https://www.fda.gov/regulatory-information/search-fda-guidance-documents/pulse-oximeters-medical-purposes-non-clinical-and-clinical-performance-testing-labeling-and
3. FDA, Pulse Oximeter Basics: https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics
4. FDA, Pulse Oximeters — Premarket Notification Submissions [510(k)s], 2013 final guidance (historical reference-measurement context; references an older withdrawn ISO edition): https://www.fda.gov/regulatory-information/search-fda-guidance-documents/pulse-oximeters-premarket-notification-submissions-510ks-guidance-industry-and-food-and-drug
5. Reiss et al., PPG-DaLiA dataset: https://archive.ics.uci.edu/dataset/495/ppg-dalia
6. Sicbaldi et al., Benchmarking open-source algorithms for heart rate estimation from motion-corrupted photoplethysmography, 2025, PMID 40714408: https://pubmed.ncbi.nlm.nih.gov/40714408/
7. BIDMC PPG and Respiration Dataset: https://physionet.org/content/bidmc/1.0.0/
8. Sucerquia et al., SisFall: A Fall and Movement Dataset, 2017: https://www.mdpi.com/1424-8220/17/1/198
9. Martínez-Villaseñor et al., UP-Fall Detection Dataset, 2019: https://www.mdpi.com/1424-8220/19/9/1988
10. Teng et al., Analyzing Optimal Wearable Motion Sensor Placement for Accurate Classification of Fall Directions, 2024: https://www.mdpi.com/1424-8220/24/19/6432

## Unverified items

- Full normative text and clause-level obligations of ISO 80601-2-61:2026.
- Helmet optical geometry, red/IR channel details, final sampling configuration, and calibration feasibility.
- HR algorithm performance at the final helmet optical site and under the intended work activities.
- Helmet-only fall classification sensitivity and false-alarm rate in occupational conditions.
- Any SpO2 accuracy or calibration claim without simultaneous arterial co-oximetry.
- Dataset licensing changes beyond the conservative registry state in ADR 0005.
