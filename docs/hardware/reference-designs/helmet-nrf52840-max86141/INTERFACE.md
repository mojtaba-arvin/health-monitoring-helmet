# Interface and power map

All pins below are **intended interface assignments**, not connected nets in the current schematic. The schematic marks every pin NC and the PCB is unrouted. Verify the complete electrical design before connecting hardware.

## J1 — host logic / SPI (Samtec TSW-105-07-G-D, 2x5, 2.54 mm)

| Pin | Signal | Direction / note |
|---:|---|---|
| 1 | VDD_1V8 | Host-side logic / power interface; 1.8 V domain |
| 2 | GND | Host-side logic / power interface; 1.8 V domain |
| 3 | SCLK | Host-side logic / power interface; 1.8 V domain |
| 4 | SDI | Host-side logic / power interface; 1.8 V domain |
| 5 | SDO | Host-side logic / power interface; 1.8 V domain |
| 6 | CSB | Host-side logic / power interface; 1.8 V domain |
| 7 | INT | Host-side logic / power interface; 1.8 V domain |
| 8 | GPIO1 | Host-side logic / power interface; 1.8 V domain |
| 9 | GPIO2 | Host-side logic / power interface; 1.8 V domain |
| 10 | GND | Host-side logic / power interface; 1.8 V domain |

## J2 — optical head / LED supply (Samtec TSW-105-07-G-D, 2x5, 2.54 mm)

| Pin | Signal | Direction / note |
|---:|---|---|
| 1 | VLED | MAX86141 optical / supply interface |
| 2 | PGND | MAX86141 optical / supply interface |
| 3 | LED1_DRV | MAX86141 optical / supply interface |
| 4 | LED2_DRV | MAX86141 optical / supply interface |
| 5 | LED3_DRV | MAX86141 optical / supply interface |
| 6 | PD1_IN | MAX86141 optical / supply interface |
| 7 | PD2_IN | MAX86141 optical / supply interface |
| 8 | PD_GND | MAX86141 optical / supply interface |
| 9 | GND_ANA | MAX86141 optical / supply interface |
| 10 | GND_DIG | MAX86141 optical / supply interface |

## MAX86141 package pin map

| Symbol pin | WLP bump | Signal |
|---:|---|---|
| 1 | A1 | CSB |
| 2 | A2 | SDI |
| 3 | A3 | SDO |
| 4 | A4 | SCLK |
| 5 | A5 | VLED |
| 6 | B1 | VREF |
| 7 | B2 | GPIO2 |
| 8 | B3 | GPIO1 |
| 9 | B4 | INT |
| 10 | B5 | LED3_DRV |
| 11 | C1 | PD_GND |
| 12 | C2 | GND_ANA |
| 13 | C3 | GND_DIG |
| 14 | C4 | VDD_DIG |
| 15 | C5 | LED2_DRV |
| 16 | D1 | PD1_IN |
| 17 | D2 | PD2_IN |
| 18 | D3 | PGND |
| 19 | D4 | VDD_ANA |
| 20 | D5 | LED1_DRV |

## Power and grounding constraints

- VDD_ANA and VDD_DIG use the 1.8 V main supply. The MAX86141 datasheet specifies a 1.8 V main supply.
- VLED is a separate 3.1 V to 5.5 V rail. It must not be inferred from the 1.8 V host logic rail.
- VREF decoupling is to GND_ANA. Keep the analog and digital return strategy consistent with the MAX86141 datasheet.
- PGND, GND_ANA, GND_DIG, and PD_GND are shown as separate interface names to prevent accidental assumptions. Their eventual connection strategy must follow the manufacturer reference circuit and layout guidance.
- LEDx_DRV pins are current-sink outputs; external LED anodes connect to VLED and the selected cathodes to the appropriate driver outputs.
- PD1_IN and PD2_IN are external photodiode inputs; PD_GND is the corresponding photodiode return.
