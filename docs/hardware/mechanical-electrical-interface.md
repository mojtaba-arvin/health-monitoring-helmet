# Mechanical, optical and electrical assembly interface contract

## Purpose and boundary

This contract defines the versioned interface between a reusable hardware profile and the physical helmet assembly. It is a design/engineering record, not proof that an assembly exists, fits, is electrically safe, or is supported.

Every contract is bound to one exact profile ID, revision and canonical SHA-256. A profile edit that changes its revision or digest makes evidence bound to the previous profile stale for the changed dependency. Do not copy an old physical acceptance or calibration result onto a new profile revision. A reviewer may retain unrelated evidence only when its dependency is demonstrably unaffected and the evidence system records that disposition.

The JSON Schema is `schemas/assembly-interface.schema.json`. It deliberately requires explicit `UNSET` or `UNVERIFIED` values instead of invented defaults.

## Mechanical interface

Record, when supported by controlled design records:

- board mounting method, orientation and datums;
- overall envelope, clearances and sensor placement references;
- fastener type, retention and any specified torque;
- materials and grades for each replaceable assembly component;
- mechanical load paths and their measured or approved limits;
- cable routing, bend radius, strain relief and connector retention;
- service access, inspection points and replaceable subassemblies.

Do not infer helmet fit, impact attenuation, retention, protective performance or structural integrity from CAD geometry alone. Dimensions and tolerances remain `UNSET` until a controlled drawing or measurement is identified.

## Optical and skin-contact interface

Record the intended sensor role, optical-window material and thickness, transmittance, surface finish, alignment, contact geometry, ambient-light control and contact-pressure constraints. Each numeric quantity must include its unit and source. If no controlled measurement or approved limit exists, preserve it as `UNSET` or `UNVERIFIED`.

No wavelength, irradiance, exposure, optical safety, contact pressure, skin compatibility, physiological accuracy or clinical performance value is established by this contract.

## Electrical interface

Record connector family/keying/retention, pin mapping, signal direction, voltage domain, logic-level thresholds, rail voltage/current limits, sequencing, startup delay, grounding, shielding, isolation and protection.

Pin numbers and electrical limits must be traced to the exact board revision, component datasheet, controlled schematic or verified measurement. Connector shape and nominal supply voltage are not compatibility evidence. Unknown rails, logic levels, isolation, protection or back-power paths block the corresponding physical activation decision.

## Environmental, thermal and maintainability constraints

Keep thermal paths, operating/storage temperature ranges, ingress protection, moisture exposure, cleaning compatibility, impact constraints and skin-contact materials explicit. Do not assign an IP rating, impact limit, temperature range, cleaning method or material grade without a controlled source and review.

Describe inspection access, repairability, replaceable modules and required tools. A proposed service path is not a demonstrated maintenance procedure.

## Unknown-value semantics

- `KNOWN`: include the value, unit where applicable, and a source record.
- `UNSET`: the design has not specified the value.
- `UNVERIFIED`: a value or proposal exists but has not been independently checked.

Do not use zero, a typical datasheet value, a convenient tolerance, or a guessed connector/pin as a substitute for an unknown. The top-level `unknowns` list provides a traceable path and reason for each unresolved item.

## Profile and evidence lifecycle

An assembly-interface contract references an immutable profile revision and digest. A new profile revision or changed digest is a different design baseline. Evidence that references the prior profile remains bound to that prior revision and must not be presented as evidence for the new one. Calibration records are also profile-, device-, driver- and configuration-bound; the calibration lifecycle remains defined by its own schema.

Physical assembly, instance identity and acceptance evidence remain separate records. This contract does not create an assembly serial number, select a bill of materials, or mark an instance physically verified.

## Mandatory non-claims

The schema fixes these values:

- physical support: `NOT_ESTABLISHED`;
- electrical safety: `NOT_ESTABLISHED`;
- optical safety: `NOT_ESTABLISHED`;
- clinical validity: `NOT_CLAIMED`.

Passing schema and round-trip tests proves only that the contract data is structurally valid. It does not satisfy physical M4 acceptance, HIL, safety, PPE, clinical, procurement or production gates.

## Validation

From the repository root:

```sh
python3 -m pip install -r requirements-trace.txt
python3 -m unittest discover -s tests -p 'test_assembly_interface_schema.py' -v
```
