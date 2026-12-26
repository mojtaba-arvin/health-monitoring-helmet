/* ST reference manual RM0433: NUCLEO-H753ZI (MB1364) / STM32H753ZIT6 internal memory map.
 * RAM is the 512 KiB AXI SRAM used by the default Cortex-M runtime sections.
 * Other banks are declared for explicit section placement by future firmware.
 */
MEMORY
{
  FLASH    : ORIGIN = 0x08000000, LENGTH = 2048K
  RAM      : ORIGIN = 0x24000000, LENGTH = 512K
  ITCMRAM  : ORIGIN = 0x00000000, LENGTH = 64K
  DTCMRAM  : ORIGIN = 0x20000000, LENGTH = 128K
  SRAM1    : ORIGIN = 0x30000000, LENGTH = 128K
  SRAM2    : ORIGIN = 0x30020000, LENGTH = 128K
  SRAM3    : ORIGIN = 0x30040000, LENGTH = 32K
  SRAM4    : ORIGIN = 0x38000000, LENGTH = 64K
  BKPSRAM  : ORIGIN = 0x38800000, LENGTH = 4K
}
