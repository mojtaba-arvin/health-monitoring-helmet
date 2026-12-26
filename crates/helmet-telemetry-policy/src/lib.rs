#![cfg_attr(not(test), no_std)]
#![forbid(unsafe_code)]
#![deny(missing_docs)]

//! Deterministic, profile-bound adaptive telemetry reporting policy.
//!
//! The caller supplies every reporting interval from a validated profile/resource
//! budget. This crate deliberately has no default rates, clock, I/O, storage, or
//! physiological thresholds. It computes a bounded decision and exposes queue
//! semantics; queue persistence and authorization verification remain caller duties.

/// Version of the policy contract returned in every decision.
pub const POLICY_VERSION: u16 = 1;
/// Number of periodic telemetry channels required by this policy.
pub const CHANNEL_COUNT: usize = 5;

/// Periodic telemetry channel governed by a profile-supplied schedule.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum TelemetryChannel {
    /// Heart-rate summaries.
    HeartRate,
    /// Oxygen-saturation summaries.
    Spo2,
    /// Inertial measurement unit summaries.
    Imu,
    /// GNSS location summaries.
    Gnss,
    /// Battery and power summaries.
    Battery,
}

impl TelemetryChannel {
    const fn index(self) -> usize {
        match self {
            Self::HeartRate => 0,
            Self::Spo2 => 1,
            Self::Imu => 2,
            Self::Gnss => 3,
            Self::Battery => 4,
        }
    }
}

/// Event-engine alert state used to select a configured reporting interval.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AlertLevel {
    /// No active escalation.
    Normal,
    /// An elevated event requires the configured elevated schedule.
    Elevated,
    /// A critical event requires the configured critical schedule.
    Critical,
}

/// Immutable identity of the profile from which policy values were derived.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ProfileBinding<'a> {
    /// Stable, lowercase profile identifier.
    pub profile_id: &'a str,
    /// Positive, monotonically increasing profile revision.
    pub revision: u32,
    /// SHA-256 digest of the canonical profile payload.
    pub sha256: &'a str,
}

impl ProfileBinding<'_> {
    /// Rejects missing or malformed profile identity and digest fields.
    pub fn validate(&self) -> Result<(), PolicyError> {
        if !valid_identifier(self.profile_id)
            || self.revision == 0
            || self.sha256.len() != 64
            || !self.sha256.bytes().all(|byte| byte.is_ascii_hexdigit())
        {
            return Err(PolicyError::InvalidProfileBinding);
        }
        Ok(())
    }
}

/// Profile-derived interval schedule for one periodic telemetry channel.
///
/// Intervals are milliseconds. They are configuration inputs, not clinical
/// thresholds. Faster escalation intervals must be no slower than normal, and
/// backpressure must not make a normal interval faster.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ChannelRate {
    /// Channel governed by this schedule.
    pub channel: TelemetryChannel,
    /// Fastest permitted interval.
    pub min_interval_ms: u32,
    /// Interval selected for a critical event.
    pub critical_interval_ms: u32,
    /// Interval selected for an elevated event.
    pub elevated_interval_ms: u32,
    /// Normal operating interval.
    pub normal_interval_ms: u32,
    /// Slower interval selected for noncritical backpressure.
    pub backpressure_interval_ms: u32,
    /// Slowest permitted interval.
    pub max_interval_ms: u32,
}

impl ChannelRate {
    fn validate(&self) -> Result<(), PolicyError> {
        if self.min_interval_ms == 0
            || self.max_interval_ms == 0
            || self.min_interval_ms > self.critical_interval_ms
            || self.critical_interval_ms > self.elevated_interval_ms
            || self.elevated_interval_ms > self.normal_interval_ms
            || self.normal_interval_ms > self.backpressure_interval_ms
            || self.backpressure_interval_ms > self.max_interval_ms
        {
            return Err(PolicyError::InvalidRateBounds);
        }
        Ok(())
    }
}

