# ADR 0008 — Telemetry protocol v1.0 wire contract

- **Status:** DECIDED — normative software wire contract for v1.0 codec implementation
- **Date:** 2026-12-02
- **Issue:** https://github.com/mojtaba-arvin/health-monitoring-helmet/issues/68
- **Decision method:** evidence-backed engineering decision under ADR 0017
- **Depends on:** M2-ENTRY, accepted by M1/M2 milestone gate Run #46882831102
- **Downstream:** Issue #69 may implement the Rust/Python codecs and golden vectors against this exact contract.

> **Boundary.** This ADR fixes the application-level bytes and security semantics. It does not select a physical board, optical transceiver, transport framing, modulation, FEC, key-storage component, or procurement path. A link adapter must deliver one complete bounded protocol frame to the codec. Physical-link framing and hardware integration remain separate tasks. No production key, human data, or real health record belongs in the repository.

## 1. Decision summary

| Area | v1.0 decision |
|---|---|
| Protocol version | Major 1, minor 0; no in-band negotiation |
| Frame | Fixed 36-byte header, ciphertext payload, 16-byte AEAD tag, 4-byte CRC |
| Maximum frame | 512 bytes total; payload maximum 456 bytes; no protocol fragmentation |
| Integer byte order | Big-endian for every multi-byte header field and CRC word |
| Payload | CBOR using RFC 8949 §4.2.1 Core Deterministic Encoding Requirements |
| Authentication and confidentiality | ChaCha20-Poly1305 AEAD, 256-bit per-device key, 96-bit nonce, full 128-bit tag |
| Nonce | 32-bit key epoch || 64-bit sequence, both big-endian; unique for each invocation under a key |
| Accidental-error check | CRC-32C, complete parameter tuple in §5; CRC is not authentication |
| Replay | Authenticated 64-frame sliding window per device and key epoch |
| Unknown fields | Unknown critical keys reject; optional extension keys may be ignored under the rules in §4 |
| Failure | Fail closed; no partial sample delivery, alert clearing, replay-state advance, or durable commit |

## 2. Layering and transport boundary

The protocol frame is one complete application message. The codec API accepts exactly one frame byte string and returns either one fully authenticated, decoded message or a bounded rejection result.

- A packet-preserving transport passes one frame as one packet.
- A byte-stream transport must have a separate link adapter that establishes frame boundaries, performs any required escaping/resynchronization, and passes only complete frames to this codec.
- Link-specific delimiters, line coding, IrDA SIR framing, FEC, retries, acknowledgements, radio scheduling and physical packet limits are not part of this application frame and are not selected here.
- The adapter and codec must enforce the 512-byte limit before allocating or copying attacker-controlled lengths.
- v1.0 has no application-level fragmentation or reassembly. A transport that cannot carry a frame must use a separately specified bounded adapter or is not compatible with v1.0; it must not silently split the application payload.

This separation keeps the protocol independent of the still-unselected physical link and does not imply that any present Renode model emulates a future optical or radio link.

## 3. Binary frame layout

A v1.0 frame is:

`header[36] || ciphertext[payload_length] || tag[16] || crc32c[4]`

| Offset | Width | Field | v1.0 rule |
|---:|---:|---|---|
| 0 | 1 | major_version | MUST equal 1 |
| 1 | 1 | minor_version | MUST equal 0 for this profile |
| 2 | 1 | security_profile | MUST equal 1 (ChaCha20-Poly1305 + CRC-32C) |
| 3 | 1 | flags | MUST be zero; reserved for a future major version |
| 4 | 8 | device_id | Non-zero pseudonymous device identifier |
| 12 | 4 | key_epoch | Non-zero key epoch for this device |
| 16 | 8 | sequence | Non-zero unsigned sequence within the key epoch |
| 24 | 8 | monotonic_timestamp_us | Device monotonic time in microseconds; diagnostic/order metadata only |
| 32 | 2 | payload_length | Ciphertext/plaintext length; 0 through 456 |
| 34 | 2 | reserved | MUST be zero |
| 36 | payload_length | ciphertext | AEAD encryption of one deterministic-CBOR payload |
| 36 + payload_length | 16 | tag | Full Poly1305 authentication tag |
| 52 + payload_length | 4 | crc32c | CRC-32C over header, ciphertext and tag |

