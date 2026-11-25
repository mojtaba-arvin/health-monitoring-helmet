# Protocol workspace

No wire format is normative yet. Do not add codecs, CRC parameters, authentication fields, or golden vectors until a protocol ADR records the exact byte-level contract, versioning rules, malformed-frame behaviour, and executable golden vectors.

Routine framing and codec implementation is agent-owned. Cryptographic design, device identity, authentication policy, and key lifecycle remain sensitive owner decisions in ChatGPT. No independent peer review is used. Rust/Python parity, fuzzing, replay, corruption, and malformed-frame tests remain mandatory before a protocol implementation is accepted.