/// Explicit raw-PPG access policy.
///
/// An empty scope list with a zero duration disables raw PPG. Scopes are
/// supplied by the caller's access-control policy; this crate invents no roles.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RawPpgPolicy<'a> {
    /// Access scopes permitted to request a bounded raw-PPG session.
    pub allowed_scopes: &'a [&'a str],
    /// Maximum duration of one explicitly requested session, in milliseconds.
    pub max_duration_ms: u32,
}

impl RawPpgPolicy<'_> {
    fn validate(&self) -> Result<(), PolicyError> {
        if self.allowed_scopes.is_empty() != (self.max_duration_ms == 0) {
            return Err(PolicyError::InvalidRawPpgPolicy);
        }
        for (index, scope) in self.allowed_scopes.iter().enumerate() {
            if !valid_identifier(*scope) || self.allowed_scopes[..index].contains(scope) {
                return Err(PolicyError::InvalidRawPpgPolicy);
            }
        }
        Ok(())
    }
}

/// Complete versioned policy for one profile revision.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TelemetryPolicy<'a> {
    /// Version of the policy contract; must equal POLICY_VERSION.
    pub version: u16,
    /// Exact profile identity to which the rates are bound.
    pub profile: ProfileBinding<'a>,
    /// One configured schedule for each periodic telemetry channel.
    pub channels: &'a [ChannelRate],
    /// Reserved capacity for the P0 queue lane; must be nonzero.
    pub p0_reserved_slots: u16,
    /// On-demand raw-PPG authorization policy.
    pub raw_ppg: RawPpgPolicy<'a>,
}

/// A previously authenticated access assertion for a raw-PPG request.
///
/// The caller must authenticate the principal, verify consent/authorization,
/// and audit the request before constructing this value. This crate only checks
/// the configured scope and expiry; it does not verify tokens or identities.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RawPpgAuthorization<'a> {
    /// Access scope asserted by the caller's authorization layer.
    pub access_scope: &'a str,
    /// Exclusive expiry time in the caller's monotonic millisecond clock.
    pub expires_at_ms: u64,
}

/// Explicit on-demand request for raw PPG.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RawPpgRequest<'a> {
    /// Must be true for raw PPG to be considered.
    pub explicit_request: bool,
    /// Verified authorization assertion, if one was supplied.
    pub authorization: Option<RawPpgAuthorization<'a>>,
    /// Current monotonic time in milliseconds, supplied by the caller.
    pub now_ms: u64,
}

/// Input from the event engine and bounded queue controller.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PolicyInput<'a> {
    /// Profile identity requested by the caller; must exactly match the policy.
    pub profile: ProfileBinding<'a>,
    /// Current event-engine escalation state.
    pub alert_level: AlertLevel,
    /// Indicates noncritical queue pressure.
    pub noncritical_backpressure: bool,
    /// Optional explicit raw-PPG request and authorization assertion.
    pub raw_ppg: RawPpgRequest<'a>,
}

/// Reason why an explicit raw-PPG request was denied.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RawPpgDenial {
    /// No verified authorization assertion was supplied.
    MissingAuthorization,
    /// The supplied scope is malformed.
    InvalidScope,
    /// The scope is not present in the profile policy allowlist.
    ScopeNotAllowed,
    /// The authorization assertion has expired.
    ExpiredAuthorization,
    /// Raw PPG is disabled by the profile policy.
    PolicyDisabled,
}

/// Result of evaluating an on-demand raw-PPG request.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RawPpgDecision {
    /// No explicit request was made; periodic raw PPG remains disabled.
    NotRequested,
    /// The explicit request was denied.
    Denied(RawPpgDenial),
    /// The explicit request is allowed for this bounded duration.
    Granted {
        /// Maximum permitted session duration in milliseconds.
        max_duration_ms: u32,
    },
}

/// Selected interval for one periodic channel.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ChannelDecision {
    /// Channel governed by this decision.
    pub channel: TelemetryChannel,
    /// Selected reporting interval in milliseconds.
    pub interval_ms: u32,
}

/// P0 event delivery guarantee.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum P0DeliveryPolicy {
    /// P0 delivery is immediate and cannot be suppressed by noncritical policy.
    ImmediateNeverDrop,
}

