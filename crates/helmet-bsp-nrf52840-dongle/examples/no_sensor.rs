#![no_std]
#![no_main]

use defmt_rtt as _;
use embassy_executor::Spawner;
use embassy_nrf::gpio::{Level, Output, OutputDrive};
use embassy_time::Timer;
use panic_probe as _;

/// Compile-only board smoke test: blink the documented LD1 output (P0.06).
///
/// No sensor, radio stack, USB DFU package, or physical acceptance is implied.
#[embassy_executor::main]
async fn main(_spawner: Spawner) -> ! {
    let peripherals = embassy_nrf::init(Default::default());
    // PCA10059 LD1 is active-low; start high so the LED is off.
    let mut led = Output::new(peripherals.P0_06, Level::High, OutputDrive::Standard);

    loop {
        led.set_low();
        Timer::after_millis(500).await;
        led.set_high();
        Timer::after_millis(500).await;
    }
}
