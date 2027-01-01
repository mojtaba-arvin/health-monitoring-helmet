# Local operator dashboard

Run the gateway and dashboard from one same-origin loopback WSGI application:

    python -m dashboard.server

Open http://127.0.0.1:8765. The dashboard and API share the same origin; the
browser cannot redirect an operator bearer token to a user-supplied gateway URL.
No CORS exception or remote gateway URL is used.

The server requires the environment variables documented in gateway/README.md.
Use either the legacy static role-token configuration or a local identity-admin
token with scoped user sessions. Static role tokens can coexist with identity
sessions; configure explicit pseudonymous device scopes, finite event, audit,
and tombstone TTLs, and a rate limit. Omit the stale threshold to show UNKNOWN
freshness rather than inventing a time limit.

The bearer token is held in page memory only, cleared from the password field
after connection, and never written to localStorage, sessionStorage, cookies,
or URLs. Session users must also provide the matching CSRF token for profile
mutations; both values are cleared on page hide. The UI displays only minimized operational status metadata.
CURRENT TELEMETRY is not a physiological or clinical health determination.
On request failure the UI displays UNAVAILABLE; it never re-labels last-known
state as current. Replay is read-only and sequence-ordered.

### Device inventory

Open `/device-inventory` to inspect the tenant-scoped device inventory. The static `GATEWAY_OPERATOR_TOKEN` can read inventory but cannot enroll, update, bind profiles, or decommission devices. Those mutations require a local session operator provisioned with the matching `manage_device_inventory`, `manage_device_profile_binding`, or `decommission_device` purpose, explicit device IDs, and explicit profile IDs for profile binding. Browser mutations require the same-origin Origin and matching session CSRF token.


## Research data import

Open `/data-import` to validate and import a versioned research dataset into
the local private workspace. The wizard accepts CSV and JSON records mapped to
`helmet.research.timeseries.v1`; automatic column detection is deterministic,
and every required field must be mapped to a distinct source column. Extra
columns must be explicitly ignored.

Only `synthetic_fixture` and `released_non_human` sources are accepted.
Synthetic fixtures require a generator and seed; released non-human datasets
require an owner and rights reference. The request must explicitly set
`human_data: false`. Human, wearer, worker, patient, and participant data are
not supported while the research gate is closed.

The original upload is parsed in memory and is never retained. The importer
stores only normalized records, the source SHA-256 digest, the versioned schema
mapping, and provenance. Preview sessions expire after 30 minutes; committed
datasets expire after seven days. The default private storage directory is
`~/.health-monitoring-helmet/research-imports`; override it with
`HELMET_DATA_IMPORT_ROOT`. The container image sets
`HELMET_DATA_IMPORT_ROOT=/data/research-imports` inside the persistent `/data`
volume so the read-only root filesystem does not redirect private imports into
an unwritable home directory.

Routes (all same-origin, loopback-only, and operator-authenticated):

- `POST /v1/data-import/detect` — inspect headers and return deterministic mapping suggestions.
- `POST /v1/data-import/preview` — validate typed records and create a bounded preview session.
- `POST /v1/data-import/{session_id}/commit` — persist normalized records after explicit `{"confirm": true}`.
- `GET /v1/research-datasets` and `GET /v1/research-datasets/{dataset_id}` — list or inspect normalized datasets.
- `DELETE /v1/research-datasets/{dataset_id}` — delete one local dataset.

Mutations require the same-origin Origin check and session CSRF validation;
static local operator tokens retain the existing dashboard behavior. Audit
events contain operation identifiers and dataset/session IDs only, never the
uploaded payload or raw record values. This tool does not authorize human
research, clinical decisions, or hardware activation.


## Hardware profile builder

Open `/profile-builder` from the local Dashboard to create and review versioned hardware-profile drafts. The builder uses the existing `gateway.profile_registry.ProfileRegistry` and a separate SQLite database configured with `GATEWAY_PROFILE_DB_PATH`; the default is `~/.health-monitoring-helmet/profile-registry.sqlite3`, outside the repository. Set `GATEWAY_PROFILE_DB_PATH` to choose another location and back it up according to the local deployment policy.

The profile API is same-origin and loopback-only. Static local operator tokens
retain the single-operator behavior. Session operators require `view_profile` to read,
`manage_profile` to create/import, and explicit `profile_ids` scopes. Obtain
`access_token` and `csrf_token` from `POST /v1/sessions`; paste both into the
profile builder. Browser mutations require the same-origin Origin and matching
session CSRF token. Routes:

