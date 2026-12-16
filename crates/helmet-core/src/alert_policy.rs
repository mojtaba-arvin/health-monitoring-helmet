//! Network-independent local notice policy for software candidate events.
//!
//! The policy can present a local candidate notice while connectivity is
//! offline. Remote delivery is reported separately and never gates local
//! behavior. This module has no emergency escalation, medical interpretation,
//! or default timing parameters.

use crate::fusion::{FusionEventId, FusionResult};

/// Explicit repeat and retention limits for one local candidate-notice policy.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct LocalAlertPolicyConfig {
    /// Minimum interval between repeated local candidate notices.
    pub candidate_notice_repeat_interval_us: u64,
    /// Maximum age before an unacknowledged candidate notice expires.
    pub candidate_notice_ttl_us: u64,
}

impl LocalAlertPolicyConfig {
    /// Reject unset timing limits.
    pub const fn validate(self) -> Result<(), LocalAlertPolicyError> {
        if self.candidate_notice_repeat_interval_us == 0 || self.candidate_notice_ttl_us == 0 {
            return Err(LocalAlertPolicyError::InvalidConfiguration);
        }
        Ok(())
    }
}

/// Network status is informational; it does not gate local notices.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum NetworkStatus {
    /// A remote transport is currently available.
    Online,
    /// No remote transport is currently available.
    Offline,
    /// Connectivity has not been established.
    Unknown,
}

/// One local action. No emergency or escalation action is defined.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LocalAlertAction {
    /// No local notice transition is required.
    NoChange,
    /// Present a local notice for a new motion candidate.
    PresentCandidateNotice,
    /// Repeat the local notice after its configured interval.
    RepeatCandidateNotice,
    /// Expire an unacknowledged local candidate notice.
    ExpireCandidateNotice,
}

/// Lifecycle of the local candidate notice.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LocalAlertLifecycle {
    /// No candidate notice is active.
    Idle,
    /// A candidate notice is active and unacknowledged.
    Candidate,
    /// The candidate notice was acknowledged locally.
    Acknowledged,
    /// The candidate notice was explicitly cleared locally.
    Cleared,
    /// The candidate notice expired under its configured TTL.
    Expired,
}

/// Typed local alert policy errors.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LocalAlertPolicyError {
    /// Required repeat/retention timing limits are unset.
    InvalidConfiguration,
    /// The supplied common-clock timestamp moved backwards.
    NonMonotonicTime,
}

/// One local decision plus independent remote-delivery eligibility.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct LocalAlertDecision {
    /// Local notice transition.
    pub action: LocalAlertAction,
    /// Current local notice lifecycle.
    pub lifecycle: LocalAlertLifecycle,
    /// Candidate identity, when one has been observed.
    pub event_id: Option<FusionEventId>,
    /// True when the local user interface should present/continue the notice.
    pub local_notice: bool,
    /// True only when a local notice may also be sent remotely.
    pub remote_delivery_allowed: bool,
    /// Connectivity state retained for audit.
    pub network_status: NetworkStatus,
}

/// Stateful local notice policy. Network state never suppresses local action.
pub struct LocalAlertPolicy {
    config: LocalAlertPolicyConfig,
    event_id: Option<FusionEventId>,
    lifecycle: LocalAlertLifecycle,
    started_at_us: Option<u64>,
    last_notice_at_us: Option<u64>,
}

impl LocalAlertPolicy {
    /// Construct a policy only from explicit timing limits.
    pub fn new(config: LocalAlertPolicyConfig) -> Result<Self, LocalAlertPolicyError> {
        config.validate()?;
        Ok(Self {
            config,
            event_id: None,
            lifecycle: LocalAlertLifecycle::Idle,
            started_at_us: None,
            last_notice_at_us: None,
        })
    }

