# ADR 0020: Sensor degradation and trustworthy measurement-state semantics

- Status: Proposed engineering contract; research decision recorded, implementation pending
- Date: 2026-11-30
- Scope: Platform-independent interpretation of PPG/optical and IMU observation quality, sensor health, freshness, and recovery
- Related: Issue #187; ADR 0015; ADR 0006; ADR 0009; requirements SYS-01, SYS-02, FR-01, FR-02, FR-03, FR-04, FR-09; hazards HAZ-01, HAZ-02, HAZ-03, HAZ-04, HAZ-05, HAZ-08

## 1. Decision summary

Use a **multi-axis, fail-visible measurement-state model**. Do not collapse sensor health, individual sample quality, estimator availability/confidence, and alert state into one boolean or one enum.

The core contract shall distinguish:

1. **Sensor health** — whether a sensor/transport is operational, degraded, faulted, recovering, or unknown.
2. **Sample quality** — whether this observation is usable, degraded-but-retained, or unusable, with explicit reason codes and provenance.
3. **Estimate availability** — whether an estimate is current, explicitly stale, or unavailable. A last-known value must never be rendered as current or healthy.
4. **Algorithm confidence** — a separate algorithm output, not inferred from sensor health or a single quality flag.
5. **Alert state** — remains governed by the alert state machine and its independent hazard policy; a quality state is not itself a danger or medical diagnosis.

This is a platform-independent semantic contract, not a sensor-driver design, physiological algorithm, threshold selection, or performance claim. No numeric quality, freshness, hysteresis, or physiological thresholds are selected by this ADR.

## 2. Context and evidence

The existing core already rejects non-usable `InputStatus` values and enforces strictly increasing per-device timestamps and sequence numbers. That is a useful fail-closed baseline, but a single `Valid/Fault/Missing/Stale/Saturated/Invalid/TransportFault/DeviceFault/FifoOverrun` observation status cannot fully express persistent degradation, partial modality loss, recovery, or the difference between sensor health and the quality of one sample.

### 2.1 PPG contact and optical quality

Yang et al. (2026) reviewed 21 studies of wearable reflectance PPG contact conditions. The review found substantial heterogeneity in how force/pressure and contact geometry are defined and reported, and describes associations between contact conditions and AC/DC components, waveform morphology, signal-quality indices, and downstream estimation. The review explicitly distinguishes total contact force from pressure over effective contact area; they must not be treated as interchangeable when geometry is unknown. Its evidence is mainly short-term and controlled, with limited free-living validation. This supports tracking contact/optical degradation and uncertainty, but does **not** justify a universal pressure target or transferable signal-quality threshold.

- Yang C, Xie J, He Z, Li J. *Mechanical Contact Conditions in Wearable Reflectance Photoplethysmography: Scoping Review*. JMIR Mhealth Uhealth. 2026;14:e99333. DOI: 10.2196/99333. https://mhealth.jmir.org/2026/1/e99333
- PubMed record: https://pubmed.ncbi.nlm.nih.gov/42636044/

### 2.2 IMU placement and real-world generalization

Mou et al. (2026) synthesized 20 studies of wearable fall prediction and reported pooled sensitivity of 0.55 (95% CI 0.42–0.67) and specificity of 0.89 (95% CI 0.84–0.93), with performance heterogeneity and possible influence from sensor placement, population, and sample size. Those figures concern the reviewed prediction studies and are **not** estimates for this helmet or its detector. A 2026 scoping review of fall-detection/pre-impact technologies reports that more than half of the 243 included studies relied primarily on laboratory-simulated falls; its real-world validated subgroup was small and operational evidence remained limited. These reviews justify explicit placement/configuration uncertainty and separating simulation from field evidence.

- Mou C, Yan X, Miao X, Zhu L. *Accuracy of wearable devices in predicting falls in older adults: a systematic review and meta-analysis*. Front Public Health. 2026;14:1778750. DOI: 10.3389/fpubh.2026.1778750. https://www.frontiersin.org/journals/public-health/articles/10.3389/fpubh.2026.1778750/full
- *Fall detection and pre-impact prediction technologies in older adults: a scoping review of translational maturity and public health integration*. Front Public Health. 2026. DOI: 10.3389/fpubh.2026.1737644. https://www.frontiersin.org/journals/public-health/articles/10.3389/fpubh.2026.1737644/full

### 2.3 Candidate component capabilities are not end-to-end validity

