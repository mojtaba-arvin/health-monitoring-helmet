# Simulator package

## Implementation status

The deterministic software-only raw-count fixture generator is implemented for implementation verification. Hardware and physiological simulator models are not implemented.

This package generates software-only, opaque raw-count fixtures for the optical and inertial channels and supports explicit channel/sequence fault injection.

## Contract

- The caller must provide a seed, frame count, and positive timestamp step.
- The timestamp step is a fixture-clock increment only; it is not a selected sensor sample rate.
- A fixed xorshift64* algorithm makes replay independent of Python's random-module implementation.
- Optical values are opaque unsigned 32-bit counts; inertial values are opaque signed 16-bit counts. These are type-domain fixtures, not claims about a sensor's usable range or physical behavior.
- Missing observations have no raw counts. Stale, saturated, invalid, and transport/device-fault observations retain raw counts with a non-valid status.
- Fault injection consumes the same PRNG sequence as an unfaulted replay, so faulting one channel does not perturb the other channel.
- Configuration ID 0 is a synthetic fixture identifier, not a hardware configuration.

## Explicit exclusions

No physiological waveform, HR, SpO2, fall, impact severity, motion classification, sensor noise model, sample rate, calibration, mounting, optical geometry, BLE/IR model, Renode, or hardware behavior is simulated. This package establishes software replay and fault-injection behavior only. It is not scientific or hardware evidence.