The header is exactly 36 bytes. All multi-byte fields are unsigned big-endian integers. There is no implicit padding. The total frame length MUST equal `36 + payload_length + 16 + 4`; trailing bytes and truncated frames are rejected. The maximum is therefore exactly 512 bytes when payload_length is 456.

The device identifier is a pseudonym, not a worker identifier and not proof of authenticity. Trust is established only by successful AEAD verification against a configured per-device key. The monotonic timestamp MUST NOT be used as a replay counter and MUST NOT be assumed to survive device reboot.

## 4. Payload encoding and version compatibility

The encrypted plaintext is exactly one CBOR top-level map using the **Core Deterministic Encoding Requirements** in IETF RFC 8949 §4.2.1.

Required top-level keys:

| Key | Type | Meaning |
|---:|---|---|
| 0 | unsigned integer | message_type: 1=measurement, 2=device-fault/state, 3=heartbeat, 4=alert-event |
| 1 | map | message body; its typed fields are defined by the applicable sensor/core contracts |

Rules:

- Preferred serialization and core-deterministic map-key ordering MUST be used.
- Indefinite-length items, non-preferred integer/length encodings, duplicate map keys, malformed items, trailing bytes and a non-map top-level item MUST be rejected.
- Keys 0 and 1 are mandatory and MUST appear exactly once.
- Unknown top-level keys 2–127 are critical/reserved in v1 and MUST be rejected.
- Unknown top-level keys 128–65535 are non-critical extension keys and MAY be ignored. They MUST NOT change the meaning of required fields. No such extension key is assigned in v1.0.
- Unknown message_type values MUST be rejected. Body-map field types, units, ranges, quality and fault semantics remain governed by their versioned sensor/core contracts; this ADR does not invent sensor semantics.
- CBOR tags are not used in v1.0. A decoder MUST reject them unless a later version explicitly registers one.

Version policy:

- v1.0 is the first supported profile. A v1.0 decoder MUST accept only major=1 and minor=0. No negotiation or downgrade negotiation occurs in v1.0.
- An unsupported major version or security_profile is rejected before payload delivery.
- A future v1.x specification may add only non-critical fields with keys 128–65535 and MUST preserve all v1.0 meanings and security semantics. A future v1.x decoder MUST accept v1.0; it MAY accept a higher minor only when every unrecognized field is non-critical. The v1.0 decoder rejects minor values it does not implement.
- Unknown critical fields, non-zero reserved flags, or non-zero reserved header bytes are rejected.
- A sender MUST NOT retry using a weaker security profile after a receiver rejects a frame.

## 5. CRC-32C accidental-error detection

The frame uses CRC-32C (Castagnoli) with the following complete tuple:

| Parameter | Value |
|---|---|
| Width | 32 bits |
| Generator polynomial | `0x1EDC6F41` (normal, full polynomial representation) |
| Initial register | `0xFFFFFFFF` |
| Input reflection | true |
| Output reflection | true |
| Final XOR | `0xFFFFFFFF` |
| Check value for ASCII `123456789` | `0xE3069283` |
| Wire representation | 4-byte big-endian word |
| Coverage | All 36 header bytes, all ciphertext bytes, and all 16 tag bytes; CRC field excluded |

The receiver MUST check the frame-size and length bounds before computing the CRC. CRC validation occurs before AEAD verification to cheaply reject accidental corruption. A passing CRC does not authenticate the sender and MUST NOT authorize payload parsing, replay-state changes, or sample delivery. AEAD remains the security boundary.