    /// Apply one fusion result. Local notice behavior is identical online/offline.
    pub fn process(
        &mut self,
        fusion: &FusionResult<'_>,
        now_common_us: u64,
        network_status: NetworkStatus,
    ) -> Result<LocalAlertDecision, LocalAlertPolicyError> {
        let mut action = LocalAlertAction::NoChange;
        if self
            .last_notice_at_us
            .is_some_and(|last_notice| now_common_us < last_notice)
            || self
                .started_at_us
                .is_some_and(|started_at| now_common_us < started_at)
        {
            return Err(LocalAlertPolicyError::NonMonotonicTime);
        }

        if let Some(event) = fusion.event {
            if self.event_id != Some(event.id) {
                self.event_id = Some(event.id);
                self.lifecycle = LocalAlertLifecycle::Candidate;
                self.started_at_us = Some(now_common_us);
                self.last_notice_at_us = Some(now_common_us);
                action = LocalAlertAction::PresentCandidateNotice;
            } else if self.lifecycle == LocalAlertLifecycle::Candidate {
                let started_at = self
                    .started_at_us
                    .ok_or(LocalAlertPolicyError::NonMonotonicTime)?;
                if now_common_us - started_at >= self.config.candidate_notice_ttl_us {
                    self.lifecycle = LocalAlertLifecycle::Expired;
                    action = LocalAlertAction::ExpireCandidateNotice;
                } else {
                    let last_notice = self
                        .last_notice_at_us
                        .ok_or(LocalAlertPolicyError::NonMonotonicTime)?;
                    if now_common_us - last_notice
                        >= self.config.candidate_notice_repeat_interval_us
                    {
                        self.last_notice_at_us = Some(now_common_us);
                        action = LocalAlertAction::RepeatCandidateNotice;
                    }
                }
            }
        } else if self.lifecycle == LocalAlertLifecycle::Candidate {
            let started_at = self
                .started_at_us
                .ok_or(LocalAlertPolicyError::NonMonotonicTime)?;
            if now_common_us - started_at >= self.config.candidate_notice_ttl_us {
                self.lifecycle = LocalAlertLifecycle::Expired;
                action = LocalAlertAction::ExpireCandidateNotice;
            }
        }

        let local_notice = matches!(
            action,
            LocalAlertAction::PresentCandidateNotice | LocalAlertAction::RepeatCandidateNotice
        );
        Ok(LocalAlertDecision {
            action,
            lifecycle: self.lifecycle,
            event_id: self.event_id,
            local_notice,
            remote_delivery_allowed: local_notice && network_status == NetworkStatus::Online,
            network_status,
        })
    }

    /// Acknowledge only the exact active candidate event.
    pub fn acknowledge(&mut self, event_id: FusionEventId) -> bool {
        if self.event_id == Some(event_id) && self.lifecycle == LocalAlertLifecycle::Candidate {
            self.lifecycle = LocalAlertLifecycle::Acknowledged;
            true
        } else {
            false
        }
    }

    /// Clear only the exact active candidate event.
    pub fn clear(&mut self, event_id: FusionEventId) -> bool {
        if self.event_id == Some(event_id)
            && matches!(
                self.lifecycle,
                LocalAlertLifecycle::Candidate | LocalAlertLifecycle::Acknowledged
            )
        {
            self.lifecycle = LocalAlertLifecycle::Cleared;
            true
        } else {
            false
        }
    }

    /// Reset local state after an explicit operator/session boundary.
    pub fn reset(&mut self) {
        self.event_id = None;
        self.lifecycle = LocalAlertLifecycle::Idle;
        self.started_at_us = None;
        self.last_notice_at_us = None;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fusion::{
        FusionConfidence, FusionDisagreement, FusionEvent, FusionEventId, FusionEventKind,
        FusionResult, FusionSourceStatus, FusionState,
    };
    use crate::imu::fall_candidate::CandidateWindow;
    use crate::imu::motion::MotionProvenance;

    fn fusion_result() -> FusionResult<'static> {
        let event_id = FusionEventId {
            profile_id: 1,
            profile_revision: 1,
            driver_id: 2,
            driver_version: 1,
            configuration_id: 9,
            start_sequence: 40,
            end_sequence: 42,
            start_timestamp_us: 900_000,
            end_timestamp_us: 950_000,
        };
        let provenance = MotionProvenance {
            algorithm_version: 1,
            configuration_id: 9,
            source: crate::imu::motion::MotionSourceMetadata {
                profile_id: 1,
                profile_revision: 1,
                driver_id: 2,
                driver_version: 1,
                calibration_id: Some(3),
            },
        };
        FusionResult {
            state: FusionState::MotionCandidate,
            event: Some(FusionEvent {
                id: event_id,
                kind: FusionEventKind::MotionCandidate,
                motion_window: CandidateWindow {
                    start_sequence: 40,
                    end_sequence: 42,
                    start_timestamp_us: 900_000,
                    end_timestamp_us: 950_000,
                    sample_count: 3,
                },
                motion_provenance: provenance,
                motion_common_timestamp_us: 9_850_000,
                heart_rate: None,
                spo2: None,
                created_at_common_us: 10_000_000,
            }),
            heart_rate_status: FusionSourceStatus::Missing,
            spo2_status: FusionSourceStatus::Missing,
            motion_status: FusionSourceStatus::Fresh,
            disagreement: FusionDisagreement::MissingOrUnavailableModality,
            confidence: FusionConfidence::Unassessed,
            heart_rate_input: None,
            spo2_input: None,
            motion_input: None,
            evaluated_at_common_us: 10_000_000,
        }
    }