/// Overflow behavior for the reserved P0 queue lane.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum P0OverflowPolicy {
    /// P0 events must never be silently discarded.
    NeverDrop,
}

/// Overflow behavior for noncritical telemetry.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum NonCriticalOverflowPolicy {
    /// Replace/coalesce superseded noncritical samples rather than growing unbounded.
    CoalesceLatest,
}

/// Explicit queue and backpressure semantics returned with every decision.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct QueuePolicy {
    /// Overflow behavior for P0 events.
    pub p0_overflow: P0OverflowPolicy,
    /// Capacity reserved exclusively for P0 events.
    pub p0_reserved_slots: u16,
    /// Overflow behavior for noncritical telemetry.
    pub noncritical_overflow: NonCriticalOverflowPolicy,
    /// True only when normal noncritical rates were reduced for backpressure.
    pub noncritical_rate_reduced: bool,
}

/// Complete deterministic result for one policy evaluation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PolicyDecision<'a> {
    /// Policy contract version used for this decision.
    pub policy_version: u16,
    /// Exact profile identity used for this decision.
    pub profile: ProfileBinding<'a>,
    /// Selected intervals indexed by TelemetryChannel.
    ///
    /// All five entries are populated after successful validation.
    pub channels: [Option<ChannelDecision>; CHANNEL_COUNT],
    /// P0 delivery guarantee, independent of noncritical rate reduction.
    pub p0_delivery: P0DeliveryPolicy,
    /// Explicit overflow and backpressure behavior.
    pub queue: QueuePolicy,
    /// On-demand raw-PPG decision; no raw samples are held or logged here.
    pub raw_ppg: RawPpgDecision,
}

impl PolicyDecision<'_> {
    /// Returns the selected interval for a channel, or None if it is unset.
    pub fn interval_ms(&self, channel: TelemetryChannel) -> Option<u32> {
        self.channels[channel.index()].map(|decision| decision.interval_ms)
    }
}

/// Validation or evaluation failure. Unknown policy inputs fail closed.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PolicyError {
    /// The configured policy version is not supported by this crate.
    UnsupportedPolicyVersion,
    /// A profile identifier, revision, or digest is missing or malformed.
    InvalidProfileBinding,
    /// The request profile does not exactly match the policy profile.
    ProfileMismatch,
    /// More than the required number of channel schedules was supplied.
    InvalidChannelCount,
    /// One or more required periodic channel schedules are missing.
    MissingChannelConfig,
    /// A channel schedule appears more than once.
    DuplicateChannel,
    /// A channel interval is zero, out of bounds, or incorrectly ordered.
    InvalidRateBounds,
    /// Raw-PPG scopes and duration are inconsistent or malformed.
    InvalidRawPpgPolicy,
    /// No queue capacity was reserved for P0 events.
    InvalidP0Reservation,
}

/// Validates policy version, profile binding, channel coverage, and raw-PPG policy.
pub fn validate_policy(policy: &TelemetryPolicy<'_>) -> Result<(), PolicyError> {
    if policy.version != POLICY_VERSION {
        return Err(PolicyError::UnsupportedPolicyVersion);
    }
    policy.profile.validate()?;
    if policy.p0_reserved_slots == 0 {
        return Err(PolicyError::InvalidP0Reservation);
    }
    if policy.channels.len() < CHANNEL_COUNT {
        return Err(PolicyError::MissingChannelConfig);
    }
    if policy.channels.len() > CHANNEL_COUNT {
        return Err(PolicyError::InvalidChannelCount);
    }

    let mut seen = [false; CHANNEL_COUNT];
    for rate in policy.channels {
        rate.validate()?;
        let index = rate.channel.index();
        if seen[index] {
            return Err(PolicyError::DuplicateChannel);
        }
        seen[index] = true;
    }
    if seen.iter().any(|present| !present) {
        return Err(PolicyError::MissingChannelConfig);
    }
    policy.raw_ppg.validate()
}

