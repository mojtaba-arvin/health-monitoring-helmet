# Local operator dashboard

Run the gateway and dashboard from one same-origin loopback WSGI application:

    python -m dashboard.server

Open http://127.0.0.1:8765. The dashboard and API share the same origin; the
browser cannot redirect an operator bearer token to a user-supplied gateway URL.
No CORS exception or remote gateway URL is used.

The server requires the explicit environment variables documented in
gateway/README.md. In particular, configure distinct device, operator, and
privacy tokens; explicit pseudonymous device scopes; finite event and tombstone
TTLs; and a rate limit. Omit the stale threshold to show UNKNOWN freshness
rather than inventing a time limit.

The operator token is held in page memory only, cleared from the password
field after connection, and never written to localStorage, sessionStorage,
cookies, or URLs. The UI displays only minimized operational status metadata.
CURRENT TELEMETRY is not a physiological or clinical health determination.
On request failure the UI displays UNAVAILABLE; it never re-labels last-known
state as current. Replay is read-only and sequence-ordered.


## Hardware profile builder

Open `/profile-builder` from the local Dashboard to create and review versioned hardware-profile drafts. The builder uses the existing `gateway.profile_registry.ProfileRegistry` and a separate SQLite database configured with `GATEWAY_PROFILE_DB_PATH`; the default is `~/.health-monitoring-helmet/profile-registry.sqlite3`, outside the repository. Set `GATEWAY_PROFILE_DB_PATH` to choose another location and back it up according to the local deployment policy.

The profile API is same-origin and loopback-only:

- `GET /v1/profiles` — list non-deprecated profile records.
- `POST /v1/profiles` — create an immutable `DRAFT` revision.
- `GET /v1/profiles/{profile_id}` — read the current revision.
- `GET /v1/profiles/{profile_id}/export` — export a profile bundle.
- `POST /v1/profiles/import` — import a bundle as a new `DRAFT`.
- `GET /v1/profiles/{profile_id}/compatibility-preview` — return a declarative summary of declared capabilities, driver metadata, and unresolved fields.
- `POST /v1/profiles/{profile_id}/selection-check` — check eligibility for target-build configuration selection; requires the exact `TARGET_BUILD_VERIFIED` status.
- `POST /v1/profiles/{profile_id}/activate` — intentionally does not activate hardware. Drafts are rejected; even target-build-verified profiles receive `501 Not Implemented` because runtime activation and physical HIL are outside this Dashboard operation.

Every profile API request requires the operator bearer token from `GATEWAY_OPERATOR_TOKEN`. Enter it in the builder page; it is held in page memory only and is not written to local storage, session storage, cookies, or URLs. The server applies loopback checks, a request-size limit, duplicate-key-safe JSON parsing, operator-only authorization, and a per-client rate limit.

The compatibility preview is explicitly **declarative only**. It does not invoke the native Rust resolver, establish driver implementation or trust, prove a target build, or establish physical/electrical/clinical suitability. A saved profile remains a `DRAFT`; the builder cannot promote lifecycle status. Physical deployment remains behind the separate hardware-in-the-loop gate.
