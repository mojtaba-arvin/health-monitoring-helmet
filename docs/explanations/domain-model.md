# Domain model

The product uses separate records for design intent, observed equipment, operational events, human workflow, and evidence. These records have different lifetimes and different trust levels.

## Profile

A profile is a reusable design configuration: board/MCU/BSP, component roles, buses, pins, clocks, power rails, capabilities, driver metadata, firmware constraints, and calibration references. It has an immutable revision and canonical content hash. It must not contain a serial number, asset tag, lot number, or person identifier.

## Device instance

An instance is one observed physical assembly. It has a pseudonymous instance ID, board and component identity, lifecycle state, assigned profile revision, and declared firmware/driver metadata. Inventory is manually declared metadata; it does not prove that the device is online or that a listed component is physically installed.

## Event and device state

An event is an immutable observation with source, status, sequence, timestamp, and payload. The current device view is derived from accepted events and freshness rules. Missing, stale, invalid, saturated, and transport-fault states must remain distinguishable; an unavailable input is not silently converted to a healthy measurement.

## Incident and responder acknowledgement

An incident is a workflow record linked to a source event. Assignment, notification adapter receipt, responder acknowledgement, and closure are separate transitions. A simulated adapter receipt is not a message delivered to a person. A responder acknowledgement is not proof that a hazard has been resolved.

## Evidence

Evidence is a procedure-bound record tied to an exact profile revision and exact instance. It identifies the method, instruments, firmware and driver versions, artifacts, claims, limitations, and review state.

A software test, host conformance result, target compile, simulator run, physical HIL procedure, calibration record, safety assessment, and clinical study are different evidence classes. One cannot be substituted for another.

The full hardware profile and instance model is documented in the [profile user guide](../hardware/PROFILE-USER-GUIDE.md). The API and schemas are listed in [Reference](../reference/README.md).