- `GET /v1/profiles` — list non-deprecated profile records.
- `POST /v1/profiles` — create an immutable `DRAFT` revision.
- `GET /v1/profiles/{profile_id}` — read the current revision.
- `GET /v1/profiles/{profile_id}/export` — export a profile bundle.
- `POST /v1/profiles/import` — import a bundle as a new `DRAFT`.
- `GET /v1/profiles/{profile_id}/compatibility-preview` — return a declarative summary of declared capabilities, driver metadata, and unresolved fields.
- `POST /v1/profiles/{profile_id}/native-compatibility` — invoke the native Rust resolver for the saved immutable profile revision. The optional JSON body accepts `requirements.required_device_roles`, `requirements.required_capabilities`, and `requirements.optional_capabilities` arrays.
- `POST /v1/profiles/{profile_id}/selection-check` — check eligibility for target-build configuration selection; requires the exact `TARGET_BUILD_VERIFIED` status.
- `POST /v1/profiles/{profile_id}/activate` — intentionally does not activate hardware. Drafts are rejected; even target-build-verified profiles receive `501 Not Implemented` because runtime activation and physical HIL are outside this Dashboard operation.

Every profile API request requires the operator bearer token from `GATEWAY_OPERATOR_TOKEN`. Enter it in the builder page; it is held in page memory only and is not written to local storage, session storage, cookies, or URLs. The server applies loopback checks, a request-size limit, duplicate-key-safe JSON parsing, operator-only authorization, and a per-client rate limit.

The compatibility preview is explicitly **declarative only**. It does not invoke the native Rust resolver, establish driver implementation or trust, prove a target build, or establish physical/electrical/clinical suitability. A saved profile remains a `DRAFT`; the builder cannot promote lifecycle status. Physical deployment remains behind the separate hardware-in-the-loop gate.


### Native compatibility resolver

Build the `helmet-py` binary from the workspace and configure
`HELMET_NATIVE_RESOLVER_BIN` with its absolute executable path before starting
the Dashboard. The Dashboard invokes it as an argument array with the
`resolve-json` subcommand; it never uses a shell or a user-supplied executable
path. The native CLI accepts one versioned JSON request on stdin and emits one
versioned JSON report on stdout. It uses borrowed HAL descriptors backed by
the parsed request and does not leak or promote runtime strings to
`'static`.

The resolver protocol is bounded to a 1 MB request, 64 KB response, 256
descriptors per collection, 64 diagnostics, and a five-second process timeout.
The Dashboard checks the resolver version, response schema, exact saved-profile
SHA-256 digest, diagnostic shape, and startup decision. Missing or non-executable
binary, timeout, non-zero exit, malformed output, output overflow, or version
and digest mismatch return `503 NATIVE_RESOLVER_UNAVAILABLE`; the declarative
preview is never substituted for native evidence.

Native reports distinguish `compatible`, `incompatible`, and
`indeterminate`. Unknown bus or power-rail assignments, unrecognized interface kinds, and unavailable
electrical facts remain indeterminate rather than being treated as compatible.
A compatible report is a software compatibility result only: the API always
returns `physical_support: NOT_ESTABLISHED` and
`hardware_activation: NOT_PERFORMED`. It does not promote the profile from
`DRAFT`, authorize target selection, activate a device, or replace the
separate physical HIL gate.

Application resource requirements may be supplied in the request as
`requirements.resources.required_ram_bytes` and
`requirements.resources.required_flash_bytes`. A profile may publish available
capacities in the versioned extension
`profile.extensions["org.health-monitoring-helmet.resource-budget.v1"]` using
`available_ram_bytes` and `available_flash_bytes`. The protocol also accepts
additional typed `requirements.devices` entries for bus, clock, DMA, timer,
rail-voltage, logic-level, power-sequence, and isolation constraints. These
values are passed to the same HAL resolver; the Dashboard does not implement a
second compatibility algorithm.

## Driver Catalog and Profile Builder integration

The Profile Builder exposes read-only driver discovery and exact resolution through the native Rust Driver Catalog:

- `GET /v1/profiles/{profile_id}/driver-catalog` returns the catalog entries and the exact saved profile revision/digest used for the query.
- `POST /v1/profiles/{profile_id}/driver-catalog` accepts one exact `driver_id` and three-part version, a `device_id` and `interface_id` that must exist in the saved profile, firmware version, Rust toolchain version, minimum conformance level and redistribution requirement. Device role and interface kind are derived from that immutable saved profile rather than trusted from the client.
- Both routes require the existing loopback-only operator authorization. POST also passes the existing same-origin/CSRF checks and the native resolver request/response size and time limits.
- Catalog matching and compatibility decisions execute in the Rust `DriverCatalog` resolver. JavaScript and Python validate request/response shape only; they do not duplicate catalog compatibility rules.
- A successful result is bound to the immutable saved profile SHA-256 and revision. The UI requires an explicit action to create a new immutable profile draft from the resolved manifest metadata, bound to the exact saved device/interface. The source manifest revision, conformance, bus and source-profile digest are preserved in a namespaced device extension; the UI never installs, loads or executes driver code.
- The built-in catalog is intentionally empty until a driver release has reviewed source, licensing, compatibility and conformance evidence. An empty catalog is reported explicitly and fails closed; manually typed driver IDs or versions remain unverified declarations.