    fn config() -> LocalAlertPolicyConfig {
        LocalAlertPolicyConfig {
            candidate_notice_repeat_interval_us: 1_000_000,
            candidate_notice_ttl_us: 5_000_000,
        }
    }

    #[test]
    fn test_local_alert_policy_survives_network_loss() {
        let fusion = fusion_result();
        let event_id = fusion.event.unwrap().id;
        let mut offline_policy = LocalAlertPolicy::new(config()).unwrap();
        let mut online_policy = LocalAlertPolicy::new(config()).unwrap();

        let offline = offline_policy
            .process(&fusion, 10_000_000, NetworkStatus::Offline)
            .unwrap();
        let online = online_policy
            .process(&fusion, 10_000_000, NetworkStatus::Online)
            .unwrap();

        assert_eq!(offline.action, LocalAlertAction::PresentCandidateNotice);
        assert_eq!(online.action, LocalAlertAction::PresentCandidateNotice);
        assert!(offline.local_notice);
        assert!(online.local_notice);
        assert!(!offline.remote_delivery_allowed);
        assert!(online.remote_delivery_allowed);
        assert_eq!(offline.lifecycle, LocalAlertLifecycle::Candidate);
        assert_eq!(offline.event_id, Some(event_id));

        let repeated = offline_policy
            .process(&fusion, 10_500_000, NetworkStatus::Offline)
            .unwrap();
        assert_eq!(repeated.action, LocalAlertAction::NoChange);
        assert!(!repeated.local_notice);

        assert!(offline_policy.acknowledge(event_id));
        let acknowledged = offline_policy
            .process(&fusion, 12_000_000, NetworkStatus::Offline)
            .unwrap();
        assert_eq!(acknowledged.lifecycle, LocalAlertLifecycle::Acknowledged);
        assert_eq!(acknowledged.action, LocalAlertAction::NoChange);
        assert!(offline_policy.clear(event_id));
    }

    #[test]
    fn local_alert_policy_rejects_non_monotonic_time() {
        let mut policy = LocalAlertPolicy::new(config()).unwrap();
        let fusion = fusion_result();
        let _ = policy
            .process(&fusion, 10_000_000, NetworkStatus::Offline)
            .unwrap();
        assert_eq!(
            policy.process(&fusion, 9_999_999, NetworkStatus::Offline),
            Err(LocalAlertPolicyError::NonMonotonicTime)
        );
    }

    #[test]
    fn local_candidate_notice_expires_even_while_motion_candidate_persists() {
        let mut policy = LocalAlertPolicy::new(config()).unwrap();
        let fusion = fusion_result();
        let _ = policy
            .process(&fusion, 10_000_000, NetworkStatus::Offline)
            .unwrap();
        let expired = policy
            .process(&fusion, 16_000_000, NetworkStatus::Offline)
            .unwrap();
        assert_eq!(expired.action, LocalAlertAction::ExpireCandidateNotice);
        assert_eq!(expired.lifecycle, LocalAlertLifecycle::Expired);
        assert!(!expired.local_notice);
    }

    #[test]
    fn local_candidate_notice_expires_without_remote_connectivity() {
        let mut policy = LocalAlertPolicy::new(config()).unwrap();
        let fusion = fusion_result();
        let _ = policy
            .process(&fusion, 10_000_000, NetworkStatus::Offline)
            .unwrap();
        let empty = FusionResult {
            state: FusionState::NoCandidate,
            event: None,
            heart_rate_status: FusionSourceStatus::Missing,
            spo2_status: FusionSourceStatus::Missing,
            motion_status: FusionSourceStatus::Fresh,
            disagreement: FusionDisagreement::NoMotionCandidate,
            confidence: FusionConfidence::Unassessed,
            heart_rate_input: None,
            spo2_input: None,
            motion_input: None,
            evaluated_at_common_us: 16_000_000,
        };
        let expired = policy
            .process(&empty, 16_000_000, NetworkStatus::Offline)
            .unwrap();
        assert_eq!(expired.action, LocalAlertAction::ExpireCandidateNotice);
        assert_eq!(expired.lifecycle, LocalAlertLifecycle::Expired);
        assert!(!expired.remote_delivery_allowed);
    }
}
