#![no_std]

//! Compile-only BSP profile for the ST NUCLEO-H753ZI (MB1364) reference board.
//!
//! The profile selects the STM32H753ZIT6 MCU and pins its internal memory map.
//! It provides no sensor driver, board initialization, or physical HIL claim.

#[cfg(test)]
extern crate std;
use helmet_bsp_contract::SecureBootDescriptor;
use helmet_hal::platform::{
    validate_profile, CapabilitySet, ComponentIdentity, HardwareProfile,
    PlatformCapability, ProfileRequirements, ProfileValidationError,
    HARDWARE_PROFILE_SCHEMA_VERSION,
};

/// Stable identifier for this compile-only board profile.
pub const PROFILE_ID: &str = "nucleo-h753zi-mb1364-compile-only";

/// Exact ST evaluation-board order code.
pub const BOARD_ORDER_CODE: &str = "NUCLEO-H753ZI";

/// ST board reference used by the order code.
pub const BOARD_REFERENCE: &str = "MB1364";

/// Exact MCU order code fitted to the NUCLEO-H753ZI.
pub const MCU_ORDER_CODE: &str = "STM32H753ZIT6";

/// MCU package fitted to the board.
pub const MCU_PACKAGE: &str = "LQFP144";

/// Exact Embassy STM32 0.5.0 feature selected for the MCU.
pub const EMBASSY_FEATURE: &str = "stm32h753zi";

/// Exact target triple listed by Embassy STM32 0.5.0 build metadata.
pub const TARGET_TRIPLE: &str = "thumbv7em-none-eabi";

/// Current software-support maturity; promote only after exact-head target link CI passes.
pub const SUPPORT_MATURITY: &str = "UNVERIFIED";

/// Secure-boot status remains unverified until target enforcement and trust-anchor evidence exist.
pub const SECURE_BOOT: SecureBootDescriptor = SecureBootDescriptor::unverified();

/// Physical board/HIL status. CI does not imply a board is attached.
pub const PHYSICAL_STATUS: &str = "UNVERIFIED";

/// Internal Flash origin from ST reference manual RM0433.
pub const FLASH_ORIGIN: u32 = 0x0800_0000;
/// Total internal Flash capacity in bytes.
pub const FLASH_BYTES: u32 = 2 * 1024 * 1024;
/// AXI SRAM origin used as the default linker RAM region.
pub const AXI_SRAM_ORIGIN: u32 = 0x2400_0000;
/// AXI SRAM capacity in bytes.
pub const AXI_SRAM_BYTES: u32 = 512 * 1024;
/// ITCM origin.
pub const ITCM_ORIGIN: u32 = 0x0000_0000;
/// ITCM capacity in bytes.
pub const ITCM_BYTES: u32 = 64 * 1024;
/// DTCM origin.
pub const DTCM_ORIGIN: u32 = 0x2000_0000;
/// DTCM capacity in bytes.
pub const DTCM_BYTES: u32 = 128 * 1024;
/// SRAM1 origin.
pub const SRAM1_ORIGIN: u32 = 0x3000_0000;
/// SRAM1 capacity in bytes.
pub const SRAM1_BYTES: u32 = 128 * 1024;
/// SRAM2 origin.
pub const SRAM2_ORIGIN: u32 = 0x3002_0000;
/// SRAM2 capacity in bytes.
pub const SRAM2_BYTES: u32 = 128 * 1024;
/// SRAM3 origin.
pub const SRAM3_ORIGIN: u32 = 0x3004_0000;
/// SRAM3 capacity in bytes.
pub const SRAM3_BYTES: u32 = 32 * 1024;
/// SRAM4 origin.
pub const SRAM4_ORIGIN: u32 = 0x3800_0000;
/// SRAM4 capacity in bytes.
pub const SRAM4_BYTES: u32 = 64 * 1024;
/// Backup SRAM origin.
pub const BACKUP_SRAM_ORIGIN: u32 = 0x3880_0000;
/// Backup SRAM capacity in bytes.
pub const BACKUP_SRAM_BYTES: u32 = 4 * 1024;

/// MCU capabilities documented for STM32H753ZIT6 and the MB1364 board connection.
///
/// Ethernet MAC/PHY and USB are board features, but this HAL capability schema
/// has no Ethernet bit. USB is represented; no Ethernet driver is claimed.
pub const MCU_CAPABILITIES: CapabilitySet = CapabilitySet::EMPTY
    .with(PlatformCapability::Spi)
    .with(PlatformCapability::I2c)
    .with(PlatformCapability::Uart)
    .with(PlatformCapability::GpioInput)
    .with(PlatformCapability::GpioOutput)
    .with(PlatformCapability::TimerCapture)
    .with(PlatformCapability::TimerOutput)
    .with(PlatformCapability::Dma)
    .with(PlatformCapability::Watchdog)
    .with(PlatformCapability::NonvolatileStorage)
    .with(PlatformCapability::Adc)
    .with(PlatformCapability::Pwm)
    .with(PlatformCapability::Usb)
    .with(PlatformCapability::Interrupt)
    .with(PlatformCapability::MonotonicClock);

