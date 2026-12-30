# Circuit behavior simulator

This package provides deterministic, software-only behavioral scenarios for ADC
quantization, configurable per-device sensor bias, thermal-noise injection,
active/sleep/transmit current profiles, and a declared resistive supply-drop
model.

Every device profile must carry an immutable source revision. All voltage,
current, noise, bias, ADC, and supply-coupling parameters are explicit inputs;
the simulator does not infer component values or silently substitute zero for
unknown values.

A device whose ADC supply-coupling coefficient is unknown receives an explicit
`unknown_supply_coupling` result with no ADC code. An explicit coefficient of
zero is different: it declares that the modeled ADC input is insensitive to
the modeled supply drop.

The fixed PRNG and separate per-device/per-purpose streams make replays
deterministic and prevent one device's bias/noise configuration from perturbing
another device's random sequence.

## Evidence boundary

Results are labeled `SIMULATED`. The supply model is a simple declared
resistance-times-current scenario, not a validated electrochemical battery
model. It does not estimate battery runtime, real ADC accuracy, analog
performance, PCB behavior, physical sensor bias, safety, or hardware
acceptance. Synthetic test values are not component specifications.

## Python API

Import the public configuration and result types from `sim.circuit`. The
supply model is configured with `SupplyDropConfig(nominal_voltage_v,
internal_resistance_ohm)`; `BatteryDropConfig` is not part of this package.