The current candidate records name MAX86141 and ICM-42686-P; neither is an approved physical configuration. The MAX86140/MAX86141 Rev. 5 datasheet documents ambient-light cancellation, configurable optical ADC ranges, a 128-word FIFO, and programmable acquisition settings. The ICM-42686-P datasheet DS-000348 Rev. 1.4 documents selectable full-scale ranges, digital filters, timestamps/FSYNC options, and FIFO packet configuration. These features expose useful driver-level diagnostics (e.g. range/saturation and FIFO overrun), but they do not prove that a board, optical geometry, mounting, sample rate, or signal-quality algorithm is selected or validated.

- Analog Devices, *MAX86140/MAX86141 Data Sheet*, Rev. 5, 2023-08-24. https://www.analog.com/media/en/technical-documentation/data-sheets/max86140-max86141.pdf
- TDK InvenSense, *ICM-42686-P Datasheet*, DS-000348, Rev. 1.4. https://invensense.tdk.com/wp-content/uploads/documentation/ds-000348__icm-42686-p-datasheet.pdf
- TDK product documentation index: https://www.invensense.tdk.com/en-us/products/motion-tracking/6-axis/icm-42686-p

Access date for all sources: 2026-11-30.

## 3. Failure-mode catalogue and required semantics

| Failure mode | Observable evidence (candidate signals; not guaranteed) | Required semantic response | Residual uncertainty |
|---|---|---|---|
| PPG detached / poor contact | Missing optical pulsatility, abrupt DC/AC change, contact diagnostic if available | Mark affected samples degraded/unusable; health becomes degraded or faulted only according to persistence policy; suppress new physiological estimates when contract says unusable | Optical features cannot uniquely distinguish detachment from perfusion, placement, or motion |
| Excessive/variable contact | Waveform morphology or AC/DC changes; force/pressure sensor only if present | Preserve contact-quality reason; do not assume tighter contact is better | No universal force/pressure limit; geometry and tissue response differ |
| Motion artifact | IMU activity plus PPG morphology/quality change | Mark PPG quality independently; use IMU only as contextual evidence, never as proof that PPG is valid | Motion and physiological changes may be correlated; IMU/PPG share mounting and motion conditions |
| Ambient-light interference / transient | Optical front-end status, clipping, baseline disturbance, AFE diagnostics | Reject saturated/corrupt observations; retain exact cause when known | On-chip ambient cancellation does not prove immunity in the final enclosure |
| Optical ADC saturation / clipping | AFE range/status or rail-like raw counts | Sample unusable; do not clamp into plausible physiological values | Driver must confirm exact part/revision and register semantics |
| Stuck-at / flatline / implausible constant stream | Repeated identical or low-variance raw samples over a defined window | Mark degraded, then unavailable/fault only under a separately validated detector policy | A true stable signal can resemble a stuck sensor; no threshold selected here |
| LED/AFE thermal or baseline drift | Temperature, baseline, or trend diagnostics where available | Track drift as quality context; never silently recalibrate away discontinuities | Candidate vendor guidance is not an end-to-end validated drift detector |
| IMU full-scale clipping | Range/status bits or repeated extrema | Mark affected axis/sample unusable or degraded; retain clipping cause | Selected range and mounting remain unapproved |
| IMU bias/drift / orientation change | Self-test, startup baseline, temperature, calibration and mounting metadata | Expose calibration/configuration state separately from sample validity | No calibration method or acceptable drift budget selected |
| IMU placement / loosened mount | Installation/configuration mismatch, changed orientation, inconsistent modality context | Mark configuration/placement unknown or degraded; do not reinterpret axes silently | Helmet fit and mechanical mounting require physical verification |
| FIFO overrun / transport loss | Sensor FIFO status, bus error, missing sequence, queue overrun | Record a gap and explicit loss count; do not synthesize missing samples | Device-specific status and recovery require driver conformance |
| Timestamp regression / duplicate / reset | Non-increasing timestamp or sequence, clock reset indication | Reject ordering violation; begin a new explicit time epoch only through a reset/reinitialization contract | Clock-source wrap/reset behavior is platform-specific |
| Partial channel / modality loss | One PPG channel or IMU axis absent while another remains | Preserve per-channel health; do not mark the entire multi-channel sensor healthy by majority vote | Fusion must declare which inputs are required for each output |
| Contradictory modalities | PPG and IMU/context disagree or one is degraded | Preserve both states and disagreement reason; do not let one modality erase the other's fault | Correlated failures mean agreement is not independent validation |

The catalogue is a design inventory. Detection thresholds, sample windows, sensor-specific status bits, and rates remain UNVERIFIED until exact components and acquisition configuration are selected and tested.

## 4. State model

### 4.1 Orthogonal state axes

