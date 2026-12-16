# Hardware profile, driver, and device-lifecycle threat model

- **Status:** M4 software threat model; implementation and verification tracked by Issue #607.
- **Scope:** profile authoring and validation, driver package admission, device enrollment, configuration rollout, firmware lifecycle, calibration metadata, Gateway transport, and fleet operations.
- **Boundary:** this is not a hardware safety assessment, penetration-test report, formal safety case, or evidence of physical support. Electrical, timing, mechanical, and physical HIL evidence remains profile-specific.

## Security objectives

1. Reject malformed, ambiguous, stale, unauthorized, or tampered inputs before persistence or activation.
2. Keep vendor code outside the Gateway trust boundary. The Gateway verifies driver metadata, signatures, hashes, compatibility, and immutable pins; it never imports or executes third-party driver code.
3. Bind every device, configuration, firmware, calibration, and evidence record to an immutable identity and revision.
4. Isolate devices and operators; one device or tenant identity must not authorize access to another.
5. Fail closed when required electrical, timing, compatibility, trust, identity, freshness, or provenance facts are unknown.
6. Keep the default data plane synthetic/non-human and minimize telemetry, logs, exports, and diagnostics.

## Assets and trust boundaries

| Asset | Security property | Boundary / authority |
|---|---|---|
| Hardware profile and schema | Integrity, strict versioning, no secrets or personal data | Profile registry; repository-controlled schemas |
| Device descriptor and instance identity | Correct role, profile binding, lifecycle state | Enrollment/admin boundary; instance IDs are not reusable profile data |
| Driver manifest and package | Authenticity, integrity, exact source and package pin | Driver trust roots and immutable package pins |
| Trust roots and revocation state | Restricted mutation and auditable rotation | Explicit local identity-admin principal; no public registration |
| Firmware image and rollback metadata | Authenticity, anti-downgrade, target compatibility | Signed update policy and device-side boot/update boundary |
| Pin, bus, clock, rail, and power declarations | Safety-relevant configuration integrity | Profile validation; unknown required facts prevent activation |
| Calibration and physical evidence | Exact profile/instance/procedure binding | Separate evidence records and authorized review |
| Device events and telemetry | Confidentiality, integrity, freshness, bounded retention | Gateway authorization, transport, storage, and export boundaries |
| Remote commands and rollout jobs | Authorization, freshness, ordering, replay resistance | Browser-origin/CSRF or authenticated non-browser client; per-device scope |

Untrusted inputs include uploaded profiles, imported descriptors, driver manifests and artifacts, vendor repositories, device-reported identity/version, calibration files, telemetry, browser requests, remote commands, and restored backups. A signed package is not automatically compatible or safe; signature verification is only one admission condition.

## Threats, controls, and verification

### T1 — Malicious or ambiguous profile

**Attack:** a profile contains unknown critical fields, duplicate JSON keys, non-finite numbers, schema references outside the repository schema directory, secret or personal data, conflicting pins, impossible clocks, or unsafe power declarations.

**Controls:** strict UTF-8/JSON parsing; duplicate-key and non-finite-value rejection; bounded inputs; closed schema fields; repository-local schema references; profile privacy scanning; immutable revisions; compatibility checks for bus, address, pin, clock, power, isolation, and resource budgets. Unknown required facts remain UNSET/UNVERIFIED, never guessed. A profile below the required lifecycle state cannot be selected.

**Verification:** malformed/oversized/duplicate-key/schema-reference fixtures; unknown critical field rejection; credential and personal-data leakage tests; pin conflict, unsupported capability, clock/rail range, and unknown-required-fact tests.

### T2 — Driver substitution, tampering, or compromised supply chain

**Attack:** an attacker replaces a package after review, changes a manifest, adds an unexpected file, replays a revoked release, substitutes a source revision, or supplies a driver outside its authorized role.

**Controls:** detached Ed25519 signature verification; exact trust-root and driver-ID authorization; immutable source revision; canonical manifest; per-blob and whole-package SHA-256; bounded file count and package size; strict manifest fields; semantic-version and profile/firmware/toolchain compatibility pins; revocation and minimum-version policy. The Gateway never imports or executes driver code.

**Verification:** modified manifest/signature, modified blob, unexpected file, wrong package digest, unknown/revoked/unauthorized key, wrong source revision, and incompatible-version tests.

### T3 — Trust-root compromise or unauthorized trust change

**Attack:** an untrusted user adds a key, replaces an active root, broadens authorized driver IDs, or disables revocation.

**Controls:** trust-root changes require the explicit local identity-admin principal and purpose-scoped authorization; record only redacted audit metadata; use key IDs and revisioned policy; support revocation; do not expose public key registration.

**Verification:** unauthenticated, wrong-role, wrong-purpose, duplicate-key, revoked-key, and unauthorized-driver tests; audit records must not contain private key material.

### T4 — Counterfeit identity, enrollment replay, and cross-device access

**Attack:** a device clones another device identifier, replays an enrollment challenge, reuses a retired identity, or accesses another tenant/device's records.

