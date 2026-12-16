# Hardware profile resource budgets

## Purpose and evidence boundary

The \`tools/profile_budget.py\` tool produces a deterministic resource-budget report for one exact hardware-profile revision. It separates:

- **Declared limits** copied from the profile, such as a rail voltage, rail maximum current and a device's declared maximum current.
- **Derived declared quantities** calculated only from those declarations, such as a rail's maximum power and per-channel raw payload rate.
- **Measured values**, which require accepted, traceable measurement evidence and are never inferred from a datasheet, a profile limit, a simulator or a synthetic fixture.
- **Unknowns**, which remain explicit. Unknown current, duty cycle, startup peaks, channel count, flash/RAM footprint and runtime cost are not replaced with zero or a guessed value.

A resource budget is not an electrical-safety review, battery-life estimate, thermal analysis, runtime guarantee, physical verification or product certification.

## Generate a report

From the repository root:

\`\`\`sh
python tools/profile_budget.py \\
  --profile examples/hardware-profile/synthetic-mixed-vendor/profile.json \\
  --output /tmp/health-monitoring-helmet-resource-budget.json
\`\`\`

The command writes deterministic JSON. It does not add a generation timestamp, so identical profile bytes produce identical profile hashes and budget content. The output conforms to [\`profile-resource-budget.schema.json\`](../../schemas/profile-resource-budget.schema.json).

The report records the SHA-256 of the exact source profile file bytes, its \`profile_id\`, revision and maturity state. Formatting-only changes to the source file therefore produce a different source-file digest; the tool does not silently canonicalize or rewrite the profile.

## Calculations

### Power rails

For each declared rail:

\`declared_max_power_mw = voltage_v × max_current_ma\`

The unit identity is exact: volts multiplied by milliamps gives milliwatts. Decimal arithmetic is used and the result is serialized as a decimal string.

For each rail, the tool finds devices whose \`electrical.power_rail_id\` names that exact rail. It sums \`electrical.max_current_ma\` only when at least one device is assigned and every assigned device has a positive declared maximum current.

- If every assigned device has a declared maximum current, the report calculates the declared sum and \`max_current_ma - declared_device_current_total_ma\` headroom.
- A negative headroom is retained and the capacity status is \`EXCEEDS_DECLARED_LIMIT\`.
- If a device current is missing, a device is not mapped to a known rail, or no devices are explicitly assigned, the aggregate is \`UNKNOWN\`. It is never treated as zero.
- \`WITHIN_DECLARED_LIMIT\` means only that the sum of the supplied device declarations does not exceed the supplied rail declaration. It does not establish that the real assembly is safe or that transient loads fit.

The calculation does not add board, processor, regulator, radio, storage or conversion losses unless those loads are represented as devices with explicit rail assignments and current declarations.

### Device sample payload

When a device declares both \`measurement.sample_rate_hz.max\` and \`measurement.resolution_bits\`, the tool calculates:

\`per_channel_payload_bps = sample_rate_hz.max × resolution_bits\`

This is a raw, per-channel bit-rate quantity. It excludes channel count, framing, bus transactions, retries, compression, buffering, scheduling and transport overhead. The hardware profile schema does not declare a channel count, so aggregate payload throughput remains \`UNKNOWN\`; the tool does not infer three IMU axes or two optical channels from a device role or model name.

## Measured values and evidence

The report keeps measured values separate from declarations. Without accepted measurement evidence, these fields remain \`UNKNOWN\`:

| Scope | Unknown measurements |
|---|---|
| Power rail | Average current, peak current, startup peak current, duty cycle |
| Device | Average current, peak current, startup peak current, duty cycle, flash bytes, RAM bytes, runtime cost |
| Firmware | Flash bytes, RAM bytes, runtime cost |

The output schema allows a future \`MEASURED\` value only when it carries an evidence ID, URI, SHA-256 digest and \`ACCEPTED\` review state. The current tool does not ingest measurement files and therefore emits no measured values. An assumption with \`evidence_state=DECLARED_PROFILE_ONLY\` is explicitly a calculation over profile declarations, not physical evidence.

Do not copy synthetic fixture values into measured fields. A simulator result may be reported separately with its exact simulator/configuration provenance; it is not a physical current, thermal, battery or runtime measurement.

## Budget status

- \`DECLARED_LIMITS_ONLY\`: the required declared rail and per-channel inputs were available. This does not mean measured resources are complete.
- \`PARTIAL\`: at least one required declared input, device-to-rail assignment, maximum current, maximum sample rate or resolution is missing.

The report status never upgrades the source profile's maturity. A \`DRAFT\` profile remains a draft even when its declared arithmetic is internally consistent.

## Unknowns are first-class output

Each unresolved value has a path and reason in the report's \`unknowns\` list, as well as a local \`UNKNOWN\` value object. In particular:

- Missing device current makes the rail aggregate and headroom unknown.
- Missing channel count makes aggregate payload unknown even when per-channel payload is calculable.
- Missing duty cycle or startup-peak data does not become an average-current assumption.
- Missing flash/RAM/runtime measurements do not become zero-cost firmware.
- A rail with no explicitly assigned devices does not receive a zero-load claim.

The tool uses the Python standard library only. It does not query vendor databases, access hardware, run firmware, perform calibration, or infer values from device names.
