/* Raspberry Pi Pico Rev3 reference memory map.
 * The 256-byte BOOT2 region is reserved for the Embassy W25Q080 boot2 image.
 * The selected board exposes 2 MiB QSPI flash and 264 KiB RP2040 SRAM.
 */
MEMORY
{
    BOOT2 : ORIGIN = 0x10000000, LENGTH = 0x100
    FLASH : ORIGIN = 0x10000100, LENGTH = 2048K - 0x100
    RAM   : ORIGIN = 0x20000000, LENGTH = 264K
}
