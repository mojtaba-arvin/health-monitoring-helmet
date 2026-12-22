//! Stable, versioned error taxonomy for cross-component contracts.
//!
//! This module deliberately stores only stable codes and safe presentation
//! metadata. Raw driver, network, storage, credential, and exception details
//! must remain in protected local diagnostics and never enter this envelope.

/// Current wire-schema revision for error envelopes.
pub const ERROR_ENVELOPE_SCHEMA_VERSION: u16 = 1;

/// Stable error class used for routing and recovery policy.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ErrorClass {
    /// Sensor acquisition, integrity, calibration, or device-state failures.
    Sensor,
    /// Network connectivity, transport, or remote-service failures.
    Network,
    /// Schema, encoding, validation, or unsupported-input failures.
    Validation,
    /// Authentication, authorization, or scope failures.
    Authorization,
    /// Durable storage, queue, or persistence failures.
    Storage,
    /// Unexpected internal failures without safe public detail.
    Internal,
    /// Unrecognized future or legacy error class.
    Unknown,
}

impl ErrorClass {
    /// Stable lowercase class identifier for wire serialization.
    pub const fn stable_name(self) -> &'static str {
        match self {
            Self::Sensor => "sensor",
            Self::Network => "network",
            Self::Validation => "validation",
            Self::Authorization => "authorization",
            Self::Storage => "storage",
            Self::Internal => "internal",
            Self::Unknown => "unknown",
        }
    }
}

/// Version-one stable error codes. Existing values must never be repurposed.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ErrorCode {
    /// A required sensor is not available.
    SensorUnavailable,
    /// Sensor data exceeded the permitted freshness window.
    SensorStale,
    /// Sensor data failed integrity or validity checks.
    SensorInvalid,
    /// No eligible network transport is available.
    NetworkUnavailable,
    /// A network operation exceeded its configured deadline.
    NetworkTimeout,
    /// A request or message did not match its declared schema.
    SchemaInvalid,
    /// The authenticated principal lacks the required scope.
    AuthorizationDenied,
    /// A durable storage operation could not be completed.
    StorageUnavailable,
    /// An unexpected internal operation failed.
    InternalFailure,
    /// An unrecognized code was received; consumers must fail safely.
    Unknown,
}

impl ErrorCode {
    /// Stable wire identifier. Do not change an identifier after publication.
    pub const fn stable_code(self) -> &'static str {
        match self {
            Self::SensorUnavailable => "sensor.unavailable",
            Self::SensorStale => "sensor.stale",
            Self::SensorInvalid => "sensor.invalid",
            Self::NetworkUnavailable => "network.unavailable",
            Self::NetworkTimeout => "network.timeout",
            Self::SchemaInvalid => "validation.schema_invalid",
            Self::AuthorizationDenied => "authorization.denied",
            Self::StorageUnavailable => "storage.unavailable",
            Self::InternalFailure => "internal.failure",
            Self::Unknown => "unknown.unrecognized",
        }
    }

    /// Map an incoming wire identifier to a known code or the safe fallback.
    ///
    /// Unknown values are intentionally not copied into client-facing output.
    pub fn from_stable_code(value: &str) -> Self {
        match value {
            "sensor.unavailable" => Self::SensorUnavailable,
            "sensor.stale" => Self::SensorStale,
            "sensor.invalid" => Self::SensorInvalid,
            "network.unavailable" => Self::NetworkUnavailable,
            "network.timeout" => Self::NetworkTimeout,
            "validation.schema_invalid" => Self::SchemaInvalid,
            "authorization.denied" => Self::AuthorizationDenied,
            "storage.unavailable" => Self::StorageUnavailable,
            "internal.failure" => Self::InternalFailure,
            _ => Self::Unknown,
        }
    }

    /// Safe class, message, recovery hint, and retry policy for this code.
    pub const fn descriptor(self) -> ErrorDescriptor {
        match self {
            Self::SensorUnavailable => ErrorDescriptor::new(
                ErrorClass::Sensor,
                "A required sensor is unavailable.",
                "Check the sensor connection and device status before retrying.",
                true,
            ),
            Self::SensorStale => ErrorDescriptor::new(
                ErrorClass::Sensor,
                "Recent sensor data is not available.",
                "Wait for a fresh sample; do not treat stale data as current.",
                true,
            ),
            Self::SensorInvalid => ErrorDescriptor::new(
                ErrorClass::Sensor,
                "Sensor data could not be validated.",
                "Check sensor health and calibration, then collect a new sample.",
                false,
            ),
            Self::NetworkUnavailable => ErrorDescriptor::new(
                ErrorClass::Network,
                "No eligible network connection is available.",
                "Keep data queued locally and retry when a permitted transport is available.",
                true,
            ),
            Self::NetworkTimeout => ErrorDescriptor::new(
                ErrorClass::Network,
                "The network operation did not complete in time.",
                "Retry with the same idempotency key when the operation supports safe retries.",
                true,
            ),
            Self::SchemaInvalid => ErrorDescriptor::new(
                ErrorClass::Validation,
                "The request or data format is not supported.",
                "Check the documented schema and submit a valid request.",
                false,
            ),
            Self::AuthorizationDenied => ErrorDescriptor::new(
                ErrorClass::Authorization,
                "This operation is not permitted for the current account.",
                "Sign in with an account that has the required access.",
                false,
            ),
            Self::StorageUnavailable => ErrorDescriptor::new(
                ErrorClass::Storage,
                "The operation could not be saved.",
                "Keep the source data available and retry after storage recovers.",
                true,
            ),
            Self::InternalFailure => ErrorDescriptor::new(
                ErrorClass::Internal,
                "The operation could not be completed.",
                "Retry later; if the problem continues, contact support with the correlation ID.",
                true,
            ),
            Self::Unknown => ErrorDescriptor::new(
                ErrorClass::Unknown,
                "The operation could not be completed.",
                "Retry later; if the problem continues, contact support with the correlation ID.",
                false,
            ),
        }
    }
}