/// Computes bounded reporting intervals and explicit queue semantics.
///
/// Alert escalation takes precedence over noncritical backpressure. P0 delivery
/// is always immediate and never dropped, regardless of the selected intervals.
pub fn evaluate<'a>(
    policy: &TelemetryPolicy<'a>,
    input: &PolicyInput<'a>,
) -> Result<PolicyDecision<'a>, PolicyError> {
    validate_policy(policy)?;
    input.profile.validate()?;
    if input.profile != policy.profile {
        return Err(PolicyError::ProfileMismatch);
    }

    let mut channels = [None; CHANNEL_COUNT];
    for rate in policy.channels {
        let interval_ms = match (input.alert_level, input.noncritical_backpressure) {
            (AlertLevel::Critical, _) => rate.critical_interval_ms,
            (AlertLevel::Elevated, _) => rate.elevated_interval_ms,
            (AlertLevel::Normal, true) => rate.backpressure_interval_ms,
            (AlertLevel::Normal, false) => rate.normal_interval_ms,
        };
        channels[rate.channel.index()] = Some(ChannelDecision {
            channel: rate.channel,
            interval_ms,
        });
    }

    if channels.iter().any(Option::is_none) {
        return Err(PolicyError::MissingChannelConfig);
    }

    let raw_ppg = decide_raw_ppg(policy.raw_ppg, input.raw_ppg);
    Ok(PolicyDecision {
        policy_version: policy.version,
        profile: policy.profile,
        channels,
        p0_delivery: P0DeliveryPolicy::ImmediateNeverDrop,
        queue: QueuePolicy {
            p0_overflow: P0OverflowPolicy::NeverDrop,
            p0_reserved_slots: policy.p0_reserved_slots,
            noncritical_overflow: NonCriticalOverflowPolicy::CoalesceLatest,
            noncritical_rate_reduced: input.noncritical_backpressure
                && input.alert_level == AlertLevel::Normal,
        },
        raw_ppg,
    })
}

fn decide_raw_ppg(policy: RawPpgPolicy<'_>, request: RawPpgRequest<'_>) -> RawPpgDecision {
    if !request.explicit_request {
        return RawPpgDecision::NotRequested;
    }
    let Some(authorization) = request.authorization else {
        return RawPpgDecision::Denied(RawPpgDenial::MissingAuthorization);
    };
    if !valid_identifier(authorization.access_scope) {
        return RawPpgDecision::Denied(RawPpgDenial::InvalidScope);
    }
    if authorization.expires_at_ms <= request.now_ms {
        return RawPpgDecision::Denied(RawPpgDenial::ExpiredAuthorization);
    }
    if policy.allowed_scopes.is_empty() || policy.max_duration_ms == 0 {
        return RawPpgDecision::Denied(RawPpgDenial::PolicyDisabled);
    }
    if !policy
        .allowed_scopes
        .iter()
        .any(|scope| *scope == authorization.access_scope)
    {
        return RawPpgDecision::Denied(RawPpgDenial::ScopeNotAllowed);
    }
    RawPpgDecision::Granted {
        max_duration_ms: policy.max_duration_ms,
    }
}

fn valid_identifier(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 64
        && value.bytes().all(|byte| {
            byte.is_ascii_lowercase()
                || byte.is_ascii_digit()
                || matches!(byte, b'-' | b'_' | b'.')
        })
}

#[cfg(test)]
mod tests {
    use super::*;