**Controls:** opaque per-device identity; authenticated provisioning; one-time/fresh enrollment challenges; server-side ownership and scope checks; explicit lifecycle state; revocation/retirement; bounded replay windows; audit of privileged actions. A profile ID is not a device identity.

**Verification:** duplicate and replayed enrollment; revoked/retired identity; cross-device and cross-tenant read/write; stale challenge; identity/profile mismatch.

### T5 — Unsafe configuration rollout or rollback

**Attack:** an attacker replays an old configuration, changes a profile between validation and activation, targets the wrong device, or forces a downgrade.

**Controls:** immutable profile revision and digest; rollout plan bound to target identity and expected current revision; validate compatibility before staging; compare-and-swap activation; explicit staged/active/failed state; monotonic version floor where supported; rollback only to an authenticated, policy-allowed revision.

**Verification:** stale expected revision, digest mismatch, wrong device, interrupted rollout, replay, disallowed downgrade, and recovery after partial failure.

### T6 — Firmware or boot-chain substitution

**Attack:** a forged, wrong-target, partially downloaded, or older image is activated; rollback metadata is corrupted.

**Controls:** signed firmware manifest/image; target and hardware-revision compatibility; bounded image size; digest verification; atomic slot/commit semantics; anti-rollback counter where supported; recovery image and watchdog behavior. Software simulation cannot prove secure boot or flash atomicity on physical hardware.

**Verification:** signature/hash failure, wrong target, truncated image, interrupted write, downgrade, invalid rollback metadata, and recovery-state tests; physical boot/HIL evidence remains separate.

### T7 — Calibration or physical-evidence tampering

**Attack:** a calibration record is edited, replayed for another sensor instance, or used to imply physical support for a different profile revision.

**Controls:** immutable calibration/evidence artifact digests; bind evidence to exact device instance, profile ID/revision, firmware, procedure, instrument, and timestamp; distinguish result from review/acceptance; retain unknown values as unknown. Simulation is never physical calibration evidence.

**Verification:** profile/instance/revision mismatch, modified artifact, stale evidence, pending/rejected review, and profile-revision change tests.

### T8 — Denial of service and parser/resource exhaustion

**Attack:** oversized or deeply nested inputs, excessive package files, unbounded queues, pathological retries, or expensive validation exhaust CPU, memory, storage, or operator attention.

**Controls:** bounded bytes, fields, nesting, package file count, batch size, queue capacity, retry/backoff, and retention; reject before allocation where possible; preserve reserved fault/alert capacity; avoid logging raw payloads; quarantine repeated invalid inputs.

**Verification:** boundary and oversized inputs, nesting limits, queue saturation, retry storms, malformed frames, and bounded-time tests.

### T9 — Telemetry exfiltration, privacy leakage, and retention abuse

**Attack:** profile metadata or operational events include credentials/personal data; logs, backups, exports, or remote delivery expose raw physiological data or identifiers.

**Controls:** synthetic/non-human data only by default; explicit data classification; minimized pseudonymous identifiers; redact before persistence/log/export; scoped authorization; retention and deletion lifecycle; backup expiry and restore reconciliation; no credentials or raw payloads in audit logs. Human-data use requires separate approvals and is outside this task.

**Verification:** secret/identifier leakage scans; cross-scope export tests; deletion/tombstone and backup-restore reconciliation; retention boundary tests.

### T10 — Remote command abuse and transport downgrade

**Attack:** an attacker forges, replays, redirects, or races a remote command; trusts attacker-controlled proxy headers; or uses an unencrypted/weak transport.

**Controls:** explicit remote opt-in; TLS/mTLS policy; trusted-origin and proxy allowlists; same-origin and CSRF checks for browser mutations; separately authenticated non-browser clients; per-device authorization; nonce/sequence/freshness checks; idempotency; payload-free audit. No command may bypass local safety interlocks.

**Verification:** missing TLS/client identity, unsafe URL/redirect/proxy, CSRF, stale/replayed command, wrong device, duplicate idempotency key, and unauthorized role tests.

## Risk treatment and release boundary

- Software controls are necessary but do not establish electrical safety, sensor accuracy, mechanical suitability, secure boot, radio/optical compliance, or physical reliability.
- Any unknown critical voltage, current, pin, clock, isolation, thermal, mechanical, timing, or sensor fact prevents activation of the affected profile capability.
- Local alert and fail-safe behavior must remain effective when Gateway connectivity, remote delivery, or fleet services fail.
- No production deployment, procurement, participant activity, human-data collection, clinical claim, or physical support claim follows from these tests.
- Residual risks require a separate profile-specific review and the existing project safety/evidence governance.

## Traceability

The machine-readable companion is docs/safety/hardware-configuration-hazards.yaml. The automated regression suite is tests/test_hardware_profile_security.py; existing profile and driver-policy suites remain authoritative for schema, privacy, signature, package-hash, trust-root, and compatibility behavior. Related architecture and lifecycle decisions: ADR 0028, docs/architecture/hardware-platforms.md, gateway/profile_registry.py, and gateway/driver_policy.py.
