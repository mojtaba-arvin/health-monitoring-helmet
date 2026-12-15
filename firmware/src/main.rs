#![cfg_attr(target_arch = "arm", no_std)]
#![cfg_attr(target_arch = "arm", no_main)]
// The software-only acquisition engine is compiled with the firmware target;
// a selected physical profile supplies its instances and explicit clock mappings.
#[allow(dead_code)]
#[path = "acquisition/mod.rs"]
mod acquisition;

#[cfg(target_arch = "arm")]
use core::sync::atomic::{AtomicU32, Ordering};
#[cfg(target_arch = "arm")]
use embassy_executor::Spawner;
#[cfg(target_arch = "arm")]
use embassy_nrf::gpio::{Level, Output, OutputDrive};
#[cfg(target_arch = "arm")]
use embassy_time::Timer;
#[cfg(target_arch = "arm")]
use helmet_firmware::{local_alert_on, validate_selected_profile, AlertLevel, FirmwarePowerCoordinator};
#[cfg(target_arch = "arm")]
use {defmt_rtt as _, panic_probe as _};
#[cfg(target_arch = "arm")]
// The sole unsafe-code lint exception: Renode resolves this unique simulator-only ABI symbol to read the atomic boot counter.
#[allow(unsafe_code)]
// Keep the simulator ABI counter in the retained data section so LTO/section GC cannot discard its ELF symbol.
#[used]
#[link_section = ".data.HELMET_BOOT_TICKS"]
#[no_mangle]
pub static HELMET_BOOT_TICKS: AtomicU32 = AtomicU32::new(0);
#[cfg(target_arch = "arm")]
#[embassy_executor::main]
async fn main(_spawner: Spawner) {
    // Record entry before peripheral initialization so Renode can distinguish
    // reset/exception progress from an Embassy main task that actually starts.
    HELMET_BOOT_TICKS.fetch_add(1, Ordering::SeqCst);
    // Reject a mismatched simulator profile before initializing peripherals.
    assert!(validate_selected_profile().is_ok());
    // No power events are synthesized; real monitors/recovery paths must supply them.
    let _power_lifecycle = FirmwarePowerCoordinator::new();
    let peripherals = embassy_nrf::init(Default::default());
    // A second increment proves peripheral initialization returned; loop increments
    // below prove the firmware continues scheduling its local alert task.
    HELMET_BOOT_TICKS.fetch_add(1, Ordering::SeqCst);
    // P0.13 is LED1 on the Renode nRF52840 DK model only; not a physical board selection.
    let mut led = Output::new(peripherals.P0_13, Level::Low, OutputDrive::Standard);
    defmt::info!("HELMET_FW_BOOTED: simulator-only nRF52840 DK; no sensors configured");
    let mut tick = 0u32;
    loop {
        HELMET_BOOT_TICKS.fetch_add(1, Ordering::Relaxed);
        if local_alert_on(AlertLevel::Clear, tick) { led.set_high(); } else { led.set_low(); }
        tick = tick.wrapping_add(1);
        Timer::after_millis(100).await;
    }
}
#[cfg(not(target_arch = "arm"))]
fn main() {}
