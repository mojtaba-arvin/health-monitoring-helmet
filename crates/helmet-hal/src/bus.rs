//! Vendor-neutral, bounded bus contracts for hardware adapters.
//!
//! These traits are deliberately independent of Embassy, Nordic, STM32, or any
//! other vendor SDK. A BSP implements only the interfaces its target supports.
//! Every potentially blocking transaction receives explicit byte and time
//! bounds. Implementations must return a timeout rather than wait indefinitely.

/// Caller-supplied upper bounds for one bus/peripheral operation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct OperationBounds {
    /// Maximum bytes transferred in either direction by one operation.
    pub max_bytes: usize,
    /// Maximum time the adapter may spend on the operation, in microseconds.
    pub timeout_us: u32,
}

impl OperationBounds {
    /// Construct valid bounds. Zero-sized or unbounded operations are rejected.
    pub const fn new(max_bytes: usize, timeout_us: u32) -> Option<Self> {
        if max_bytes == 0 || timeout_us == 0 {
            None
        } else {
            Some(Self {
                max_bytes,
                timeout_us,
            })
        }
    }

    /// Check a transfer's largest direction against the declared byte limit.
    pub const fn validate_transfer(self, tx_len: usize, rx_len: usize) -> Result<(), BoundsError> {
        if self.max_bytes == 0 || self.timeout_us == 0 {
            return Err(BoundsError::InvalidBounds);
        }
        if tx_len > self.max_bytes || rx_len > self.max_bytes {
            return Err(BoundsError::TransferTooLarge);
        }
        Ok(())
    }
}

/// Validation failure for caller-supplied operation bounds.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BoundsError {
    /// The operation has no finite byte or time bound.
    InvalidBounds,
    /// A requested direction exceeds the configured maximum.
    TransferTooLarge,
}

/// Failure returned by a bus adapter.
#[derive(Debug, Eq, PartialEq)]
pub enum BusError<E> {
    /// The adapter did not complete before the supplied deadline.
    Timeout,
    /// The caller or platform cancelled the operation.
    Cancelled,
    /// The requested operation is not implemented by this target.
    Unsupported,
    /// The address, chip select, or transaction shape is invalid.
    InvalidArgument,
    /// The bus is owned by another transaction and cannot be acquired.
    Busy,
    /// The requested transfer exceeds the supplied bound.
    TransferTooLarge,
    /// The underlying adapter reported a transport-specific failure.
    Transport(E),
}

/// SPI clock polarity/phase mode.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SpiMode {
    /// Clock idle low; sample on leading edge.
    Mode0,
    /// Clock idle low; sample on trailing edge.
    Mode1,
    /// Clock idle high; sample on leading edge.
    Mode2,
    /// Clock idle high; sample on trailing edge.
    Mode3,
}

/// SPI electrical/timing configuration; values are profile-specific.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SpiConfig {
    /// Requested serial clock frequency; zero is invalid.
    pub frequency_hz: u32,
    /// Clock polarity and phase.
    pub mode: SpiMode,
    /// Whether the selected chip-select is active low.
    pub chip_select_active_low: bool,
    /// Minimum chip-select setup time in microseconds.
    pub chip_select_setup_us: u32,
    /// Minimum chip-select hold time in microseconds.
    pub chip_select_hold_us: u32,
}

impl SpiConfig {
    /// Whether the configuration contains a usable non-zero clock.
    pub const fn is_valid(self) -> bool {
        self.frequency_hz > 0
    }
}

/// Validated I2C address representation.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum I2cAddress {
    /// Seven-bit address in the range 0x08..=0x77.
    SevenBit(u8),
    /// Ten-bit address in the range 0x000..=0x3ff.
    TenBit(u16),
}

impl I2cAddress {
    /// Construct a validated seven-bit address.
    pub const fn seven_bit(value: u8) -> Option<Self> {
        if value >= 0x08 && value <= 0x77 {
            Some(Self::SevenBit(value))
        } else {
            None
        }
    }

    /// Construct a validated ten-bit address.
    pub const fn ten_bit(value: u16) -> Option<Self> {
        if value <= 0x03ff {
            Some(Self::TenBit(value))
        } else {
            None
        }
    }
}

/// Dynamically assigned I3C address.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct I3cAddress(u8);

impl I3cAddress {
    /// Construct an address in the I3C dynamic-address range.
    pub const fn new(value: u8) -> Option<Self> {
        if value >= 0x08 && value <= 0x77 {
            Some(Self(value))
        } else {
            None
        }
    }

    /// Return the validated seven-bit address value.
    pub const fn get(self) -> u8 {
        self.0
    }
}