    const PROFILE_SHA: &str =
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const PROFILE: ProfileBinding<'static> = ProfileBinding {
        profile_id: "industrial-default",
        revision: 7,
        sha256: PROFILE_SHA,
    };
    const CHANNELS: [ChannelRate; CHANNEL_COUNT] = [
        ChannelRate {
            channel: TelemetryChannel::HeartRate,
            min_interval_ms: 100,
            critical_interval_ms: 250,
            elevated_interval_ms: 500,
            normal_interval_ms: 1_000,
            backpressure_interval_ms: 2_000,
            max_interval_ms: 5_000,
        },
        ChannelRate {
            channel: TelemetryChannel::Spo2,
            min_interval_ms: 200,
            critical_interval_ms: 500,
            elevated_interval_ms: 1_000,
            normal_interval_ms: 2_000,
            backpressure_interval_ms: 4_000,
            max_interval_ms: 8_000,
        },
        ChannelRate {
            channel: TelemetryChannel::Imu,
            min_interval_ms: 20,
            critical_interval_ms: 100,
            elevated_interval_ms: 250,
            normal_interval_ms: 500,
            backpressure_interval_ms: 1_000,
            max_interval_ms: 2_000,
        },
        ChannelRate {
            channel: TelemetryChannel::Gnss,
            min_interval_ms: 500,
            critical_interval_ms: 1_000,
            elevated_interval_ms: 2_000,
            normal_interval_ms: 4_000,
            backpressure_interval_ms: 8_000,
            max_interval_ms: 16_000,
        },
        ChannelRate {
            channel: TelemetryChannel::Battery,
            min_interval_ms: 1_000,
            critical_interval_ms: 2_000,
            elevated_interval_ms: 4_000,
            normal_interval_ms: 8_000,
            backpressure_interval_ms: 16_000,
            max_interval_ms: 32_000,
        },
    ];
    const ALLOWED_SCOPES: [&str; 2] = ["clinical-review", "device-diagnostics"];
    const POLICY: TelemetryPolicy<'static> = TelemetryPolicy {
        version: POLICY_VERSION,
        profile: PROFILE,
        channels: &CHANNELS,
        p0_reserved_slots: 2,
        raw_ppg: RawPpgPolicy {
            allowed_scopes: &ALLOWED_SCOPES,
            max_duration_ms: 30_000,
        },
    };

    fn input(alert_level: AlertLevel, backpressure: bool) -> PolicyInput<'static> {
        PolicyInput {
            profile: PROFILE,
            alert_level,
            noncritical_backpressure: backpressure,
            raw_ppg: RawPpgRequest {
                explicit_request: false,
                authorization: None,
                now_ms: 10_000,
            },
        }
    }

    #[test]
    fn test_adaptive_rate_policy_is_versioned_and_profile_bound() {
        let decision = evaluate(&POLICY, &input(AlertLevel::Normal, false)).unwrap();
        assert_eq!(decision.policy_version, POLICY_VERSION);
        assert_eq!(decision.profile, PROFILE);

        let other_profile = ProfileBinding {
            profile_id: "other-profile",
            ..PROFILE
        };
        let mismatched = PolicyInput {
            profile: other_profile,
            ..input(AlertLevel::Normal, false)
        };
        assert_eq!(
            evaluate(&POLICY, &mismatched),
            Err(PolicyError::ProfileMismatch)
        );
    }

    #[test]
    fn test_alert_state_changes_configured_reporting_policy_deterministically() {
        let normal = evaluate(&POLICY, &input(AlertLevel::Normal, false)).unwrap();
        let elevated = evaluate(&POLICY, &input(AlertLevel::Elevated, false)).unwrap();
        let critical = evaluate(&POLICY, &input(AlertLevel::Critical, false)).unwrap();
        let critical_again = evaluate(&POLICY, &input(AlertLevel::Critical, false)).unwrap();

        assert_eq!(normal.interval_ms(TelemetryChannel::HeartRate), Some(1_000));
        assert_eq!(elevated.interval_ms(TelemetryChannel::HeartRate), Some(500));
        assert_eq!(critical.interval_ms(TelemetryChannel::HeartRate), Some(250));
        assert_eq!(critical, critical_again);
    }

    #[test]
    fn test_noncritical_rate_reduction_never_suppresses_p0_delivery() {
        let decision = evaluate(&POLICY, &input(AlertLevel::Normal, true)).unwrap();

        assert_eq!(decision.p0_delivery, P0DeliveryPolicy::ImmediateNeverDrop);
        assert_eq!(decision.queue.p0_overflow, P0OverflowPolicy::NeverDrop);
        assert_eq!(decision.queue.p0_reserved_slots, 2);
        assert_eq!(
            decision.queue.noncritical_overflow,
            NonCriticalOverflowPolicy::CoalesceLatest
        );
        assert!(decision.queue.noncritical_rate_reduced);
        assert_eq!(decision.interval_ms(TelemetryChannel::Gnss), Some(8_000));
    }

    #[test]
    fn test_raw_ppg_is_on_demand_and_access_scoped() {
        let not_requested = RawPpgRequest {
            explicit_request: false,
            authorization: Some(RawPpgAuthorization {
                access_scope: "clinical-review",
                expires_at_ms: 20_000,
            }),
            now_ms: 10_000,
        };
        assert_eq!(
            decide_raw_ppg(POLICY.raw_ppg, not_requested),
            RawPpgDecision::NotRequested
        );

        let missing = RawPpgRequest {
            explicit_request: true,
            authorization: None,
            now_ms: 10_000,
        };
        assert_eq!(
            decide_raw_ppg(POLICY.raw_ppg, missing),
            RawPpgDecision::Denied(RawPpgDenial::MissingAuthorization)
        );

        let denied_scope = RawPpgRequest {
            explicit_request: true,
            authorization: Some(RawPpgAuthorization {
                access_scope: "unapproved-scope",
                expires_at_ms: 20_000,
            }),
            now_ms: 10_000,
        };
        assert_eq!(
            decide_raw_ppg(POLICY.raw_ppg, denied_scope),
            RawPpgDecision::Denied(RawPpgDenial::ScopeNotAllowed)
        );

        let expired = RawPpgRequest {
            explicit_request: true,
            authorization: Some(RawPpgAuthorization {
                access_scope: "clinical-review",
                expires_at_ms: 10_000,
            }),
            now_ms: 10_000,
        };
        assert_eq!(
            decide_raw_ppg(POLICY.raw_ppg, expired),
            RawPpgDecision::Denied(RawPpgDenial::ExpiredAuthorization)
        );

        let granted = RawPpgRequest {
            explicit_request: true,
            authorization: Some(RawPpgAuthorization {
                access_scope: "clinical-review",
                expires_at_ms: 20_000,
            }),
            now_ms: 10_000,
        };
        assert_eq!(
            decide_raw_ppg(POLICY.raw_ppg, granted),
            RawPpgDecision::Granted {
                max_duration_ms: 30_000
            }
        );
    }

    #[test]
    fn test_policy_unknowns_are_rejected_or_left_unset() {
        let missing_channels = TelemetryPolicy {
            channels: &CHANNELS[..4],
            ..POLICY
        };
        assert_eq!(
            validate_policy(&missing_channels),
            Err(PolicyError::MissingChannelConfig)
        );

        let mut duplicate_channels = CHANNELS;
        duplicate_channels[4] = CHANNELS[0];
        let duplicate = TelemetryPolicy {
            channels: &duplicate_channels,
            ..POLICY
        };
        assert_eq!(
            validate_policy(&duplicate),
            Err(PolicyError::DuplicateChannel)
        );

        let unsupported = TelemetryPolicy {
            version: POLICY_VERSION + 1,
            ..POLICY
        };
        assert_eq!(
            validate_policy(&unsupported),
            Err(PolicyError::UnsupportedPolicyVersion)
        );

        let invalid_profile = ProfileBinding {
            sha256: "not-a-sha256",
            ..PROFILE
        };
        let invalid_binding = TelemetryPolicy {
            profile: invalid_profile,
            ..POLICY
        };
        assert_eq!(
            validate_policy(&invalid_binding),
            Err(PolicyError::InvalidProfileBinding)
        );

        let mut invalid_rates = CHANNELS;
        invalid_rates[0].min_interval_ms = 0;
        let invalid_rate_policy = TelemetryPolicy {
            channels: &invalid_rates,
            ..POLICY
        };
        assert_eq!(
            validate_policy(&invalid_rate_policy),
            Err(PolicyError::InvalidRateBounds)
        );

        let no_p0_reservation = TelemetryPolicy {
            p0_reserved_slots: 0,
            ..POLICY
        };
        assert_eq!(
            validate_policy(&no_p0_reservation),
            Err(PolicyError::InvalidP0Reservation)
        );
    }
}