- **Sensor health:** `UNKNOWN`, `HEALTHY`, `DEGRADED`, `FAULT`, `RECOVERING`.
- **Sample quality:** `GOOD`, `DEGRADED`, `UNUSABLE`.
- **Estimate availability:** `CURRENT`, `STALE`, `UNAVAILABLE`.
- **Confidence:** algorithm-defined and independently versioned; no universal numeric or ordinal confidence scale is imposed here.

Each sample/result carries a reason set (e.g. `CONTACT_LOSS`, `MOTION_ARTIFACT`, `SATURATED`, `FIFO_OVERRUN`, `TIMESTAMP_INVALID`, `CALIBRATION_UNKNOWN`, `PARTIAL_CHANNEL`). Unknown causes remain `UNKNOWN`; adapters must not guess.

### 4.2 Transition semantics

1. Startup begins `UNKNOWN`; it becomes `HEALTHY` only after the driver reports ready and required configuration/self-check conditions are satisfied.
2. A single unusable sample invalidates that sample immediately. It does not automatically prove a permanent device fault.
3. Repeated, persistent, or device-reported degradation may transition sensor health to `DEGRADED`; explicit unrecoverable device/transport faults may transition to `FAULT`.
4. Recovery begins as `RECOVERING`. It must satisfy an explicit recovery predicate and hysteresis policy before returning to `HEALTHY`; no one-good-sample recovery is assumed.
5. A new fault during recovery returns to `DEGRADED` or `FAULT` according to the fault class; transitions must be deterministic and replayable.
6. A sensor fault does not itself select WARNING/DANGER or a physiological value. Alert mapping remains a separate reviewed policy and must preserve the existing explicit FAULT semantics.
7. For multi-channel sensors, channel states remain independent; aggregate health is derived by a declared consumer policy, not by dropping the failed channel silently.

### 4.3 Freshness, ordering, and time epochs

- Use injected monotonic time and per-device sequence numbers already defined by the core.
- Equal/decreasing timestamps and non-increasing sequence numbers are rejected; never wrap or sort samples into apparent validity.
- A detected device/clock reset starts a new explicit epoch. Samples from different epochs are not compared as one continuous time series without a documented mapping.
- Gaps and delayed batches remain visible. Freshness limits must be supplied by a versioned consumer contract; this ADR sets no sample rate or timeout.
- A last-known estimate may be displayed only with its original timestamp and explicit `STALE` state. It must not be used as a current input to downstream safety logic unless that consumer contract explicitly allows it.

## 5. Alternatives considered

### A. Single valid/invalid boolean

Rejected. It loses the distinction between sample-local corruption, persistent device health, recoverable degradation, stale estimates, and partial channel loss. It also makes diagnostics and recovery policy opaque.

### B. One numeric signal-quality index with a universal threshold

Rejected. PPG contact evidence is heterogeneous and geometry-dependent; IMU quality depends on range, mounting, sampling, and task. A scalar threshold would create false precision and cannot express transport, timing, configuration, or partial-modality faults.

### C. Independent per-sensor flags without a shared semantic model

Rejected as the sole contract. It preserves local detail but encourages inconsistent meanings across drivers, simulator, gateway, and dashboard. Sensor-specific reason codes remain necessary, but must map to shared axes.

### D. Orthogonal shared state axes plus sensor-specific reasons

Selected. This preserves local evidence and uncertainty while allowing deterministic cross-platform consumers. It does not require sensor fusion or a specific signal-quality algorithm.

## 6. Consequences and implementation sequence

1. Extend the HAL/core contract with explicit sensor-health, per-sample quality, reason, channel identity, and time-epoch semantics without introducing hardware dependencies into `no_std` core.
2. Define per-sensor adapters that map only documented register/status information into shared reason codes; unknown diagnostics remain unknown.
3. Extend the deterministic simulator with contact loss, motion artifact, ambient-light disturbance, saturation, stuck-at, drift, range clipping, FIFO overrun, missing/out-of-order samples, reset, and partial-channel cases.
4. Make consumers declare which modalities/channels are required and how `DEGRADED`, `STALE`, and `UNAVAILABLE` affect each output.
5. Add dashboard/gateway representations for stale, degraded, faulted, recovering, partial, and lost data without implying a current healthy value.
6. Keep physical placement, force, calibration, thresholds, and performance claims blocked on selected hardware and appropriate verification.

## 7. Executable acceptance contract

The following cases define expected behavior for future core/HAL/simulator contract tests. They are test specifications, not claims that tests have already been implemented or run.

