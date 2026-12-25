#![no_std]
//! Compile-only STM32WL55JC MCU profile and host-testable sub-GHz radio contract.
//!
//! The crate binds the integrated radio capabilities to one exact MCU profile.
//! It does not select a carrier board, initialize RF hardware, or claim HIL.

use helmet_hal::platform::{
    validate_profile, CapabilitySet, ComponentIdentity, DeviceDescriptor, HardwareProfile,
    PlatformCapability, ProfileRequirements, ProfileValidationError,
    HARDWARE_PROFILE_SCHEMA_VERSION,
};

/// Stable identifier for this compile-only MCU profile.
pub const PROFILE_ID: &str = "stm32wl55jc-compile-only";

/// Stable profile-local instance identifier for the integrated radio.
pub const SUBGHZ_RADIO_INSTANCE_ID: &str = "integrated-subghz-radio";

/// Device role used to bind the integrated radio to the profile.
pub const SUBGHZ_RADIO_ROLE: &str = "subghz-radio";

/// Exact Embassy chip-selection feature used for the Cortex-M4 core.
pub const EMBASSY_FEATURE: &str = "stm32wl55jc-cm4";

/// Exact Rust target selected by Embassy 0.5.0 for the Cortex-M4 core.
pub const TARGET_TRIPLE: &str = "thumbv7em-none-eabi";

/// Current software-support maturity; promote only after exact-head target CI passes.
pub const SUPPORT_MATURITY: &str = "UNVERIFIED";

/// Physical assembly status. No carrier board or HIL evidence is selected here.
pub const PHYSICAL_STATUS: &str = "UNVERIFIED";

/// Inclusive numeric range. Units are defined by the containing field name.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct NumericRange {
    /// Inclusive lower bound.
    pub minimum: u32,
    /// Inclusive upper bound.
    pub maximum: u32,
}

impl NumericRange {
    /// Whether a value lies within this inclusive range.
    pub const fn contains(self, value: u32) -> bool {
        value >= self.minimum && value <= self.maximum
    }
}

/// Supported modulation families documented for the STM32WL55 sub-GHz radio.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RadioModulation {
    /// LoRa modulation, transmit and receive.
    LoRa,
    /// FSK modulation, transmit and receive.
    Fsk,
    /// Gaussian FSK modulation, transmit and receive.
    Gfsk,
    /// Gaussian MSK modulation, transmit only.
    Gmsk,
    /// BPSK modulation, transmit only.
    Bpsk,
}

/// Direction and bitrate facts for one documented modulation family.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ModulationCapability {
    /// Modulation family.
    pub modulation: RadioModulation,
    /// Whether transmit is documented.
    pub transmit: bool,
    /// Whether receive is documented.
    pub receive: bool,
    /// Inclusive bitrate range in bits per second, when the datasheet specifies a range.
    pub bitrate_range_bps: Option<NumericRange>,
    /// Exact discrete bitrates in bits per second, when the datasheet lists fixed modes.
    pub discrete_bitrate_bps: &'static [u32],
}

/// Datasheet-backed radio capabilities bound to one exact hardware profile.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SubGhzRadioCapabilities {
    /// Profile that owns these capabilities.
    pub profile_id: &'static str,
    /// Integrated radio device instance in that profile.
    pub device_instance_id: &'static str,
    /// Inclusive supported RF frequency range in hertz.
    pub frequency_hz: NumericRange,
    /// Inclusive LoRa bandwidth range in hertz.
    pub lora_bandwidth_hz: NumericRange,
    /// Inclusive LoRa spreading-factor range.
    pub lora_spreading_factor: NumericRange,
    /// Supported modulation directions and bitrate ranges.
    pub modulations: &'static [ModulationCapability],
}

