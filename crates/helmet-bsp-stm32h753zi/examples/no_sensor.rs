//! Compile/link smoke binary for the NUCLEO-H753ZI without sensor drivers.
//! This target artifact is not a flashable production image or physical HIL evidence.

#![no_std]
#![no_main]

use cortex_m_rt::entry;

/// Link-only firmware entry point; no peripheral or sensor is initialized.
#[entry]
fn main() -> ! {
    let _peripherals = embassy_stm32::init(embassy_stm32::Config::default());
    loop {
        cortex_m::asm::wfi();
    }
}

#[panic_handler]
fn panic(_info: &core::panic::PanicInfo<'_>) -> ! {
    loop {
        cortex_m::asm::bkpt();
    }
}