/// Public, non-sensitive presentation and recovery metadata for an error code.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ErrorDescriptor {
    /// Stable error class.
    pub class: ErrorClass,
    /// Safe user-facing message; never contains raw exception detail.
    pub message: &'static str,
    /// Safe recovery guidance.
    pub recovery_hint: &'static str,
    /// Whether a retry may be appropriate after the stated recovery action.
    pub retryable: bool,
}

impl ErrorDescriptor {
    const fn new(
        class: ErrorClass,
        message: &'static str,
        recovery_hint: &'static str,
        retryable: bool,
    ) -> Self {
        Self {
            class,
            message,
            recovery_hint,
            retryable,
        }
    }
}

/// Versioned, correlation-aware error envelope for public and local contracts.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ErrorEnvelope<'a> {
    /// Schema revision, independent of the individual error code revision.
    pub schema_version: u16,
    /// Stable machine-readable error code.
    pub code: ErrorCode,
    /// Stable class used by clients for broad handling.
    pub class: ErrorClass,
    /// Opaque repository component identifier.
    pub component: &'a str,
    /// Opaque request or event correlation identifier.
    pub correlation_id: &'a str,
    /// Whether a retry is potentially safe after recovery guidance.
    pub retryable: bool,
    /// Safe user-facing message; no raw diagnostic detail is accepted.
    pub message: &'static str,
    /// Safe next-step guidance.
    pub recovery_hint: &'static str,
}

impl<'a> ErrorEnvelope<'a> {
    /// Build an envelope from a known or explicitly selected code.
    pub const fn new(code: ErrorCode, component: &'a str, correlation_id: &'a str) -> Self {
        let descriptor = code.descriptor();
        Self {
            schema_version: ERROR_ENVELOPE_SCHEMA_VERSION,
            code,
            class: descriptor.class,
            component,
            correlation_id,
            retryable: descriptor.retryable,
            message: descriptor.message,
            recovery_hint: descriptor.recovery_hint,
        }
    }

    /// Build an envelope from an untrusted wire code, mapping unknown values safely.
    pub fn from_wire_code(value: &str, component: &'a str, correlation_id: &'a str) -> Self {
        Self::new(
            ErrorCode::from_stable_code(value),
            component,
            correlation_id,
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_error_codes_are_stable_and_versioned() {
        assert_eq!(ERROR_ENVELOPE_SCHEMA_VERSION, 1);
        assert_eq!(
            ErrorCode::SensorUnavailable.stable_code(),
            "sensor.unavailable"
        );
        assert_eq!(ErrorCode::NetworkTimeout.stable_code(), "network.timeout");
        assert_eq!(
            ErrorCode::AuthorizationDenied.stable_code(),
            "authorization.denied"
        );
        assert_eq!(
            ErrorCode::from_stable_code("storage.unavailable"),
            ErrorCode::StorageUnavailable
        );
    }

    #[test]
    fn test_each_error_class_has_safe_user_message_and_recovery_hint() {
        let codes = [
            ErrorCode::SensorUnavailable,
            ErrorCode::NetworkUnavailable,
            ErrorCode::SchemaInvalid,
            ErrorCode::AuthorizationDenied,
            ErrorCode::StorageUnavailable,
            ErrorCode::InternalFailure,
            ErrorCode::Unknown,
        ];
        for code in codes {
            let descriptor = code.descriptor();
            assert!(!descriptor.message.is_empty());
            assert!(!descriptor.recovery_hint.is_empty());
        }
    }

    #[test]
    fn test_sensitive_details_are_redacted_from_client_messages() {
        let credential_like_input = ["db-password", "=", "secret-value"].concat();
        let envelope = ErrorEnvelope::from_wire_code(
            &credential_like_input,
            "gateway.storage",
            "corr-7",
        );
        assert_eq!(envelope.code, ErrorCode::Unknown);
        assert!(!envelope.message.contains("secret-value"));
        assert!(!envelope.recovery_hint.contains("secret-value"));
        assert!(!envelope.message.contains("db-password"));
    }

    #[test]
    fn test_error_envelope_preserves_component_and_correlation_provenance() {
        let component = "gateway.transport";
        let correlation_id = "req-123";
        let envelope = ErrorEnvelope::new(ErrorCode::NetworkTimeout, component, correlation_id);
        assert_eq!(envelope.component, "gateway.transport");
        assert_eq!(envelope.correlation_id, "req-123");
        assert_eq!(envelope.class, ErrorClass::Network);
    }

    #[test]
    fn test_unknown_error_codes_fail_safe_and_remain_backward_compatible() {
        let envelope =
            ErrorEnvelope::from_wire_code("future.component.new_error", "central.api", "req-456");
        assert_eq!(envelope.code, ErrorCode::Unknown);
        assert_eq!(envelope.class, ErrorClass::Unknown);
        assert_eq!(envelope.message, "The operation could not be completed.");
        assert_eq!(
            ErrorCode::from_stable_code("future.component.new_error"),
            ErrorCode::Unknown
        );
    }
}
