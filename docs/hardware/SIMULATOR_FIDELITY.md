# Simulator fidelity and evidence contract

## Purpose

This document records what the deterministic simulator computes, which inputs control each result, how parameter sensitivity is exposed, and what remains unknown. It is a software-fidelity contract, not a claim that the models reproduce a physical helmet.

Models use explicit scenario parameters and deterministic seeds. A profile `source_revision` hash makes a fixture reproducible; it does not turn an assumed value into a manufacturer specification or measured parameter.

## Evidence classes

| Class | Meaning | Permitted conclusion |
|---|---|---|
| `SIMULATED` | Deterministic output from an explicit software fixture/model and seed. | Software behavior and regression only. |
| `ANALYTIC` | Arithmetic derived from declared source-backed inputs, such as a rail voltage/current range. | The stated calculation for those inputs only. |
| `MEASURED` | Physical instrument or field measurements with traceable setup and calibration. | None in the current simulator/reference-design evidence set. |
| `UNKNOWN` | A required input or source-backed value is absent. | Unknown is not zero and must not be estimated by guess. |
| `UNVERIFIED` | A physical, calibration, safety, clinical, environmental, or RF property has not been tested. | No acceptance or performance claim. |

No sample physical circuit or calibrated measurement dataset was available for a model-to-hardware comparison. No measured comparison has been performed.

## Circuit behavior model

Implementation: `sim/circuit/model.py`; package contract: `sim/circuit/README.md`; regression: `tests/test_circuit_behavior.py`.

Every configuration/result type is covered here:

- `PowerState`: explicit `ACTIVE`, `SLEEP`, or `TRANSMIT` scenario state.
- `AdcConfig`: resolution bits, reference voltage, thermal-noise standard deviation in LSB, and optional supply-coupling coefficient.
- `SensorBiasConfig`: explicit bias offset and random standard deviation.
- `PowerProfile`: explicit active/sleep/transmit current assumptions.
- `SupplyDropConfig`: explicit nominal voltage and lumped internal resistance.
- `DeviceCircuitProfile`: device/profile identifiers, immutable profile revision, source-revision hash, signal-voltage sequence, state sequence, ADC, bias, and power parameters.
- `CircuitSimulationConfig`: seed, frame count, fixture timestamp step, supply model, and device profiles.
- `DeviceCircuitFrame`: per-device current, input voltage, bias, noise, supply coupling/effect, ADC code, saturation, and status.
- `CircuitFrame`: summed current, supply drop, terminal voltage, timestamp, and device results.
- `CircuitSimulationResult`: seed, model version, `SIMULATED` evidence level, profile source revisions, frames, and limitations.

### Equations and sensitivity

For each frame the model selects the explicit current for each device's configured state:

`I_total_mA = sum(I_device(state))`

`V_drop = (I_total_mA / 1000) * R_internal`

`V_terminal = V_nominal - V_drop`

For an ADC with `N` bits and reference `Vref`:

`max_code = 2^N - 1`

`noise_stddev_V = noise_stddev_LSB * Vref / max_code`

`V_adc = V_signal + bias + (V_drop * supply_coupling) + thermal_noise`

`ADC_code = clamp(floor((V_adc / Vref) * max_code + 0.5), 0, max_code)`

The result is sensitive to state currents, internal resistance, nominal voltage, ADC resolution/reference, noise, bias, coupling coefficient, signal sequence, and seed. Each device has separate deterministic random streams so one device's bias/noise settings do not perturb another device's stream.

If supply coupling is `None`, the affected ADC code and supply effect are explicitly unavailable with status `unknown_supply_coupling`; the model does not silently substitute zero. A coupling value of `0.0` is a different, explicit assumption.

### Fidelity limits

This is a lumped, deterministic software model. It does not model a validated battery or electrochemistry, state-of-charge, regulator efficiency/transients, PCB parasitics, analog-front-end transfer functions, ADC integral/differential nonlinearity, actual sensor noise/bias, temperature drift, electromagnetic coupling, or measured hardware performance. Current values in scenario profiles are inputs, not specifications for a populated component. The model does not estimate battery runtime.

## Other simulator families