The CRC-32C polynomial and calculation procedure are grounded in IETF RFC 3720 (iSCSI), Appendix B. The standard check value is included as a cross-implementation test vector.

## 6. Authentication, confidentiality and nonce construction

Security profile 1 is **AEAD_CHACHA20_POLY1305** as specified by IETF RFC 8439:

- Key: exactly 256 bits (32 bytes).
- Nonce: exactly 96 bits (12 bytes).
- Authentication tag: exactly 128 bits (16 bytes); truncation is forbidden.
- Associated authenticated data (AAD): the exact 36-byte header, byte-for-byte as transmitted.
- Plaintext: the deterministic-CBOR payload.
- Ciphertext length: exactly payload_length; ChaCha20-Poly1305 does not add padding.
- The full header is authenticated, including device_id, key_epoch, sequence, timestamp, payload_length, version, profile and reserved fields.

Nonce construction is fixed as:

`nonce = BE32(key_epoch) || BE64(sequence)`

The pair MUST be unique for every AEAD invocation under a given key. Each device has a unique key; fleet-wide shared keys are forbidden. The key_epoch MUST increase monotonically per device and MUST never be reused, even after key rotation. sequence MUST increase monotonically within an epoch and MUST NOT wrap. A sender must durably reserve/increment the sequence before encryption. If sequence state is lost or rolled back after reboot, the device MUST NOT transmit under that key; it must be reprovisioned with a new key and a new, never-reused epoch first. Random nonce generation is not used.

The receiver resolves the key from its trusted device/key-epoch store; an unauthenticated device_id is only a lookup hint, not an authorization decision. It verifies the complete AEAD tag using a vetted library's constant-time verification API. Missing, unknown, revoked or mismatched keys; unsupported profiles; malformed tags; and authentication backend failures reject closed. There is no unauthenticated fallback.

Key lifecycle requirements for the eventual product are: independently generated per-device keys; authenticated/out-of-band enrollment; protected device and gateway storage; explicit rotation to a never-reused epoch; immediate revocation on compromise/loss; and no keys or production credentials in Git, CI artifacts or test fixtures. The physical secure-storage component and provisioning ceremony remain hardware/operations decisions and are not implied by this codec contract. Tests use synthetic, non-production keys only.

RFC 8439 is an algorithm specification, not an audit of any selected crate or MCU implementation. The codec implementation must use a maintained, reviewed library, pin its version, test its target support and document the constant-time verification API. Performance, memory use and side-channel resistance on the eventual board remain unmeasured.

## 7. Replay, ordering, reboot and persistence

Replay state is scoped to the authenticated pair `(device_id, key_epoch)`. Each receiver maintains a 64-sequence sliding window consisting of the highest authenticated sequence and a 64-bit bitmap:

- A sequence above the current high-water mark is eligible; advance the window and mark it received.
- A sequence within the current 64-entry window is eligible only if its bit is not already set.
- A duplicate or a sequence older than the window is rejected.
- An unauthenticated frame MUST NOT advance, shrink or otherwise mutate replay state.
- The replay check occurs only after successful CRC and AEAD verification.
- The gateway MUST persist replay-window changes atomically with the accepted telemetry record. If the storage transaction fails, the frame is not accepted.
- On gateway restart, the durable replay state MUST be restored before accepting frames. Missing, corrupt or rolled-back replay state fails closed; it must not reset to accept-all.
- The sender's sequence persists across reboot for the active key epoch. If that cannot be guaranteed, the sender must establish a new key/epoch before transmitting. Sequence wrap is forbidden.
- monotonic_timestamp_us is not used to accept, reject or order replay state; clock reset or rollback does not weaken replay protection.

The 64-frame window is a bounded software interoperability choice, not a measured channel-reordering guarantee. Link-specific loss, retry and latency policy remain separate. RFC 4303 §3.4.3 and Appendix A provide the sequence-window precedent; this ADR defines the project's own 64-entry policy.

## 8. Processing order and fail-closed behavior

The receiver processes each complete frame in this order:

