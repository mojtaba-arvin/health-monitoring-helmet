# Conditional IrDA SIR physical applicability decision

**Current disposition: UNRESOLVED — NO SELECTED PHYSICAL PROFILE IS EVIDENCED.**

This record determines whether Issue #196 applies to a particular product profile. It does not select hardware and does not claim physical conformance.

## Decision states

| State | Required evidence | Meaning |
|---|---|---|
| APPLICABLE | Controlled profile revision identifies an installed IrDA SIR transceiver/link role; component model/revision, controller interface, wiring and link topology are recorded. | Physical SIR conformance in #196 is required for this exact profile. |
| NOT_APPLICABLE | Controlled profile revision and interface inventory demonstrate that this profile contains no IrDA SIR link and identify its actual alternative transport. | #196 may be dispositioned NOT_APPLICABLE for this exact profile only. This is not a project-wide waiver. |
| UNRESOLVED | No selected profile, incomplete component inventory, or conflicting design records. | Keep #196 open; do not infer applicability from candidate parts or ADR examples. |

## Evidence record

- Product profile ID/revision: UNSET
- Controlled schematic/BOM/interface document and revision: UNSET
- MCU/controller identity and revision: UNSET
- IrDA transceiver identity/revision/lot: UNSET
- Link topology and electrical interface: UNSET
- Selected transport: UNSET
- Decision: UNRESOLVED
- Decision rationale and source references: UNSET
- Decision date and authoring record: 2026-12-14 (preparatory record only)

## Consequences

- If APPLICABLE, execute #196 only after #80 identifies the reviewed assembly and calibrated electrical/timing instruments and the approved physical procedure are available.
- If NOT_APPLICABLE, retain the exact profile-scoped rationale and controlled design references; no physical SIR pass is claimed.
- The software SIR pulse engine and adapter (#528) remain separate from physical electrical/timing conformance.
- Optional candidate components and ADR 0011's conditional architecture are not evidence of installed hardware.
