# First-run Dashboard setup

## Purpose and user flow

The Dashboard's **First-run setup** route (/setup-wizard) provides a short local software workflow:

1. Choose either a local ephemeral simulation workspace or an existing site reference. A site reference is metadata only; the wizard does not enumerate, provision, validate, or persist sites.
2. Enter the local operator token and load the exact versioned profile catalog. Only catalog entries admitted by the existing software-only profile resolver are selectable. The default is MAX86141 when it remains eligible; otherwise the first eligible catalog entry is selected.
3. Choose automatic or manual simulated transport selection. The available choices are derived from catalog transport presets whose status is AVAILABLE, activation mode is SIMULATION_ONLY, physical HIL eligibility is false, and hardware equivalence is NONE.
4. Start a deterministic software simulation. The server builds a virtual profile in memory, resolves the existing mock adapter, invokes the existing native Rust transport selector through helmet-py, and runs the existing bounded simulation. No profile, site, tenant, Gateway, or device record is created or persisted.

The site reference and operator token remain in browser memory only. The site reference is never sent to the server; the operator token is sent only as a same-origin Bearer header and is cleared from the input and page memory on pagehide.

## API behavior

- GET /v1/profile-simulation/catalog returns the catalog digest, selectable software profiles, and eligible generic transport fixtures.
- GET /v1/profile-simulation/setup-preview?component_id=...&catalog_sha256=...&mode=auto performs an in-memory preview using the exact catalog digest.
- Manual mode adds requested_transport and is accepted only when the selected transport is one of the catalog-pinned generic simulation fixtures.
- A stale catalog digest returns 409 CATALOG_REVISION_STALE; clients must reload the catalog and discard the prior selection.
- An unavailable profile or transport fails closed with a structured error and no hardware action.

The generated virtual profile carries the versioned org.health-monitoring-helmet.transport.v1 extension. Its supported transport list is derived from the exact catalog revision, and its selector policy follows the existing documented v1 policy. The native Rust selector remains the only transport-selection authority; the browser does not rank or infer providers.

## Security, accessibility, and evidence boundary

- All routes are loopback-only and use the existing profile authorization, rate limiting, same-origin security headers, and no-store behavior.
- English is the default locale. The shared locale selector sets Persian language metadata and RTL direction; wizard strings stay scoped to the wizard feature rather than claiming ownership of the shared cross-app dictionary. Controls have explicit labels, fieldset/legend grouping, live status regions, visible keyboard focus, and a skip link.
- The real-device readiness action displays driver/catalog metadata and the outstanding physical-evidence boundary only. It never probes USB, BLE, SPI, or I2C, flashes firmware, or claims a physical connection.
- Results explicitly report physical_support: NOT_ESTABLISHED, hardware_activation: NOT_PERFORMED, and a non-persistent local workspace.
- Simulation is implementation verification only. It is not a measurement, hardware/HIL test, clinical result, usability study, or safety/regulatory certification.
