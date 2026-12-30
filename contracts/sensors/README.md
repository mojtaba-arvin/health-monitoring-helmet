# Sensor contracts

One YAML contract per supported sensor implementation belongs in this directory. Multiple implementations may satisfy the same device role; no single vendor or part number is mandatory. A contract describes the implementation's actual capabilities and limitations, not a promise that it is interchangeable with every other implementation.

Required fields: role, vendor/model, datasheet and hardware revision, measured quantity and unit, interface, supported sample-rate range, valid range, noise/accuracy data with source, timestamp source, saturation/disconnect/FIFO semantics, self-test, calibration requirements, power/logic constraints, driver version, and licence/attribution where relevant. Unknown values must be explicitly marked UNVERIFIED or UNSET.

Do not invent a sensor model, sample rate, range, noise figure, calibration, or electrical compatibility. A new implementation must pass the shared role-contract conformance suite and the relevant algorithm regression tests. Physical drivers may be developed against documented interfaces and simulator fixtures; physical HIL and product-profile validation remain required before claiming physical conformance.

See [hardware platform and replaceability contract](../../docs/architecture/hardware-platforms.md) for the extension and replacement process.

- [BME680 low-gas raw environmental contract](bme680.md) — project-owned host driver, raw gas ADC flags, and explicit physical-support boundary.
