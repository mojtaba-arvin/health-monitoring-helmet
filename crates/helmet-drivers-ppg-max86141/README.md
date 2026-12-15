# MAX86141 raw PPG driver

This crate implements a bounded, `no_std` SPI adapter for the Analog Devices
MAX86141. It implements the repository's raw `PpgPort` contract and does not
derive heart rate, SpO2, perfusion, or any clinical classification.

## Pinned device evidence

- Datasheet: MAX86141, Revision 5, 2023-08-24.
- Part ID register: `0xFF`; expected MAX86141 Part ID: `0x25`.
- Revision ID register: `0xFE`; the observed revision is reported, not guessed.
- FIFO: 128 24-bit words. Each word contains a 5-bit tag and a 19-bit raw ADC
  count.
- PPG tags 1–6 identify PPG1 LEDC1–LEDC6; tags 7–12 identify PPG2
  LEDC1–LEDC6.

The SPI adapter uses Mode 0, active-low chip select, an address byte followed by
a command byte and data. Read commands send all ones (`0xFF`) and write
commands send all zeroes (`0x00`); the datasheet defines the R/W bit and marks
the remaining command bits don't-care. FIFO words are read in one bounded burst
from the FIFO data register.

## Configuration safety

There is intentionally no default optical configuration. A caller must supply
the PPG configuration registers, LED sequence, LED-current register values,
FIFO threshold, and a nonzero configuration identifier before the driver can
start. This crate selects no sample rate, LED current, optical geometry, or
calibration. Test fixtures use synthetic register values only.

The driver reports transport faults, part-ID mismatch, FIFO overflow, invalid
FIFO counts, unsupported FIFO tags, and reset/clock failures explicitly. It
does not claim physical validation or hardware activation; those require a
separate target-board HIL gate.