1. Check minimum/maximum length and exact total-length equation without unbounded allocation.
2. Validate fixed version/profile/reserved fields and payload_length bounds.
3. Verify CRC-32C over the exact coverage in §5.
4. Resolve the configured key for the device/key_epoch and verify AEAD using the exact header as AAD.
5. Parse and validate the deterministic-CBOR envelope and message_type.
6. Check replay-window eligibility.
7. Atomically persist the accepted message and replay-state update.

Any failure yields no accepted sample/event, no partial payload delivery, no healthy measurement, no alert clearing, no replay-state advance and no durable telemetry commit. A transport/parser/authentication fault remains observable as a fault or stale state; it must never be represented as healthy data. External diagnostics use bounded reason codes and must not expose key material, tag-comparison details, raw health payloads or worker identity.

Acknowledgements, retries, quarantine, rate limiting, optical resynchronization, FEC and transport-specific error recovery are not defined by this application protocol and must be specified by the relevant link/gateway task.

## 9. Conformance vectors and implementation contract

Issue #69 must implement the Rust and Python codec against this ADR and include:

- RFC 8439 AEAD known-answer vectors, including header AAD and the full 16-byte tag.
- CRC-32C `123456789 -> 0xE3069283` and independently generated complete-frame vectors.
- At least one complete v1.0 frame vector with exact header bytes, CBOR plaintext, ciphertext, tag and CRC, generated independently of both codec implementations.
- Rust/Python byte-for-byte encoder parity and identical decoder outcomes.
- Every header boundary, minimum/maximum payload, 512-byte maximum, max+1, truncation, appended bytes, non-zero reserved bits and unsupported profile/version.
- CBOR duplicate keys, indefinite lengths, non-preferred encodings, unknown critical/optional fields, unknown message types and trailing items.
- CRC corruption across header, ciphertext and tag; malformed/truncated CRC.
- AEAD altered-header/payload/tag, wrong key, unknown/revoked key and no-key cases.
- Replay duplicate, stale, in-window reorder, beyond-window reorder, sequence rollback, epoch change and overflow cases.
- No panic, unbounded allocation, partial delivery or state mutation on rejected frames.

Codec tests may use deterministic synthetic keys and fixtures only. They do not prove physical link performance, hardware crypto timing, secure key storage, provisioning security, physiological accuracy, clinical validity, worker safety or scientific validation.

## 10. Explicitly deferred decisions

The following are deliberately outside this M2 application-wire contract and must remain separate:

