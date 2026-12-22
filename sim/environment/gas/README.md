# Synthetic gas-event fixtures

This package models only synthetic carbon-monoxide (CO) and carbon-dioxide
(CO2) channels. Both values use an explicitly declared `ppm` unit and carry
sequence, fixture timestamp, uncertainty, configuration identity, and
`SIMULATED` / `synthetic` provenance.

CO and CO2 are distinct typed roles. They are not represented as BME280
measurements: the BME280 fixture remains responsible for its separate
temperature, pressure, and humidity register model.

Event profiles are deterministic ramp, step, or pulse deltas over a bounded
sequence interval. Ground-truth event metadata is kept separate from observed
channel values and is never included in the observation serializer.

These fixtures do not implement a gas sensor, gas-leak detector, alarm
threshold, exposure assessment, or occupational-safety decision. Values and
uncertainty are synthetic test parameters, not sensor specifications or
exposure limits. Physical sensor validation and safety acceptance remain
separate evidence activities.
