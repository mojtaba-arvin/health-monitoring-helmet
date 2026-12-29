#![no_std]

//! Software-only firmware contracts. No sensor thresholds or medical claims.

extern crate alloc;

/// Validated, vendor-neutral profile for the current simulator target.
pub mod platform;

/// Firmware adapter for the shared hardware-independent power lifecycle.
pub mod power;

/// Fail-closed signed firmware update and boot-recovery state machine.
pub mod update;

/// Evidence-gated secure-boot policy and protected-release verification.
#[path = "../boot/mod.rs"]
pub mod boot;

/// Profile-driven power monitor orchestration and fresh-session recovery.
pub mod power_management;

/// Profile-driven fail-safe local alert output orchestration.
pub mod outputs;

/// Hardware-independent bounded IrDA SIR pulse engine.
#[path = "../irda_sir/mod.rs"]
pub mod irda_sir;

pub use platform::validate_selected_profile;
pub use power::FirmwarePowerCoordinator;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AlertLevel { Clear, Advisory, Critical }
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LinkState { Connected, Disconnected }
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DeviceState { pub alert: AlertLevel, pub link: LinkState }
impl DeviceState {
    pub const fn local_alert_on(&self, tick: u32) -> bool { local_alert_on(self.alert, tick) }
    pub fn set_link(&mut self, link: LinkState) { self.link = link; }
    pub fn set_alert(&mut self, alert: AlertLevel) { self.alert = alert; }
}
pub const fn local_alert_on(alert: AlertLevel, tick: u32) -> bool {
    match alert {
        AlertLevel::Clear => false,
        AlertLevel::Advisory => tick % 10 < 2,
        AlertLevel::Critical => tick % 4 < 3,
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn test_local_alert_link_independence() {
        let online = DeviceState { alert: AlertLevel::Critical, link: LinkState::Connected };
        let offline = DeviceState { alert: AlertLevel::Critical, link: LinkState::Disconnected };
        for tick in 0..64 {
            assert_eq!(online.local_alert_on(tick), offline.local_alert_on(tick));
        }
    }
    #[test]
    fn disconnected_link_does_not_clear_local_alert() {
        let mut state = DeviceState { alert: AlertLevel::Advisory, link: LinkState::Connected };
        let expected = state.local_alert_on(0);
        state.set_link(LinkState::Disconnected);
        assert_eq!(state.local_alert_on(0), expected);
        assert_eq!(state.alert, AlertLevel::Advisory);
    }
}
