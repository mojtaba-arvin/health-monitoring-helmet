# Raw sensor sample contract (M1 implementation baseline)

Status: IMPLEMENTED CONTRACT SCAFFOLD — NOT A PHYSICAL SENSOR CONFIGURATION

## Common metadata

Every raw observation carries:
- monotonic acquisition timestamp in microseconds, matching the core timebase;
- a per-device sequence number;
- explicit input status, including missing, stale, saturated, invalid, transport, device, and FIFO faults.

A non-valid port status is returned as Unavailable(status). A raw sample may also carry a non-valid metadata status; consumers must preserve and reject it rather than coerce it into a healthy reading.

## Optical observation

The HAL transports an opaque channel identifier, LED-slot identifier, raw ADC count, and acquisition-configuration identifier. It does not convert optical counts into bpm, SpO2, ratio-of-ratios, or any physiological estimate.

## Inertial observation

The HAL transports three raw accelerometer counts, three raw gyroscope counts, and an acquisition-configuration identifier. It does not infer orientation, impact severity, fall labels, or alerts.

## Deliberately unset

No physical part/revision is bound to a runtime configuration. MAX86141 and ICM-42686-P remain design-stage preferred candidates only. Board, MCU, mounting, optical geometry, channel meaning, full-scale range, sample rate, gain, LED current, calibration, power architecture, and procurement remain unset.

No numeric freshness timeout is defined. No driver or simulator may fabricate a sample when a queue is empty or a port is faulted.

## Simulator conformance

The simulator implements the same typed PPG and IMU port traits as physical drivers. Its queues are fixed-capacity, reject overflow without overwriting unread samples, report empty queues as Missing, and discard buffered samples when a channel enters a non-valid state. This is software conformance only, not sensor or physiological validation.


## Environmental samples: BME280 and BME680

Environmental samples preserve raw channel values and acquisition metadata. They
must not silently turn raw ADC counts into compensated engineering units or
safety/health interpretations.

The Rust HAL and Python simulation mirror expose:

- `raw_temperature: Option<u32>` — uncompensated 20-bit temperature ADC count.
- `raw_pressure: Option<u32>` — uncompensated 20-bit pressure ADC count.
- `raw_humidity: Option<u16>` — uncompensated 16-bit humidity ADC count.
- `raw_gas_resistance: Option<RawGasResistance>` — BME680-only raw gas ADC,
  range code, gas-valid flag, and heater-stable flag.
- `calibration_id` and `configuration_id` — stable provenance identifiers.

`RawGasResistance` contains a 10-bit ADC count, a 4-bit range code, and the
independent `gas_valid` and `heater_stable` sensor flags. A consumer may treat
the raw gas channel as usable only when both flags are asserted. The flags do
not change the validity of otherwise valid temperature, pressure, or humidity
channels. They must never be promoted into gas resistance in ohms, IAQ, VOC,
gas concentration, leak detection, exposure status, or a health/safety alarm.

BME280 samples set `raw_gas_resistance=None`. BME680 low-gas samples preserve
the raw gas fields and flags; BME688/high-gas variant ID 0x01 is not accepted
by this driver. Missing or faulted devices return an explicit unavailable
status and no sample. Stale data must not be replayed as a new healthy sample.

The BME680 register fixture is synthetic and source-pinned. It is not a
physical calibration image or a measurement. See [the BME680 contract](bme680.md).