| Case | Input/fault injection | Expected result |
|---|---|---|
| First valid sample | No prior cursor; valid sample | Accepted; sensor health remains unknown until driver readiness predicate is met |
| Explicit device fault | Device reports fault | Sample unusable; exact fault reason preserved; estimate unavailable |
| Single transient bad sample | One saturated or corrupt observation | Only that sample rejected; no fabricated value; health transition follows explicit policy |
| Persistent degradation | Repeated contact/motion/range quality failures | Health degrades according to versioned policy; reason history retained |
| Recovery | Fault clears, then valid observations satisfy recovery predicate | State remains recovering until predicate and hysteresis pass |
| Re-fault during recovery | Invalid observation before recovery completes | Recovery aborted; state returns to degraded/faulted deterministically |
| Missing/stale data | Expected observation absent or late | Estimate becomes stale/unavailable per consumer freshness contract; last-known value retains timestamp |
| Duplicate/out-of-order | Timestamp or sequence repeats/regresses | Reject; do not reorder or silently reset |
| Clock/device reset | Explicit reset and new epoch | Old/new epoch boundary recorded; no false elapsed-time continuity |
| FIFO overrun | Driver reports overflow or sequence gap | Loss count/gap surfaced; no interpolated healthy sample |
| Partial channel loss | One optical channel fails while another remains | Failed channel remains explicit; consumer aggregate policy decides availability |
| Contradictory modalities | PPG degraded while IMU valid, or vice versa | Preserve independent states; no majority-vote healing |
| Replay determinism | Same ordered events, config and epochs replayed | Identical state transitions and reason outputs |

## 8. Requirements, hazards, and verification mapping

- SYS-01 / HAZ-08: strict timestamp and sequence ordering; test duplicate, regression, reset, and gap semantics.
- SYS-02 / HAZ-01: missing, saturated, invalid, and disconnected input never becomes a plausible healthy value.
- FR-01, FR-02 / HAZ-02: PPG quality and IMU context remain separate; no unsupported HR/SpO2 output on unusable input.
- FR-03 / HAZ-03: impact/fall candidates cannot treat sensor clipping, missing data, or placement uncertainty as a valid event.
- FR-04 / HAZ-04: mounting/configuration uncertainty is explicit; no silent axis remapping.
- FR-09 / HAZ-01, HAZ-02: sensor degradation remains observable and alertable through the existing fault path.
- FR-05 / HAZ-05: measurement quality and alert state are separate; state transitions are exhaustive and deterministic.

## 9. Unresolved assumptions and residual risks

- Exact board, optical sensor, IMU, package, revision, optics, mounting, enclosure, and sensor placement are not selected or physically verified.
- No validated contact-force/pressure range, PPG SQI, motion-artifact threshold, stuck-sensor detector, freshness timeout, hysteresis count/duration, drift limit, IMU range, calibration tolerance, or sampling rate is defined.
- Sensor/clock diagnostics may be incomplete or correlated; software cannot always distinguish poor contact, low perfusion, motion, ambient light, and actual physiological change.
- Helmet movement, vibration, impact, fit, and cable strain may create correlated PPG/IMU degradation.
- Simulator tests establish deterministic software behavior only. They do not establish physiological accuracy, fall-detection performance, worker safety, physical mounting, or hardware behavior.
- Real-world validation requires the applicable privacy/legal, ethics, consent, data-owner, and safety prerequisites. No such authorization is asserted here.

## 10. Decision status

This ADR establishes the proposed semantic model and implementation/test contract for review through the repository's normal exact-head validation. It does not close M2, authorize firmware or hardware activity, set numeric parameters, or make medical, scientific, worker-safety, or performance claims.

## Sources

1. Yang C, Xie J, He Z, Li J. 2026. DOI: 10.2196/99333. https://mhealth.jmir.org/2026/1/e99333
2. Mou C, Yan X, Miao X, Zhu L. 2026. DOI: 10.3389/fpubh.2026.1778750. https://www.frontiersin.org/journals/public-health/articles/10.3389/fpubh.2026.1778750/full
3. 2026 fall-detection/pre-impact translational-maturity scoping review. DOI: 10.3389/fpubh.2026.1737644. https://www.frontiersin.org/journals/public-health/articles/10.3389/fpubh.2026.1737644/full
4. Analog Devices. MAX86140/MAX86141 Data Sheet, Rev. 5, 2023-08-24. https://www.analog.com/media/en/technical-documentation/data-sheets/max86140-max86141.pdf
5. TDK InvenSense. ICM-42686-P Datasheet DS-000348, Rev. 1.4. https://invensense.tdk.com/wp-content/uploads/documentation/ds-000348__icm-42686-p-datasheet.pdf