/// Datasheet-backed STM32WL55JC sub-GHz modulation facts.
pub const RADIO_MODULATIONS: [ModulationCapability; 5] = [
    ModulationCapability {
        modulation: RadioModulation::LoRa,
        transmit: true,
        receive: true,
        bitrate_range_bps: Some(NumericRange {
            minimum: 13,
            maximum: 17_400,
        }),
        discrete_bitrate_bps: &[],
    },
    ModulationCapability {
        modulation: RadioModulation::Fsk,
        transmit: true,
        receive: true,
        bitrate_range_bps: Some(NumericRange {
            minimum: 600,
            maximum: 300_000,
        }),
        discrete_bitrate_bps: &[],
    },
    ModulationCapability {
        modulation: RadioModulation::Gfsk,
        transmit: true,
        receive: true,
        bitrate_range_bps: Some(NumericRange {
            minimum: 600,
            maximum: 300_000,
        }),
        discrete_bitrate_bps: &[],
    },
    ModulationCapability {
        modulation: RadioModulation::Gmsk,
        transmit: true,
        receive: false,
        bitrate_range_bps: Some(NumericRange {
            minimum: 100,
            maximum: 10_000,
        }),
        discrete_bitrate_bps: &[],
    },
    ModulationCapability {
        modulation: RadioModulation::Bpsk,
        transmit: true,
        receive: false,
        bitrate_range_bps: None,
        discrete_bitrate_bps: &[100, 600],
    },
];

/// Integrated STM32WL55JC radio facts from ST datasheet DS13293 Rev 5.
pub const RADIO_CAPABILITIES: SubGhzRadioCapabilities = SubGhzRadioCapabilities {
    profile_id: PROFILE_ID,
    device_instance_id: SUBGHZ_RADIO_INSTANCE_ID,
    frequency_hz: NumericRange {
        minimum: 150_000_000,
        maximum: 960_000_000,
    },
    lora_bandwidth_hz: NumericRange {
        minimum: 7_800,
        maximum: 500_000,
    },
    lora_spreading_factor: NumericRange {
        minimum: 5,
        maximum: 12,
    },
    modulations: &RADIO_MODULATIONS,
};

/// Capabilities exposed by the STM32WL55JC MCU and selected M4 HAL feature.
///
/// These are silicon-level facilities only. They do not prove carrier-board
/// routing, installed sensors, antenna matching, RF compliance, or HIL.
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
    .with(PlatformCapability::Interrupt)
    .with(PlatformCapability::MonotonicClock);

/// Integrated sub-GHz radio identity; it is not an external board attachment.
pub const SUBGHZ_RADIO_DEVICE: DeviceDescriptor<'static> = DeviceDescriptor {
    instance_id: SUBGHZ_RADIO_INSTANCE_ID,
    role: SUBGHZ_RADIO_ROLE,
    identity: ComponentIdentity {
        vendor: "STMicroelectronics",
        model: "STM32WL55JC integrated sub-GHz radio",
        revision: None,
    },
    driver_id: "stm32wl55jc-subghz-radio-interface",
    driver_version: "interface-only; physical driver unverified",
    required_capabilities: CapabilitySet::EMPTY,
};

/// Compile-only MCU profile. The carrier board is deliberately unselected.
pub const PROFILE: HardwareProfile<'static> = HardwareProfile {
    schema_version: HARDWARE_PROFILE_SCHEMA_VERSION,
    profile_id: PROFILE_ID,
    board: ComponentIdentity {
        vendor: "Unselected",
        model: "No carrier board selected; compile-only MCU profile",
        revision: None,
    },
    processor: ComponentIdentity {
        vendor: "STMicroelectronics",
        model: "STM32WL55JC (UFBGA73; Cortex-M4 build target)",
        revision: None,
    },
    capabilities: MCU_CAPABILITIES,
    devices: &[SUBGHZ_RADIO_DEVICE],
};

/// Minimum facilities and radio role required by this profile's own validation.
pub const REQUIREMENTS: ProfileRequirements<'static> = ProfileRequirements {
    platform_capabilities: CapabilitySet::EMPTY
        .with(PlatformCapability::Spi)
        .with(PlatformCapability::I2c)
        .with(PlatformCapability::Uart)
        .with(PlatformCapability::Adc)
        .with(PlatformCapability::Dma),
    device_roles: &[SUBGHZ_RADIO_ROLE],
};

/// Validate the compile-only profile using the shared fail-closed HAL contract.
pub fn validate_compile_profile() -> Result<(), ProfileValidationError> {
    validate_profile(&PROFILE, &REQUIREMENTS)
}

/// LoRa settings accepted by the host-testable radio interface.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct LoRaConfig {
    /// RF center frequency in hertz.
    pub frequency_hz: u32,
    /// LoRa bandwidth in hertz.
    pub bandwidth_hz: u32,
    /// LoRa spreading factor.
    pub spreading_factor: u8,
}