/// Exact NUCLEO-H753ZI / STM32H753ZIT6 profile with no sensor attachments.
pub const PROFILE: HardwareProfile<'static> = HardwareProfile {
    schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
    profile_id: PROFILE_ID,
    board: ComponentIdentity {
        vendor: "STMicroelectronics",
        model: "NUCLEO-H753ZI (MB1364)",
        revision: None,
    },
    processor: ComponentIdentity {
        vendor: "STMicroelectronics",
        model: "STM32H753ZIT6 (LQFP144; Cortex-M7)",
        revision: None,
    },
    capabilities: MCU_CAPABILITIES,
    devices: &[],
};

/// Minimum platform facilities required for the compile-only profile validation.
pub const REQUIREMENTS: ProfileRequirements<'static> = ProfileRequirements {
    platform_capabilities: CapabilitySet::EMPTY
        .with(PlatformCapability::Spi)
        .with(PlatformCapability::I2c)
        .with(PlatformCapability::Uart)
        .with(PlatformCapability::Adc)
        .with(PlatformCapability::Dma)
        .with(PlatformCapability::Usb),
    device_roles: &[],
};

/// Validate the exact board/MCU profile against the shared HAL contract.
pub fn validate_compile_profile() -> Result<(), ProfileValidationError> {
    validate_profile(&PROFILE, &REQUIREMENTS)
}

/// Compile-time aliases for the selected Embassy STM32H753ZI target.
#[cfg(all(target_arch = "arm", feature = "stm32h753zi"))]
pub mod target {
    /// Embassy peripheral singleton collection for STM32H753ZIT6.
    pub type Peripherals = embassy_stm32::Peripherals;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn secure_boot_is_not_claimed_without_target_evidence() {
        assert_eq!(SECURE_BOOT.validate(), Ok(()));
        assert!(!SECURE_BOOT.is_enabled());
    }

    #[test]
    fn profile_is_bound_to_the_exact_nucleo_board_and_mcu_order_codes() {
        assert_eq!(validate_compile_profile(), Ok(()));
        assert_eq!(BOARD_ORDER_CODE, "NUCLEO-H753ZI");
        assert_eq!(BOARD_REFERENCE, "MB1364");
        assert_eq!(MCU_ORDER_CODE, "STM32H753ZIT6");
        assert_eq!(MCU_PACKAGE, "LQFP144");
        assert_eq!(PROFILE_ID, "nucleo-h753zi-mb1364-compile-only");
        assert_eq!(PROFILE.board.model, "NUCLEO-H753ZI (MB1364)");
        assert_eq!(PROFILE.processor.model, "STM32H753ZIT6 (LQFP144; Cortex-M7)");
    }

    #[test]
    fn profile_claims_no_sensor_or_ble_attachment() {
        assert!(PROFILE.devices.is_empty());
        assert!(!MCU_CAPABILITIES.contains(
            CapabilitySet::EMPTY.with(PlatformCapability::BleRadio)
        ));
        assert_eq!(PHYSICAL_STATUS, "UNVERIFIED");
        assert_eq!(SUPPORT_MATURITY, "UNVERIFIED");
    }

    #[test]
    fn embassy_target_and_memory_contract_are_pinned() {
        assert_eq!(EMBASSY_FEATURE, "stm32h753zi");
        assert_eq!(TARGET_TRIPLE, "thumbv7em-none-eabi");
        assert_eq!(FLASH_ORIGIN, 0x0800_0000);
        assert_eq!(FLASH_BYTES, 2 * 1024 * 1024);
        assert_eq!(AXI_SRAM_ORIGIN, 0x2400_0000);
        assert_eq!(AXI_SRAM_BYTES, 512 * 1024);
        assert_eq!(ITCM_BYTES + DTCM_BYTES, 192 * 1024);
        assert_eq!(
            SRAM1_BYTES + SRAM2_BYTES + SRAM3_BYTES + SRAM4_BYTES,
            352 * 1024
        );
        assert_eq!(
            AXI_SRAM_BYTES + SRAM1_BYTES + SRAM2_BYTES + SRAM3_BYTES + SRAM4_BYTES,
            864 * 1024
        );
    }
}