Catalog resolution is software metadata evidence only. It does not establish a physical assembly, electrical safety, target build, calibration, HIL, clinical validity or production support. The resolver requires an exact three-component numeric release, target firmware and Rust toolchain versions, device role, interface, minimum conformance and redistribution policy. It never substitutes a latest release or infers missing target versions.


## Trace import and deterministic replay

The loopback-only Dashboard exposes `/trace-import` for two explicit intake paths:

- Existing Parquet Trace Package ZIP files are safely extracted, schema-validated and replayed through `tools/trace_package.py`.
- CSV and XLSX raw samples are converted only after the operator maps every required HAL field to one exact source header. PPG and IMU mappings are explicit; no column inference is performed.

The tabular adapter accepts at most 8 MiB, 100,000 rows and 64 columns. XLSX files must have exactly one visible worksheet; formulas, macro-enabled workbooks and external links are rejected. Archive paths, symlinks, encryption, entry counts, uncompressed sizes and compression ratios are checked before extraction.

Every tabular import must explicitly attest:

- `human_data: false`, with source classification `synthetic_fixture` or `non_human_bench`;
- provenance, and either a deterministic generator/seed or a data owner/rights reference;
- timestamp unit `microseconds` and raw value unit `counts`;
- a non-empty list of declared HAL configuration IDs;
- every required source-column mapping for the selected PPG or IMU modality.

Decimals, inferred units, inferred sample rates, inferred calibration, undeclared configuration IDs, duplicate timestamp/sequence pairs, unknown InputStatus values and non-null raw fields on unavailable reads are rejected. Saturated and unavailable statuses are preserved and reported; unavailable values are never replaced with zero.

The import lifecycle is preview → explicit commit → inspect/revalidate → delete. Preview sessions expire after 30 minutes; committed packages expire after seven days unless deleted sooner. Storage is private to the local operator account (0700 directories, 0600 files), and original CSV/XLSX upload bytes are discarded after conversion. API writes require same-origin/CSRF handling for session tokens and operator authorization; the API binds to loopback only.

Endpoints:
- `POST /v1/trace-import/preview`
- `POST /v1/trace-import/{session_id}/commit` with `{"confirm": true}`
- `DELETE /v1/trace-import/{session_id}`
- `GET /v1/trace-packages`
- `GET /v1/trace-packages/{package_id}`
- `DELETE /v1/trace-packages/{package_id}`

This path creates replayable software evidence only. It does not establish physiology, scientific or clinical validity, safety, calibration, hardware support, HIL, or physical acceptance; it does not install or execute drivers.


## First-run setup

Open `/setup-wizard` from the main Dashboard to create a local ephemeral simulation workspace or enter an existing site reference as unverified metadata. Load the versioned profile catalog with the local operator token, select an eligible software-only sensor profile, choose automatic or manual generic transport simulation, and start a deterministic preview. The site reference remains in browser memory and is never sent to the server; no site, tenant, Gateway, profile, or device record is created. The flow does not probe hardware or activate firmware. See [First-run Dashboard setup](../docs/product/first-run-setup.md) for the API, privacy, localization, and evidence boundaries.


## Location uncertainty view

Open `/location-view` from the main dashboard to inspect provider-neutral GNSS, UWB, BLE, Wi-Fi, fused, stale, and unknown location states. The view separates fresh positions from last-valid observations, displays provider-reported accuracy and confidence without treating confidence as a calibrated probability, and distinguishes SIMULATED from REAL evidence. Indoor floor plans are local, versioned SVG/GeoJSON fixtures; no remote map tiles or real site maps are loaded.

The demonstration endpoint `GET /v1/location-view/snapshot` is loopback-only and serves a repository-pinned synthetic fixture. Manual coordinate overrides are browser-session annotations only: they are labelled MANUAL, have no provider accuracy/confidence, are not persisted, and are never sent to the Gateway. Missing or stale sources are never promoted to live positions. The view does not establish physical positioning accuracy, site coverage, safety, or field performance.