impl LoRaConfig {
    /// Validate settings against the profile-bound datasheet capability range.
    pub const fn validate(self) -> Result<(), RadioConfigurationError> {
        if !RADIO_CAPABILITIES.frequency_hz.contains(self.frequency_hz) {
            return Err(RadioConfigurationError::FrequencyOutOfRange);
        }
        if !RADIO_CAPABILITIES.lora_bandwidth_hz.contains(self.bandwidth_hz) {
            return Err(RadioConfigurationError::BandwidthOutOfRange);
        }
        if !RADIO_CAPABILITIES
            .lora_spreading_factor
            .contains(self.spreading_factor as u32)
        {
            return Err(RadioConfigurationError::SpreadingFactorOutOfRange);
        }
        Ok(())
    }
}

/// Invalid LoRa configuration reason.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RadioConfigurationError {
    /// Frequency is outside the documented 150-960 MHz range.
    FrequencyOutOfRange,
    /// Bandwidth is outside the documented 7.8-500 kHz range.
    BandwidthOutOfRange,
    /// Spreading factor is outside the documented SF5-SF12 range.
    SpreadingFactorOutOfRange,
}

/// Bounded failure returned by the radio interface.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RadioOperationError {
    /// The radio interface has not been configured.
    NotConfigured,
    /// Configuration failed validation.
    InvalidConfiguration(RadioConfigurationError),
    /// A frame exceeds the host adapter's fixed buffer capacity.
    FrameTooLarge,
    /// The receive buffer is smaller than the queued frame.
    ReceiveBufferTooSmall,
}

/// Maximum frame size used by the deterministic host mock.
///
/// This is a test-adapter memory bound, not a silicon or LoRa payload limit.
pub const MAX_RADIO_FRAME_BYTES: usize = 128;

/// Vendor-neutral operations exposed by this BSP's sub-GHz radio boundary.
///
/// The crate intentionally provides no physical RF implementation. The host
/// mock below exercises the contract without transmitting or receiving RF.
pub trait SubGhzRadio {
    /// Adapter-specific operation error.
    type Error;

    /// Validate and apply one LoRa configuration.
    fn configure_lora(&mut self, config: LoRaConfig) -> Result<(), Self::Error>;

    /// Transmit one bounded frame.
    fn transmit(&mut self, frame: &[u8]) -> Result<(), Self::Error>;

    /// Receive one frame into the caller's bounded buffer.
    ///
    /// Returns None when no frame is available.
    fn receive(&mut self, buffer: &mut [u8]) -> Result<Option<usize>, Self::Error>;
}