/// SPI bus implemented by a target-specific BSP.
pub trait SpiBus {
    /// Adapter-specific transport error.
    type Error;

    /// Apply a profile-selected SPI mode and clock configuration.
    fn configure(
        &mut self,
        config: SpiConfig,
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>>;

    /// Perform one bounded full-duplex transaction for the selected chip.
    ///
    /// TX and RX are independently bounded by max_bytes. The adapter owns
    /// chip-select assertion/deassertion and must release it on success,
    /// timeout, cancellation, or transport failure.
    fn transfer(
        &mut self,
        chip_select: u16,
        tx: &[u8],
        rx: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>>;
}

/// I2C bus implemented by a target-specific BSP.
pub trait I2cBus {
    /// Adapter-specific transport error.
    type Error;

    /// Write one bounded message to a validated address.
    fn write(
        &mut self,
        address: I2cAddress,
        bytes: &[u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>>;

    /// Read one bounded message from a validated address.
    fn read(
        &mut self,
        address: I2cAddress,
        output: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>>;

    /// Write then read using a repeated-start transaction, not an implicit stop.
    fn write_read(
        &mut self,
        address: I2cAddress,
        write: &[u8],
        read: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>>;
}

/// Optional I3C private-transfer interface.
///
/// A target without I3C must omit this implementation and must not advertise
/// PlatformCapability::I3c.
pub trait I3cBus {
    /// Adapter-specific transport error.
    type Error;

    /// Perform one bounded private write/read transaction.
    fn private_transfer(
        &mut self,
        address: I3cAddress,
        write: &[u8],
        read: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>>;
}

/// UART configuration with explicit framing parameters.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct UartConfig {
    /// Baud rate; zero is invalid.
    pub baud_rate: u32,
    /// Number of data bits (5 through 9, subject to target support).
    pub data_bits: u8,
    /// Number of stop bits in half-bit units (2 = one, 3 = one-and-a-half, 4 = two).
    pub stop_bits_half: u8,
    /// Whether parity is enabled.
    pub parity_enabled: bool,
}

impl UartConfig {
    /// Validate generic framing constraints; target-specific support is separate.
    pub const fn is_valid(self) -> bool {
        self.baud_rate > 0
            && self.data_bits >= 5
            && self.data_bits <= 9
            && (self.stop_bits_half == 2 || self.stop_bits_half == 3 || self.stop_bits_half == 4)
    }
}

/// Bounded UART byte-stream interface.
pub trait UartBus {
    /// Adapter-specific transport error.
    type Error;

    /// Configure framing and baud rate.
    fn configure(
        &mut self,
        config: UartConfig,
        bounds: OperationBounds,
    ) -> Result<(), BusError<Self::Error>>;

    /// Write no more than max_bytes, completing or timing out.
    fn write(
        &mut self,
        bytes: &[u8],
        bounds: OperationBounds,
    ) -> Result<usize, BusError<Self::Error>>;

    /// Read no more than max_bytes, completing or timing out.
    fn read(
        &mut self,
        output: &mut [u8],
        bounds: OperationBounds,
    ) -> Result<usize, BusError<Self::Error>>;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn operation_bounds_reject_zero_and_oversized_transfers() {
        assert_eq!(OperationBounds::new(0, 100), None);
        assert_eq!(OperationBounds::new(16, 0), None);
        let bounds = OperationBounds::new(16, 500).expect("valid bounds");
        assert_eq!(bounds.validate_transfer(16, 16), Ok(()));
        assert_eq!(
            bounds.validate_transfer(17, 0),
            Err(BoundsError::TransferTooLarge)
        );
        assert_eq!(
            bounds.validate_transfer(0, 17),
            Err(BoundsError::TransferTooLarge)
        );
    }

    #[test]
    fn addresses_and_uart_framing_are_validated() {
        assert_eq!(
            I2cAddress::seven_bit(0x20),
            Some(I2cAddress::SevenBit(0x20))
        );
        assert_eq!(I2cAddress::seven_bit(0x80), None);
        assert_eq!(I2cAddress::ten_bit(0x3ff), Some(I2cAddress::TenBit(0x3ff)));
        assert_eq!(I2cAddress::ten_bit(0x400), None);
        assert_eq!(I3cAddress::new(0x30).map(I3cAddress::get), Some(0x30));
        assert_eq!(I3cAddress::new(0x7f), None);
        assert!(UartConfig {
            baud_rate: 115_200,
            data_bits: 8,
            stop_bits_half: 2,
            parity_enabled: false,
        }
        .is_valid());
        assert!(!UartConfig {
            baud_rate: 0,
            data_bits: 8,
            stop_bits_half: 2,
            parity_enabled: false,
        }
        .is_valid());
    }
}
