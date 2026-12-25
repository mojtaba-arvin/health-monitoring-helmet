#![no_std]
#![no_main]

use cortex_m_rt::entry;

/// Link-only firmware entry point; no peripheral or sensor is initialized.
#[entry]
fn main() -> ! {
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
