# API contracts

The repository has two related but distinct local API surfaces. Use the contract source and OpenAPI document for the service you are calling; do not assume that a Dashboard-local route is the same as a central-service route.

## Central service API

The central API major is declared by api/versioning.py. API_VERSION "1" maps to the canonical /api/v1 prefix and SemVer major 1.0.0. Backward-compatible minor and patch changes remain within v1. A breaking contract requires a new major prefix.

The legacy /v1 compatibility alias is deprecated. While it remains available, responses include Deprecation, Sunset, a successor-version Link, and X-API-Migration headers. The current configured window begins 2026-12-22 UTC and sunsets 2027-06-22 UTC. Do not remove the alias before its configured sunset without a reviewed major-version decision.

Authoritative sources:

- Route and method definitions: api/contracts.py.
- Version and deprecation metadata: api/versioning.py.
- Central API schema: schemas/api/central-openapi-3.1.json.
- Error envelope: schemas/error-envelope.schema.json.
- Existing API overview and usage notes: docs/api/README.md.

## Dashboard-local profile and simulation API

The local Dashboard server listens on 127.0.0.1:8765. The local profile registry routes are served on the same origin as the Dashboard and require the configured local operator authorization. They are not a public multi-tenant API.

The documented profile routes include:

| Method | Path | Purpose |
|---|---|---|
| GET | /v1/profiles | List non-deprecated profiles |
| POST | /v1/profiles | Create a DRAFT revision 1 |
| GET | /v1/profiles/{profile_id} | Read the current profile revision |
| GET | /v1/profiles/{profile_id}/export | Export a profile bundle |
| POST | /v1/profiles/import | Import a bundle as a new DRAFT |
| GET | /v1/profiles/{profile_id}/compatibility-preview | Declarative capability preview |
| POST | /v1/profiles/{profile_id}/native-compatibility | Invoke the configured native resolver, if available |
| POST | /v1/profiles/{profile_id}/selection-check | Check the target-build selection threshold |
| POST | /v1/profiles/{profile_id}/activate | Deliberately unavailable; returns 501 |

The profile simulation page uses GET /v1/profile-simulation/catalog and GET /v1/profile-simulation/{component_id}/preview with the exact catalog SHA-256. A stale catalog digest invalidates the preview; reload the catalog and run again.

The Dashboard-local API also exposes the versioned hardware catalog at /v1/hardware/catalog. The profile and simulation routes are implemented by dashboard/server.py and the profile simulation adapter in dashboard/profile_simulation.py.

## Authentication and transport

- The local Dashboard is loopback-bound by default at http://127.0.0.1:8765.
- The central service uses its local HTTPS origin at https://127.0.0.1:9443 and a locally generated CA.
- Operator routes require a bearer token with the relevant scope. Session-backed operators also use the documented same-origin CSRF protection.
- Never put a bearer token in a URL, profile, source file, log, Issue, Pull Request, or browser storage.
- The interactive synthetic demo does not require an operator token; advanced profile, inventory and diagnostics operations do.

For deployment and first-run credentials, use the [pull-and-run guide](../deployment/pull-and-run.md). For the exact profile workflow, use the [hardware profile guide](../hardware/PROFILE-USER-GUIDE.md).