- Physical MCU/package/board and cryptographic acceleration selection (#67).
- Physical transceiver, byte-stream framing, optical modulation, FEC, range, sunlight/EMI behavior and measured packet limits (#79, #185, #196).
- Secure-element choice, manufacturing enrollment station, field provisioning ceremony and physical key extraction resistance.
- Gateway storage implementation and crash testing (M3 gateway work); this ADR fixes the required atomic replay/telemetry semantics.
- Worker identity mapping, retention, access and deletion policy (M3 privacy work).
- Any physical, physiological, medical, clinical, safety, regulatory or scientific claim.

These are not reasons to leave the application frame's byte layout, CRC, AEAD, nonce and replay semantics ambiguous. Implementations must preserve the boundaries above and must not invent hardware or deployment evidence.

## 11. Decision and downstream readiness

**Decision:** adopt the v1.0 application frame and security profile in §§3–8 as the normative software codec contract. The previous draft-only CDDL placeholders are superseded by the payload envelope in `proto/protocol.cddl`.

**Implementation authorization:** Issue #69 may implement the software codec, parser, synthetic vectors and Rust/Python parity on this contract. Device provisioning, hardware key storage, physical transport integration and production deployment remain separately gated.

**Milestone prerequisite:** M2-ENTRY is accepted by the canonical M1/M2 gate workflow (Run #46882831102). This ADR neither bypasses nor expands any later milestone gate.

## 12. Official references (accessed 2026-12-02)

1. IETF, **RFC 8949**, *Concise Binary Object Representation (CBOR)*, December 2020, §4.2.1 Core Deterministic Encoding Requirements. https://www.rfc-editor.org/rfc/rfc8949.html
2. IETF, **RFC 8439**, *ChaCha20 and Poly1305 for IETF Protocols*, June 2018, §§2.6 and 2.8 (nonce uniqueness, 256-bit key, 96-bit nonce, AEAD and 128-bit tag). https://www.rfc-editor.org/rfc/rfc8439.html
3. IETF, **RFC 3720**, *Internet Small Computer Systems Interface (iSCSI)*, April 2004, Appendix B (CRC-32C polynomial and calculation procedure). https://www.rfc-editor.org/rfc/rfc3720.html
4. IETF, **RFC 4303**, *IP Encapsulating Security Payload (ESP)*, December 2005, §3.4.3 and Appendix A (sequence-based anti-replay window precedent). https://www.rfc-editor.org/rfc/rfc4303.html
5. IETF, **RFC 8610**, *Concise Data Definition Language (CDDL)*, June 2019; updated by RFC 9682. https://www.rfc-editor.org/rfc/rfc8610.html
6. NIST, **SP 800-57 Part 1 Rev. 5**, *Recommendation for Key Management: Part 1 – General*, May 2020 (general key lifecycle guidance; not a device provisioning design). https://csrc.nist.gov/pubs/sp/800/57/pt1/r5/final

## 13. Change control

Any change to header widths/offsets, byte order, maximum frame/payload, CRC tuple/coverage, security profile, AEAD key/nonce/tag construction, replay window or version compatibility is a protocol-breaking decision. It requires a new ADR revision, new independent golden vectors and an explicit compatibility assessment before implementation. No implementation may infer defaults from the superseded draft CDDL.


## 14. Codec implementation binding (Issue #69)

- Rust AEAD implementation: RustCrypto `chacha20poly1305 = 0.10.1`, exact-version pinned in `crates/helmet-proto/Cargo.toml` and `Cargo.lock`. It is built with default features disabled for the `no_std` protocol crate; no OS RNG or implicit key generation is enabled.
- The crate documentation records one NCC Group security audit with no significant findings. That audit is historical and is not represented as a separate audit of the exact 0.10.1 release or of this product integration. The portable Poly1305 implementation is only constant-time on processors with constant-time multiplication; target-specific timing suitability remains UNVERIFIED until checked for the actual silicon/compiler build.
- RustCrypto 0.11.0 was not selected because its release notes raise the minimum Rust version to 1.85, while this repository's pinned toolchain is 1.83.0. The 0.10.1 dependency graph is committed and locked; upgrades require a reviewed toolchain/dependency change.
- CRC-32C is implemented locally using the reflected Castagnoli polynomial and is verified against the standard `123456789` check value. No extra CRC dependency is introduced.
- The Python batch API calls the same Rust `helmet-proto` implementation through the existing `helmet-py` process bridge. It does not contain a second Python cryptographic implementation. This is an offline/batch integration boundary, not a per-sample real-time firmware path.
- The codec accepts keys supplied by its caller. It does not generate, provision, persist, rotate, or retrieve production keys. Key custody, device enrollment, secure-element selection, and operational rotation remain separate decisions.
- The software golden vector proves deterministic interoperability for the specified inputs only. It does not establish hardware constant-time behavior, key custody, production readiness, physical-link performance, or medical/safety validity.

Sources:
- https://docs.rs/crate/chacha20poly1305/0.10.1
- https://docs.rs/chacha20poly1305/latest/chacha20poly1305/
- https://github.com/RustCrypto/AEADs/blob/master/chacha20poly1305/CHANGELOG.md
- https://pentestreports.com/files/reports/nccgroup/NCC_Group_MobileCoin_RustCrypto_AESGCM_ChaCha20Poly1305_Implementation_Review_2020-02-12_v1.0.pdf
