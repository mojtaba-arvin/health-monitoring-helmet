//! Compile/link smoke binary for ESP32-S3-DevKitC-1 v1.1 without sensor drivers.
//!
//! GPIO4 is used as a generic header output. The v1.1 board RGB LED is on
//! GPIO38; this example deliberately does not claim that LED or RF hardware
//! has been physically exercised.

#![no_std]
#![no_main]

use embassy_executor::Spawner;
use embassy_time::Timer;
use esp_hal::{
    gpio::{Level, Output, OutputConfig},
    timer::timg::TimerGroup,
};
use panic_halt as _;

#[esp_hal::main]
async fn main(_spawner: Spawner) -> ! {
    let peripherals = esp_hal::init(esp_hal::Config::default());
    let timg0 = TimerGroup::new(peripherals.TIMG0);
    esp_rtos::start(timg0.timer0);

    let mut output = Output::new(peripherals.GPIO4, Level::Low, OutputConfig::default());
    loop {
        output.toggle();
        Timer::after_millis(500).await;
    }
}