/// Compile-time aliases for the selected STM32WL55JC Cortex-M4 target.
///
/// No Embassy type is re-exported through helmet-core or the vendor-neutral HAL.
#[cfg(all(target_arch = "arm", feature = "stm32wl55jc-cm4"))]
pub mod target {
    /// Embassy peripheral singleton collection for the selected M4 core.
    pub type Peripherals = embassy_stm32::Peripherals;
    /// ADC peripheral singleton.
    pub type Adc = embassy_stm32::peripherals::ADC;
    /// First I2C peripheral singleton.
    pub type I2c1 = embassy_stm32::peripherals::I2C1;
    /// Second I2C peripheral singleton.
    pub type I2c2 = embassy_stm32::peripherals::I2C2;
    /// Third I2C peripheral singleton.
    pub type I2c3 = embassy_stm32::peripherals::I2C3;
    /// First SPI peripheral singleton.
    pub type Spi1 = embassy_stm32::peripherals::SPI1;
    /// Second SPI peripheral singleton.
    pub type Spi2 = embassy_stm32::peripherals::SPI2;
    /// Internal sub-GHz radio command SPI singleton.
    pub type SubGhzSpi = embassy_stm32::peripherals::SUBGHZSPI;
    /// First USART peripheral singleton.
    pub type Usart1 = embassy_stm32::peripherals::USART1;
    /// Second USART peripheral singleton.
    pub type Usart2 = embassy_stm32::peripherals::USART2;
    /// Low-power UART peripheral singleton.
    pub type Lpuart1 = embassy_stm32::peripherals::LPUART1;
    /// First general-purpose timer singleton.
    pub type Timer1 = embassy_stm32::peripherals::TIM1;
    /// Second general-purpose timer singleton.
    pub type Timer2 = embassy_stm32::peripherals::TIM2;
    /// Sixteenth timer singleton.
    pub type Timer16 = embassy_stm32::peripherals::TIM16;
    /// Seventeenth timer singleton.
    pub type Timer17 = embassy_stm32::peripherals::TIM17;
    /// Inter-processor communication controller singleton.
    pub type Ipcc = embassy_stm32::peripherals::IPCC;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(Clone, Debug)]
    struct MockRadio {
        configuration: Option<LoRaConfig>,
        last_transmitted: [u8; MAX_RADIO_FRAME_BYTES],
        last_transmitted_len: usize,
        next_received: [u8; MAX_RADIO_FRAME_BYTES],
        next_received_len: usize,
        receive_pending: bool,
    }

    impl Default for MockRadio {
        fn default() -> Self {
            Self {
                configuration: None,
                last_transmitted: [0; MAX_RADIO_FRAME_BYTES],
                last_transmitted_len: 0,
                next_received: [0; MAX_RADIO_FRAME_BYTES],
                next_received_len: 0,
                receive_pending: false,
            }
        }
    }

    impl MockRadio {
        fn queue_receive(&mut self, frame: &[u8]) -> Result<(), RadioOperationError> {
            if frame.len() > MAX_RADIO_FRAME_BYTES {
                return Err(RadioOperationError::FrameTooLarge);
            }
            self.next_received[..frame.len()].copy_from_slice(frame);
            self.next_received_len = frame.len();
            self.receive_pending = true;
            Ok(())
        }

        fn last_transmitted(&self) -> &[u8] {
            &self.last_transmitted[..self.last_transmitted_len]
        }
    }

    impl SubGhzRadio for MockRadio {
        type Error = RadioOperationError;

        fn configure_lora(&mut self, config: LoRaConfig) -> Result<(), Self::Error> {
            config
                .validate()
                .map_err(RadioOperationError::InvalidConfiguration)?;
            self.configuration = Some(config);
            Ok(())
        }

        fn transmit(&mut self, frame: &[u8]) -> Result<(), Self::Error> {
            if self.configuration.is_none() {
                return Err(RadioOperationError::NotConfigured);
            }
            if frame.len() > MAX_RADIO_FRAME_BYTES {
                return Err(RadioOperationError::FrameTooLarge);
            }
            self.last_transmitted[..frame.len()].copy_from_slice(frame);
            self.last_transmitted_len = frame.len();
            Ok(())
        }

        fn receive(&mut self, buffer: &mut [u8]) -> Result<Option<usize>, Self::Error> {
            if self.configuration.is_none() {
                return Err(RadioOperationError::NotConfigured);
            }
            if !self.receive_pending {
                return Ok(None);
            }
            if buffer.len() < self.next_received_len {
                return Err(RadioOperationError::ReceiveBufferTooSmall);
            }
            buffer[..self.next_received_len]
                .copy_from_slice(&self.next_received[..self.next_received_len]);
            self.receive_pending = false;
            Ok(Some(self.next_received_len))
        }
    }

    fn valid_lora_config() -> LoRaConfig {
        LoRaConfig {
            frequency_hz: 915_000_000,
            bandwidth_hz: 125_000,
            spreading_factor: 9,
        }
    }

    #[test]
    fn compile_only_profile_uses_shared_validation_and_selects_no_board() {
        assert_eq!(validate_compile_profile(), Ok(()));
        assert_eq!(PROFILE_ID, "stm32wl55jc-compile-only");
        assert_eq!(PROFILE.board.vendor, "Unselected");
        assert!(PROFILE.board.model.contains("No carrier board"));
        assert_eq!(PROFILE.processor.vendor, "STMicroelectronics");
        assert!(PROFILE.processor.model.contains("STM32WL55JC"));
        assert_eq!(PROFILE.devices.len(), 1);
        assert_eq!(PROFILE.devices[0].role, SUBGHZ_RADIO_ROLE);
        assert_eq!(PHYSICAL_STATUS, "UNVERIFIED");
        assert_eq!(SUPPORT_MATURITY, "UNVERIFIED");
    }

    #[test]
    fn lora_capabilities_are_explicit_and_bound_to_the_profile_device() {
        assert_eq!(RADIO_CAPABILITIES.profile_id, PROFILE_ID);
        assert_eq!(
            RADIO_CAPABILITIES.device_instance_id,
            SUBGHZ_RADIO_INSTANCE_ID
        );
        assert_eq!(PROFILE.devices[0].instance_id, SUBGHZ_RADIO_INSTANCE_ID);
        assert_eq!(RADIO_CAPABILITIES.frequency_hz.minimum, 150_000_000);
        assert_eq!(RADIO_CAPABILITIES.frequency_hz.maximum, 960_000_000);
        assert_eq!(RADIO_CAPABILITIES.lora_bandwidth_hz.minimum, 7_800);
        assert_eq!(RADIO_CAPABILITIES.lora_bandwidth_hz.maximum, 500_000);
        assert_eq!(RADIO_CAPABILITIES.lora_spreading_factor.minimum, 5);
        assert_eq!(RADIO_CAPABILITIES.lora_spreading_factor.maximum, 12);
        let lora = RADIO_CAPABILITIES
            .modulations
            .iter()
            .find(|item| item.modulation == RadioModulation::LoRa)
            .expect("LoRa modulation is declared");
        assert!(lora.transmit && lora.receive);
        let bpsk = RADIO_CAPABILITIES
            .modulations
            .iter()
            .find(|item| item.modulation == RadioModulation::Bpsk)
            .expect("BPSK modulation is declared");
        assert!(bpsk.transmit);
        assert!(!bpsk.receive);
        assert_eq!(bpsk.bitrate_range_bps, None);
        assert_eq!(bpsk.discrete_bitrate_bps, &[100, 600]);
    }

    #[test]
    fn profile_does_not_claim_ble_or_external_sensors() {
        let ble = ProfileRequirements {
            platform_capabilities: CapabilitySet::EMPTY.with(PlatformCapability::BleRadio),
            device_roles: &[],
        };
        assert_eq!(
            validate_profile(&PROFILE, &ble),
            Err(ProfileValidationError::MissingRequiredPlatformCapability)
        );

        let ppg = ProfileRequirements {
            platform_capabilities: CapabilitySet::EMPTY,
            device_roles: &["ppg"],
        };
        assert_eq!(
            validate_profile(&PROFILE, &ppg),
            Err(ProfileValidationError::MissingRequiredDeviceRole)
        );
    }

    #[test]
    fn lora_configuration_rejects_out_of_range_values() {
        assert_eq!(valid_lora_config().validate(), Ok(()));
        assert_eq!(
            LoRaConfig {
                frequency_hz: 149_999_999,
                ..valid_lora_config()
            }
            .validate(),
            Err(RadioConfigurationError::FrequencyOutOfRange)
        );
        assert_eq!(
            LoRaConfig {
                bandwidth_hz: 500_001,
                ..valid_lora_config()
            }
            .validate(),
            Err(RadioConfigurationError::BandwidthOutOfRange)
        );
        assert_eq!(
            LoRaConfig {
                spreading_factor: 13,
                ..valid_lora_config()
            }
            .validate(),
            Err(RadioConfigurationError::SpreadingFactorOutOfRange)
        );
    }

    #[test]
    fn host_mock_requires_configuration_and_round_trips_frames() {
        let mut radio = MockRadio::default();
        assert_eq!(
            radio.transmit(&[1, 2, 3]),
            Err(RadioOperationError::NotConfigured)
        );
        radio.configure_lora(valid_lora_config()).unwrap();
        radio.transmit(&[1, 2, 3, 4]).unwrap();
        assert_eq!(radio.last_transmitted(), &[1, 2, 3, 4]);
        assert_eq!(radio.receive(&mut [0; 8]).unwrap(), None);

        radio.queue_receive(&[9, 8, 7]).unwrap();
        let mut buffer = [0; 8];
        assert_eq!(radio.receive(&mut buffer).unwrap(), Some(3));
        assert_eq!(&buffer[..3], &[9, 8, 7]);
    }

    #[test]
    fn host_mock_rejects_oversized_frames_and_preserves_pending_receive() {
        let mut radio = MockRadio::default();
        radio.configure_lora(valid_lora_config()).unwrap();
        let oversized = [0_u8; MAX_RADIO_FRAME_BYTES + 1];
        assert_eq!(
            radio.transmit(&oversized),
            Err(RadioOperationError::FrameTooLarge)
        );
        assert_eq!(
            radio.queue_receive(&oversized),
            Err(RadioOperationError::FrameTooLarge)
        );

        radio.queue_receive(&[1, 2, 3, 4]).unwrap();
        assert_eq!(
            radio.receive(&mut [0; 2]),
            Err(RadioOperationError::ReceiveBufferTooSmall)
        );
        let mut buffer = [0; 4];
        assert_eq!(radio.receive(&mut buffer).unwrap(), Some(4));
        assert_eq!(&buffer, &[1, 2, 3, 4]);
    }
}
