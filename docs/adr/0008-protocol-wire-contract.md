# ADR 0008: Telemetry protocol wire contract (proposal)

- **Status:** PROPOSED — NOT APPROVED; non-operative decision packet
- **Date:** 2026-11-30
- **Issue:** [#68](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/68)
- **Decision method:** evidence-backed engineering decision under ADR 0017; no separate owner yes/no ceremony for engineering research
- **Scope:** framing, versioning, integrity/CRC, authentication, replay protection, compatibility and failure semantics
- **Depends on:** M2-ENTRY; M1 exit remains blocked in the current status snapshot
- **Downstream:** [Issue #69](https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/69) MUST remain blocked until this ADR records complete, evidence-backed normative parameters and acceptance vectors on the exact implementation base; M2-ENTRY remains a separate milestone prerequisite.

> **Research and implementation boundary.** This is a research-backed proposal, not yet a normative wire contract. The unresolved values below are evidence gaps, not a requirement for a mechanical owner yes/no or human-gate label. Under ADR 0017, the responsible engineering work may select and document parameters when the necessary channel, MCU, threat-model, cryptographic-library and lifecycle evidence exists. No codec implementation, interoperability claim, protocol registration/tag, device provisioning or deployment is authorized by this incomplete draft. M2-ENTRY remains a real implementation prerequisite; procurement, physical testing, and external data/security obligations retain their separate authorization requirements.

## 1. Context and evidence boundary

The canonical engineering specification §8 requires a byte-level contract before codec implementation: framing; major/minor compatibility; byte order and widths; identity, sequence and timestamp semantics; payload units/quality/fault flags; maximum frame size; complete CRC parameters and placement; unknown-field/version handling; malformed/truncated/oversized behavior; authentication tag and key lifecycle; replay, rollover and resynchronization; and optional IR FEC/version negotiation. Rust and Python codecs must share reviewed golden vectors and malformed/fuzz/corruption/duplication/replay/loss/reordering/counter-wrap/unknown-field tests.

The current proto/protocol.cddl explicitly labels itself DRAFT ONLY. It sketches unsigned major version, pseudonymous device identifier, sequence number, monotonic timestamp in microseconds, flags/fault bitmap, opaque payload, optional CRC and reserved authentication tag. Its optional fields and comments leave widths and algorithms unresolved. This CDDL is not a wire specification and is not evidence that a codec exists.

### Evidence classification

| Statement | Classification | Basis / limitation |
|---|---|---|
| The CDDL is explicitly draft-only and leaves CRC/tag parameters pending | IMPLEMENTED (documentation artifact only) | Current main file; no deployed protocol established |
| FR-07 calls for channel-independent, versioned, integrity-checked telemetry tolerant of packet loss | DOCUMENTED | docs/requirements/requirements.yaml; not implemented/verified by this ADR |
| Gateway must reject malformed, unauthenticated, stale or replayed frames according to the approved protocol | DOCUMENTED | docs/spec/ENGINEERING.md §9 |
| Deterministic CBOR encoding rules exist in RFC 8949 §4.2.1 | EXTERNAL STANDARD | Applies only if CBOR is selected |
| HDLC-like octet-stuffed framing and FCS are specified by RFC 1662 | EXTERNAL STANDARD | Comparison point, not a selection or proof of IR suitability |
| Cryptographic key-management lifecycle guidance exists in NIST SP 800-57 Part 1 Rev. 5 | EXTERNAL GUIDANCE | Does not select a device identity or lifecycle policy |

No hardware, optical transceiver, MCU, channel rate, link-layer framing, threat-model review, cryptographic library audit or deployed protocol implementation was independently verified for this ADR. Treat those facts as UNVERIFIED.

## 2. Design goals and threat model to approve

The proposal assumes a constrained, potentially lossy device-to-gateway telemetry channel. The threat model must explicitly include accidental corruption, truncation, insertion/deletion, framing desynchronization, packet loss, duplication, reordering, delayed delivery, replay after receiver restart, sender reboot/counter rollback, spoofing, modification, key compromise, unauthorized enrollment, downgrade, resource-exhaustion frames and parser ambiguity.

Security goals to decide separately:

1. **Integrity against random channel faults:** detect accidental corruption with a specified CRC/FCS and bounded parser.
2. **Authenticity:** prove that a frame was produced by an authorized device/key holder and protect security-relevant header fields from modification.
3. **Replay resistance:** reject duplicate or stale authenticated sequence values, including after gateway restart.
4. **Confidentiality:** decide whether payloads or metadata require encryption. A CRC is not authentication; a MAC is not confidentiality.
5. **Availability:** bound parsing, buffering and authentication work. Do not promise delivery over an unavailable or lossy channel.
6. **Privacy:** identifiers must not directly identify a worker. Pseudonymization is not anonymity; identity mapping and retention remain subject to the separate privacy/legal/data-controller prerequisites that govern those activities.

The project baseline requires audited cryptographic libraries and reviewed key provisioning/rotation/revocation/identity/replay controls; it prohibits bespoke cryptography. ADR 0017 assigns evidence-backed engineering decisions to the responsible implementer; external device provisioning, deployment exposure and human-data processing remain subject to their own prerequisites.

## 3. Candidate framing models — not selected

| Candidate | Mechanism | Advantages | Costs / risks | Questions before selection |
|---|---|---|---|---|
| A. Explicit length prefix | Header carries encoded-frame length; parser consumes exactly that many octets | Bounded allocation and direct length checks; no byte expansion from escaping | Lost/corrupted length can desynchronize stream; needs resynchronization marker or link reset; width and endianness decisions | Does transport preserve octet boundaries? What maximum frame and resync latency are justified? |
| B. Delimiter + escaping | Start/end delimiter with octet escaping or bit stuffing | Can regain boundaries after noise; well-understood precedent in RFC 1662 | Worst-case expansion; escaping state machine; delimiter corruption and malformed escape handling; possible interaction with optical line coding | Is octet transparency available below the IR PHY? What are measured overhead and error behavior? |

RFC 1662 (July 1994, STD 51) defines HDLC-like flag framing, octet transparency and 16-/32-bit FCS options for PPP. It is an existence proof for a design family, not a recommendation to copy PPP into this device. Its link assumptions and FCS parameters must not be transplanted without channel and implementation evidence.

### Required framing semantics, regardless of selected family

These are proposed acceptance properties, not finalized byte assignments:

- Receiver MUST have finite, approved maximum encoded-frame and decoded-payload sizes. Check both before allocation/copy/decode.
- Accept a frame only when exactly one complete frame boundary is established. Partial prefixes, partial escapes, truncated bodies and incomplete trailers are not frames.
- Parser MUST be incremental and bounded across arbitrary input chunk boundaries. Splitting a valid frame at every possible byte boundary must not change its decode result.
- Oversized or malformed candidates MUST be discarded without unbounded buffering. Parser enters a documented resynchronization state and can accept a later valid frame.
- Empty frames, repeated delimiters, invalid escape sequences, impossible lengths and trailing garbage need explicit reject/ignore semantics and counters.
- No malformed candidate may cause partial payload delivery, core state mutation, persistence, alert clearing or replay-window advancement.
- Framing bytes and transport transparency bytes must be distinguished from bytes covered by integrity/authentication calculations.

## 4. Payload encoding and canonicalization

**Decision — payload encoding:** Select CBOR using the **Core Deterministic Encoding Requirements** in IETF RFC 8949 §4.2.1. This is a protocol-level choice that can be made independently of the still-uncharacterized physical link: CBOR is designed for compact messages and small implementations, and the repository already has a CDDL-shaped payload draft. Do not use the legacy length-first map-key ordering profile. Encoders MUST emit preferred serialization, definite-length items only, and core-deterministic map-key ordering. Decoders MUST reject non-deterministic encodings, duplicate map keys, indefinite-length items, malformed items, and trailing bytes after the single top-level payload item. Application-specific field IDs, types, units, numeric ranges, maximum nesting/size, and unknown-extension policy remain to be fixed in the protocol schema; selecting CBOR does not approve the current placeholder CDDL as normative. RFC 8949 §4.2.1 is the normative basis; independent Rust/Python golden vectors and rejection tests belong to #69.

RFC 8610 defines CDDL as notation for CBOR/JSON data structures; RFC 9682 updates its grammar. CDDL validation alone does not define framing, authentication, replay, size limits or error behavior. RFC 8610 §4.2 cautions against making system security depend solely on CDDL matching.

Proposed payload contract requirements:

- Versioned payload types define field meaning, units, range, quality/fault semantics and required/optional status.
- Sensor payload remains opaque until applicable sensor contracts are approved. Do not infer fields from the present placeholder.
- Unknown optional fields may be ignored only when the selected encoding/security profile makes that safe; unknown critical fields or unsupported semantic extensions reject the frame.
- Duplicate map keys, non-canonical encodings, invalid integer ranges, invalid enum values, invalid unit identifiers and trailing encoded items have deterministic outcomes.
- Invalid, missing, stale or out-of-range data must never be coerced into a healthy sample.

## 5. Versioning and compatibility proposal

The current draft has a major-version field only. The engineering specification requires major/minor compatibility rules and unknown-version behavior. Candidate policy for evidence-backed engineering decision:

- **Major version:** incompatible wire or security semantics. Receiver rejects unsupported major versions before payload interpretation.
- **Minor version:** additive changes only, preserving existing required-field meaning and framing/security semantics. Receiver may ignore unknown optional extensions only if explicitly marked non-critical; unknown critical extensions are rejected.
- Sender MUST NOT silently downgrade to a weaker authentication/integrity profile. Receiver MUST NOT negotiate a weaker profile based solely on unauthenticated peer input.
- Version negotiation, if needed, must be authenticated or provisioned out-of-band and define downgrade resistance, transcript binding, timeout and no-common-version behavior.
- Payload schema, security profile and optional FEC profile versions must be unambiguous. Shared or separate version namespaces remain unresolved.
- Compatibility matrix enumerates sender/receiver combinations, accepted versions, extension behavior and expected rejection before release.

Exact field encoding, version-number widths, initial supported version, negotiation mechanism, deprecation window and compatibility commitment remain unresolved engineering inputs until the evidence is sufficient to select them.

## 6. CRC / accidental-error detection

A CRC/FCS detects many accidental transmission errors; it does not authenticate a sender and does not prevent deliberate modification or replay. It is not a security primitive.

Before any CRC is selected, the ADR must specify and justify the complete tuple:

- width;
- generator polynomial (full representation and omitted-leading-term convention);
- initial register value;
- input/reflection convention;
- output/reflection convention;
- final XOR;
- augmentation/direct vs non-direct convention where applicable;
- exact covered byte range and ordering;
- placement, width and wire byte order;
- residue/check value and published test vectors.

The contract must define whether CRC covers encoded header, payload, authentication metadata/tag, or another exact byte sequence. If authentication is selected, relationship/order of CRC and authentication verification must be explicit. Parser must not trust length or claimed device identity merely because a CRC passes.

RFC 1662 specifies an FCS calculation domain and 16-/32-bit options for PPP; this is a reference example only. It does not establish a suitable polynomial, width or byte order for this project's channel.

**Testable requirements after approval:**

1. Published check vectors and at least one independently generated vector match across Rust and Python.
2. Mutating every covered bit in selected small vectors produces the expected integrity failure; property tests sample broader lengths and positions.
3. A one-bit corruption in framing, header, payload, CRC or tag is classified at the correct layer; no corrupted frame reaches application delivery.
4. Corruption outside defined CRC coverage is explicitly tested and documented rather than assumed protected.
5. Wrong CRC length, wrong wire order, truncated CRC and appended bytes reject deterministically.
6. CRC failure never advances replay state or persists a sample.

No polynomial, width, init, xor, reflection, residue, placement or byte order is selected here.

## 7. Authentication and confidentiality

The security service must be selected by the engineering decision record after a threat-model and deployment-context review:

- authenticity + integrity only;
- authenticated encryption (authenticity + integrity + confidentiality);
- or a documented reason confidentiality is unnecessary.

Candidate families for evaluation include a standardized MAC construction and an authenticated-encryption construction supported by an audited library. NIST SP 800-38D specifies GCM/GMAC as authenticated encryption/authentication-only modes for an underlying approved block cipher; it is a reference for one family, not a selection. Final choice must consider implementation support, nonce requirements, key storage, performance on selected MCU, tag truncation, failure behavior and independent cryptographic review. No custom primitive or ad hoc composition is permitted.

Candidate AEAD evidence now includes **ChaCha20-Poly1305** (IETF RFC 8439, June 2018) alongside AES-GCM/GMAC:

- RFC 8439 fixes a 256-bit key, 96-bit nonce and 128-bit Poly1305 tag for AEAD_CHACHA20_POLY1305. The nonce MUST be unique for every invocation under the same key; random nonce generation is not an acceptable substitute for a designed uniqueness mechanism. Tag truncation MUST NOT be used.
- RFC 8439 describes constant-time implementation requirements and explicitly warns that nonce reuse repeats the keystream and one-time Poly1305 key. A reboot-safe counter/session-epoch design is therefore a prerequisite, not a later optimization.
- RFC 9053 registers the COSE ChaCha20/Poly1305 algorithm identifier 24 with a 256-bit key and 128-bit tag. This is useful only if the project later selects a COSE envelope; it does not select CBOR or a protocol profile.
- These sources make ChaCha20-Poly1305 a concrete candidate for constrained software-only implementations. They do not prove constant-time behavior, performance, memory use, or suitability of any Rust crate on the selected MCU. The library, target build, nonce construction, key lifecycle and side-channel review remain unresolved.

Authentication input must bind all security-relevant metadata, including at minimum protocol/security profile, sender identity or authenticated key context, sequence/counter, message type and payload. Exact associated-data/transcript definition, serialization, domain separation, tag placement and tag length remain unresolved.

Receiver behavior proposal:

- Resolve a candidate security association from trusted provisioning/configuration context; an unauthenticated claimed device identifier must not itself grant trust.
- Check bounded framing/length before expensive cryptographic work.
- Verify authentication before releasing payload to application code or committing replay state.
- Use the audited library's constant-time tag verification API; do not implement tag comparison manually.
- Missing key, unknown identity, invalid tag, unsupported security profile or authentication backend failure rejects closed. Never fall back to unauthenticated telemetry.
- Do not expose secret-dependent failure distinctions over the link. Internally retain bounded, privacy-safe counters/reason codes.
- If encryption is approved, define nonce uniqueness, authenticated associated data, plaintext/ciphertext boundaries, tag failure behavior and rekey-before-exhaustion requirements.

Not selected: algorithm, primitive, mode, key size, nonce size/format, tag size, truncation, KDF, domain-separation label, associated-data encoding, library/crate, hardware key storage, confidentiality policy.

## 8. Device identity and key lifecycle — unresolved engineering design

The current CDDL describes a pseudonymous identifier, but its origin, uniqueness, stability, privacy properties and trust binding are unspecified. A numeric identifier is not proof of identity.

Before authenticated codecs or devices can be authorized, the engineering decision record must define an end-to-end lifecycle:

1. identity namespace and whether IDs are stable, rotating or session-scoped;
2. enrollment authority and proof of possession;
3. key generation, entropy source, provisioning channel and custody;
4. key-to-device binding and gateway trust-store representation;
5. storage/isolation on selected MCU/board and gateway;
6. activation, rotation cadence/triggers, overlap and retirement;
7. revocation, lost/stolen device, suspected compromise and fleet recovery;
8. backup/restore, factory reset, decommissioning and secure erasure;
9. audit events, access control, operator roles and recovery authorization;
10. privacy separation between device pseudonym and worker identity.

NIST SP 800-57 Part 1 Rev. 5 (May 2020) provides general key-management guidance. It is not a device provisioning design and does not authorize a specific identity/key scheme.

No device ID allocation, key generation, provisioning, test key, shared fleet secret, rotation, revocation or recovery behavior is approved by this ADR.

## 9. Replay, ordering, reboot and resynchronization

The current schema proposes a monotonically increasing sequence number. That alone is insufficient: replay protection requires authenticated sequence state and a defined relationship between sender reboot, key lifetime and receiver persistence.

A candidate receiver model is a per-security-association sliding replay window with highest authenticated sequence value and bitmap of recently accepted values. RFC 4303 §3.4.3 and Appendix A describe sequence-based anti-replay and a window for IPsec ESP. This is a conceptual reference only; its SA model and parameters are not adopted.

Required semantics to resolve in the engineering decision:

- Sequence numbers are scoped to an authenticated sender/security association, not trusted as a global device counter.
- Sequence/counter is covered by authentication.
- Duplicate and too-old authenticated frames are rejected. Reordering inside an approved window may be accepted; window size and age semantics need justification by channel measurements.
- An unauthenticated packet never advances, shrinks or otherwise mutates replay state.
- Replay-window advancement and accepted-frame persistence are atomic or recoverable so a process crash cannot reopen an accepted replay.
- Sender counter persistence across reboot must be guaranteed, or a new authenticated session/key epoch established before sending. Counter rollback under the same key is forbidden.
- Counter exhaustion fails closed before wrap. Define rekey/session-renewal boundary with sufficient margin; never silently wrap to zero.
- Receiver restart restores replay state durably before accepting traffic, or requires a fresh authenticated epoch. Loss/corruption of replay state fails closed rather than resetting to accept-all.
- Clock timestamps are diagnostic/order metadata, not a substitute for replay counters; clock rollback does not disable replay checks.
- Define behavior for out-of-window packets, resynchronization, long offline intervals, gateway restore, duplicate retransmission and legitimate re-enrollment.

No counter width, replay-window size, persistent storage format, epoch/session handshake, reboot behavior, rollover threshold or resynchronization protocol is selected.

## 10. Error and failure semantics

The parser and gateway must distinguish bounded internal reason codes for: framing desynchronization; truncated header/body/trailer; malformed escape/encoding; length below minimum or above maximum; unsupported major version/critical extension; non-canonical or structurally invalid payload (if selected); CRC/FCS mismatch; unknown/revoked device/security association; authentication/tag failure; replay duplicate/stale-window/counter exhaustion; persistence/replay-state failure; unsupported security profile/downgrade attempt.

External behavior and diagnostic detail remain subject to threat-model review. Rejections must not disclose key material, tag comparisons, raw health payloads or worker identity. Counters must be bounded and avoid attacker-controlled unbounded labels.

**Fail-closed invariant:** any parse, integrity, authentication, replay or durable-state failure yields no accepted sample/event, no healthy measurement, no alert clearing, no replay-state advance and no durable telemetry commit. A transport fault remains observable as a fault/stale condition; it must never be represented as healthy data. Alert events may not be silently dropped.

Whether gateway sends acknowledgement/NACK, retries, rate-limits, quarantines a peer or terminates a session is a separate transport/availability policy decision; do not invent it in the codec.

## 11. Optional FEC and link-specific concerns

The engineering specification lists optional IR FEC and version negotiation, but physical link is not selected or characterized. FEC is a link profile, not a substitute for framing, CRC or cryptographic authentication. Any FEC profile needs independent versioning, code parameters, interleaving, correction limits, residual-error characterization and a test channel model. No optical carrier, modulation, line code, FEC, range, sunlight/EMI tolerance, retry or packet-drop policy is selected here.

## 12. Conformance and acceptance test plan

After this ADR records exact values with independent vectors, Issue #69 must implement parameterized tests and replace placeholders with the recorded vectors:

| Area | Testable cases | Expected result |
|---|---|---|
| Framing | valid single/back-to-back; every chunk split; empty; delimiter in payload; invalid escape; truncation; noise | exact decode for valid frames; bounded deterministic rejection/resync for invalid |
| Bounds | minimum, maximum, max+1; integer overflow in length; huge declared length; many partial frames | accept only approved range; no unbounded allocation/buffering |
| Encoding | valid schema; duplicate keys; unknown optional/critical fields; invalid types/ranges; trailing item; non-deterministic encoding if forbidden | deterministic accept/reject per approved profile |
| Versioning | supported major/minor; unknown major; unknown minor; unknown critical extension; downgrade; no common profile | documented compatibility matrix enforced |
| CRC | known vectors; cross-language parity; bit flips at every covered region; bad width/order/truncated trailer | exact check; reject before delivery |
| Authentication | valid tag; altered header/payload/tag; wrong key; unknown/revoked association; malformed tag; no-key state | accept only authenticated frames; fail closed |
| Replay | first use; duplicate; stale; in-window reorder; beyond-window reorder; forged high counter; sender reboot; receiver restart; restore loss; rollover | only authenticated, policy-eligible sequence accepted; no state mutation on unauthenticated input |
| Persistence | crash before/after durable transaction; crash between authentication/replay update and sample commit | no replay acceptance after crash; atomic or safely recoverable outcome |
| Fuzz/property | arbitrary bytes, chunking, lengths, escape state, map nesting, counters; fixed/reportable seeds | no panic, unbounded resource use, partial delivery or state corruption |
| Differential | identical fixtures and approved vectors in Rust and Python | byte-for-byte encoder parity and identical decoder outcomes |
| Channel simulation | loss, duplication, reordering, corruption, delay, truncation, resync | deterministic, documented fault behavior; no claim of physical IR performance |

Acceptance evidence must include exact approved ADR/PR head; complete protocol parameter registry; normative byte diagrams; frame-byte coverage table for CRC/authentication; positive and negative golden vectors; independent vector provenance; Rust/Python parity; parser fuzz/property results; replay/persistence crash tests; compatibility matrix; exact-head CI.

Tests must not embed production secrets or reusable fleet keys. Synthetic test keys must be marked test-only and impossible to load in production configuration.

## 13. Options and trade-offs for the engineering decision

| Decision | Options to evaluate | Material trade-off |
|---|---|---|
| Framing | length-prefix; delimiter + octet escape; link-provided packet boundaries | bounded parsing vs resynchronization vs expansion/PHY constraints |
| Payload encoding | deterministic CBOR; another compact specified encoding | ecosystem/tooling vs parser complexity and byte overhead |
| CRC | no CRC when authenticated channel already covers errors; CRC/FCS plus authentication | early accidental-error detection vs extra bytes/compute; never security |
| Security service | authenticity only; authenticated encryption | privacy exposure vs compute, nonce and key lifecycle complexity |
| Authentication | standardized MAC; AEAD with associated data | code path and nonce requirements; audited MCU support |
| Replay | strict monotonic per-association counter; sliding window for bounded reordering | simplicity vs reorder tolerance and durable state complexity |
| Compatibility | major/minor additive profile; explicit capability negotiation | static simplicity vs negotiation/downgrade surface |
| Identity/key lifecycle | per-device credentials, session-derived keys, other reviewed design | provisioning complexity, blast radius, privacy and recovery |

The full framing, integrity and security profile cannot be responsibly finalized until actual transport boundaries, maximum payload needs, MCU/crypto acceleration and key-storage capabilities, gateway persistence model, offline/reorder behavior and operational provisioning authority are evidenced. These gaps do not invalidate the independent CBOR payload-encoding decision above.

## 14. Unresolved protocol design inputs

The following items remain **UNRESOLVED — EVIDENCE REQUIRED**:

- [ ] threat model and whether confidentiality is required;
- [ ] physical/link framing constraints and selected framing family;
- [x] payload encoding and canonicalization/rejection policy: CBOR with RFC 8949 Core Deterministic Encoding Requirements; reject indefinite-length/non-deterministic items, duplicate map keys and trailing bytes. Field schema and bounded-resource limits remain open;
- [ ] major/minor representation, extension criticality and negotiation/downgrade policy;
- [ ] maximum encoded frame and decoded payload bounds;
- [ ] CRC presence, algorithm, complete parameter tuple, coverage and wire placement;
- [ ] authentication construction, security profile, key size, nonce, tag size, truncation and associated-data definition;
- [ ] device identity namespace, pseudonym lifecycle and trusted identity binding;
- [ ] enrollment/provisioning, storage, rotation, revocation, compromise and recovery lifecycle;
- [ ] sequence width, epoch semantics, replay window, persistence, reboot, rollover and resynchronization;
- [ ] rejection counters, acknowledgements, retry and quarantine policy;
- [ ] FEC and channel profile;
- [ ] compatibility/deprecation support window and release policy.

The engineering decision record must explicitly name selected scope, parameter values, evidence, uncertainty, and rejected alternatives. A generic approval statement is insufficient if any normative parameter remains ambiguous.

## 15. Consequences and downstream gate

Resolving this ADR allows Rust/Python implementations to share one byte contract and makes gateway rejection/replay semantics testable. Costs include header/tag/FCS overhead, parser and persistent replay-state complexity, key provisioning/rotation/recovery operations, possible resynchronization latency, and constrained-device crypto/storage demands. These cannot be quantified until hardware and channel facts are known.

**Issue #69 remains blocked** until all normative protocol/security choices needed by its codec scope are resolved in an evidence-backed ADR revision with exact selected parameters, independent vectors and executable acceptance criteria, and M2-ENTRY is satisfied. No implementation may infer defaults from CDDL placeholders or RFC examples.

## 16. Official references (revision-pinned)

Accessed **2026-11-30**. These references are research inputs, not adopted protocol profiles.

1. IETF, **RFC 8949**, *Concise Binary Object Representation (CBOR)*, December 2020, especially §4.2.1 (core deterministic encoding). https://www.rfc-editor.org/rfc/rfc8949.html
2. IETF, **RFC 8610**, *Concise Data Definition Language (CDDL)*, June 2019; updated by RFC 9682. https://www.rfc-editor.org/rfc/rfc8610.html
3. IETF, **RFC 9682**, *Updates to the Concise Data Definition Language (CDDL) Grammar*, November 2024. https://www.rfc-editor.org/rfc/rfc9682.html
4. IETF, **RFC 1662**, *PPP in HDLC-like Framing*, July 1994, STD 51; §§3–5 and appendices (illustrative framing/FCS family only). https://www.rfc-editor.org/rfc/rfc1662.html
5. IETF, **RFC 4303**, *IP Encapsulating Security Payload (ESP)*, December 2005; §3.4.3 and Appendix A (sequence-based anti-replay reference only). https://www.rfc-editor.org/rfc/rfc4303.html
6. NIST, **SP 800-38D**, *Recommendation for Block Cipher Modes of Operation: Galois/Counter Mode (GCM) and GMAC*, November 2007, final publication. NIST announced revision planning in March 2024; this citation pins the final edition consulted, not a claim it is the latest future revision. https://csrc.nist.gov/pubs/sp/800/38/d/final
7. NIST, **SP 800-57 Part 1 Rev. 5**, *Recommendation for Key Management: Part 1 – General*, May 2020. https://csrc.nist.gov/pubs/sp/800/57/pt1/r5/final
8. IETF, **RFC 8439**, *ChaCha20 and Poly1305 for IETF Protocols*, June 2018; §§2.3, 2.5, 2.8 and security considerations (256-bit key, 96-bit unique nonce, full 128-bit tag, AEAD construction). https://www.rfc-editor.org/rfc/rfc8439.html
9. IETF, **RFC 9053**, *CBOR Object Signing and Encryption (COSE): Initial Algorithms*, August 2022; §4.3 and Table 7 (COSE ChaCha20/Poly1305 identifier 24, 256-bit key, 128-bit tag). https://www.rfc-editor.org/rfc/rfc9053.html

## 17. Decision and implementation readiness record

- **Current disposition:** PARTIALLY DECIDED — CBOR core deterministic payload encoding selected; framing, size bounds, CRC, security profile, identity/key lifecycle, replay persistence and channel profile remain unresolved
- **Decision authority:** engineering decisions are evidence-backed under ADR 0017; no separate owner yes/no or delegated attestation is required
- **Proposal PR:** #151
- **Implementation authorization:** NOT GRANTED; exact parameters, vectors and tests are incomplete
- **Milestone prerequisite:** M2-ENTRY remains unsatisfied in the current project state
- **Issue #69:** BLOCKED pending the evidence-backed protocol decision and M2 entry

This is not a request for a generic owner approval. Continue source research and resolve each parameter from actual link, MCU, gateway persistence, threat-model and library evidence. Record any remaining external prerequisite precisely; do not convert an engineering evidence gap into an owner-response blocker.
