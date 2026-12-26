# nRF52840 / MAX86141 reference interface candidate

**Status: CANDIDATE · PINOUT ONLY · UNROUTED · NOT FOR FABRICATION**

This KiCad 9 package records the source-backed component selection, mechanical footprint candidates, host/optical connector pin maps, and power-interface constraints for a MAX86141 dual-channel optical AFE connected to an external nRF52840 host.

## Electrical scope

- MAX86141 main supply: **1.8 V**.
- MAX86141 LED-driver supply: **3.1 V to 5.5 V** (separate external rail).
- The external u-blox NINA-B306-01B-00 host module supply range is **1.7 V to 3.6 V**; a 1.8 V host target is within that published range.
- The host module is external; this board does not generate either rail.
- The MAX86141 uses SPI and provides three LED current-sink outputs and two photodiode input channels.
- The selected Murata capacitors reflect the MAX86141 datasheet decoupling guidance: 22 uF and 0.1 uF on the main rail, 1 uF on VREF, and 10 uF on VLED.

## What this package does and does not establish

- The schematic is a pinout/component reference. Every pin is deliberately marked NC; no net-level electrical connectivity is claimed.
- The PCB source contains provisional footprints and placement only. **No copper tracks, vias, impedance constraints, or routing geometry are present.**
- The WLP footprint is provisional and must be checked against the MAX86141 package drawing and Analog Devices Application Note 1891 before any fabrication.
- J1 is the host logic/SPI interface. J2 is the external optical-head and VLED interface. Pin assignments are in [INTERFACE.md](INTERFACE.md).
- External LEDs and photodiodes are intentionally not selected because the optical stack, wavelength, geometry, and mechanical interface are not fixed by this issue. No part numbers are invented for them.
- No board has been manufactured or physically verified. This is not a production or clinical-use design and makes no medical-performance claim.

## Validation

The repository KiCad 9 workflow opens the project, exports the BOM, and runs ERC/DRC reproducibly. Those checks validate project structure, pinout symbols, footprint parity, and candidate geometry only; they do not turn this intentionally unconnected package into an electrically complete or manufacturable PCB.


**UNVERIFIED:** package orientation, land-pattern suitability, optical performance, and all electrical connectivity remain unverified. **NOT MANUFACTURED. NOT PHYSICALLY VERIFIED.**
