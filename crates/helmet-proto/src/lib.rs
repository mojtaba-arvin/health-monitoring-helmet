#![no_std]
//! Protocol placeholder. Wire format, CRC, authentication, and vectors require
//! a reviewed protocol ADR before implementation.

/// Explicit protocol major version.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ProtocolVersion {
    /// Incompatible wire changes require a new major version.
    pub major: u8,
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn major_version_is_explicit() {
        assert_eq!(ProtocolVersion { major: 1 }.major, 1);
    }
}