| Model family | Implementation and tests | Modeled behavior and sensitivity | Evidence and known omissions |
|---|---|---|---|
| Gas/environment fixtures | `sim/environment/gas/model.py`; `tests/test_environment_simulation.py` | Seeded synthetic CO/CO2 baselines, bounded noise/uncertainty, ramp/step/pulse events, and explicit fault/status injection. Sensitive to baseline, maximum, noise, uncertainty, event shape/range, seed, and timestamp step. | `SIMULATED`. Not a gas sensor, toxic-gas detector, occupational alarm, exposure measurement, or safe-exposure evidence. |
| IMU motion/fall fixtures | `sim/physiology/imu.py`, `sim/signals/imu_motion.py`; `tests/test_imu_motion_simulation.py` | Raw-count baselines/amplitudes, motion frequency, freefall-like/impact-like/stillness phases, optional weak motion, and injected channel faults. | `SIMULATED`. Counts are not calibrated g or degrees/second. No validated fall detector, impact severity, threshold, or physical mounting claim. |
| PPG physiology fixtures | `sim/physiology/ppg.py`, `sim/signals/ppg_waveform.py`; `tests/test_ppg_physiology_simulation.py` | Mathematical red/infrared pulse morphology (660/940 nm labels), configurable ratio mapping, contact-quality and channel-fault fixtures. Sensitive to waveform and mapping parameters. | `SIMULATED`. Ratio mapping is `UNVERIFIED`; no SpO2 calibration, heart-rate accuracy, clinical performance, diagnosis, or safety claim. |
| GNSS | `sim/position/gnss.py`; `tests/test_gnss_simulation.py` | Seeded waypoint interpolation, fix-quality segments, bounded synthetic offset, and fault injection. Configured HDOP-equivalent error and maximum error control the synthetic offset. | `SIMULATED`. No receiver accuracy distribution, surveyed location, antenna performance, or field result. |
| UWB | `sim/position/uwb.py`; `tests/test_multisensor_fusion.py` | Explicit site-local anchors/tag path, Euclidean range, bounded seeded noise, optional NLOS bias, and fault/status injection. | `SIMULATED`. No surveyed anchor coordinates, calibrated ranging error, multipath characterization, or site acceptance. |
| BLE/Wi-Fi RSSI positioning | `sim/position/beacons.py`; `tests/test_multisensor_fusion.py` | Log-distance fixture: `RSSI = reference_RSSI - 10 * path_loss_exponent * log10(max(distance_m, 0.1))`, plus explicit NLOS attenuation and fault injection. | `SIMULATED`. Reference RSSI, path-loss exponent, NLOS bias, and geometry are scenario assumptions; no site/RF calibration or physical accuracy claim. |
| Signal pipeline/scenario fixtures | `sim/signals/`, `sim/scenarios/`; `tests/test_signal_pipeline_simulation.py`, `tests/test_signal_simulation.py`, `tests/test_profile_simulation.py` | Seeded raw HAL-shaped samples, sequence/timestamp fixtures, explicit status/fault handling, and scenario/profile replay. | `SIMULATED`. Fixture timestamp steps are not selected sensor sample rates; synthetic labels are not estimator ground truth from people or devices. |

## Power-budget analysis

Implementation: `tools/power_budget.py`; contract/tests: `docs/hardware/power-budget.md`, `tests/test_power_budget.py`.

The power-budget tool is `ANALYTIC` only when rail ranges and per-component operating-state current ranges are declared against exact manufacturer source URLs/revisions. It sums declared currents and derives voltage/current power bounds; a missing component state remains `UNKNOWN`, not zero. The current nRF52840/MAX86141 and STM32H7/ICM-42686 candidate manifests do not declare source-backed active/sleep/transmit currents, so their state currents and powers remain `UNKNOWN`; no battery runtime is calculated.

The reference designs in `docs/hardware/reference-designs/helmet-nrf52840-max86141/` and `docs/hardware/reference-designs/helmet-stm32h7-icm42686/` are pinout/component candidates with unconnected schematics and unrouted PCBs. KiCad ERC/DRC and BOM consistency are software checks, not circuit simulation or electrical validation.

## Explicit unknowns and non-claims

The following remain `UNKNOWN` or `UNVERIFIED` until exact source-backed inputs or physical evidence exist:

- Battery chemistry, capacity, impedance over load/frequency/temperature, regulator efficiency, real device current, thermal behavior, and runtime.
- Physical ADC transfer/noise, analog-front-end response, sensor calibration, bias drift, tolerances, PCB parasitics, and sample-rate behavior.
- GNSS accuracy, UWB anchor survey/range error, BLE/Wi-Fi path-loss parameters, antenna gain/placement, RF coexistence, and EMC.
- PPG ratio-to-SpO2 calibration, clinical accuracy, physiological thresholds, and validated fall/impact performance.
- Gas concentration accuracy, toxic-gas detection, occupational exposure thresholds, alarm response, and safe-exposure conclusions.
- Manufactured-board behavior, HIL, environmental/thermal testing, safety certification, regulatory approval, and clinical validation.

Do not turn an explicit unknown into a nominal value, a zero current, a calibration constant, a safety threshold, or a physical acceptance claim. Do not use synthetic gas, PPG, IMU, or location outputs for human-subject research or operational safety decisions.

## Verification

Run the focused contract and source-model tests:

```sh
python -m unittest discover -s tests -p 'test_simulator_fidelity.py'
python -m unittest discover -s tests -p 'test_circuit_behavior.py'
python -m unittest discover -s tests -p 'test_power_budget.py'
python -m unittest discover -s tests -p 'test_environment_simulation.py'
python -m unittest discover -s tests -p 'test_imu_motion_simulation.py'
python -m unittest discover -s tests -p 'test_ppg_physiology_simulation.py'
python -m unittest discover -s tests -p 'test_gnss_simulation.py'
python -m unittest discover -s tests -p 'test_multisensor_fusion.py'
```

Passing these tests establishes deterministic software contracts only. It does not establish physical, physiological, clinical, RF, electrical-safety, or field validation.
