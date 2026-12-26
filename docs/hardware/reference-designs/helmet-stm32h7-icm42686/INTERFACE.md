# Interface and Pin Map

## ICM-42686-P package pin map

| Pin | Location | Signal | Candidate connection / constraint |
|---:|---|---|---|
| 1 | left-top | AP_SDO/AP_AD0 | See host mapping and datasheet |
| 2 | left-second | RESV | No connect or GND |
| 3 | left-third | RESV | No connect or GND |
| 4 | left-bottom | INT1/INT | See host mapping and datasheet |
| 5 | bottom-left | VDDIO | See host mapping and datasheet |
| 6 | bottom-center | GND | GND |
| 7 | bottom-right | RESV | Connect to GND |
| 8 | right-bottom | VDD | See host mapping and datasheet |
| 9 | right-third | INT2/FSYNC/CLKIN | INT2 in this candidate; if FSYNC is selected and unused, connect to GND |
| 10 | right-second | RESV | No connect or GND |
| 11 | right-top | RESV | Connect to GND |
| 12 | top-right | AP_CS | See host mapping and datasheet |
| 13 | top-center | AP_SCL/AP_SCLK | See host mapping and datasheet |
| 14 | top-left | AP_SDA/AP_SDIO/AP_SDI | See host mapping and datasheet |

## J1 host connector

| J1 pin | Signal | Function |
|---:|---|---|
| 1 | VDD_3V3 | Sensor VDD, pin 8 |
| 2 | VDDIO_3V3 | Sensor VDDIO, pin 5 |
| 3 | GND | Ground |
| 4 | SCLK | SPI clock to sensor pin 13 |
| 5 | SDI | Host MOSI to sensor pin 14 |
| 6 | SDO | Sensor MISO from pin 1 |
| 7 | CS | Active-low SPI chip select to pin 12 |
| 8 | INT1 | Interrupt output from pin 4 |
| 9 | INT2 | Interrupt output from pin 9 |
| 10 | GND | Ground |

## Power and decoupling

| Rail | Candidate target | Datasheet range |
|---|---:|---:|
| VDD | 3.3 V | 1.71–3.6 V |
| VDDIO | 3.3 V | 1.71–3.6 V |
| STM32_VDD | 3.3 V | 1.62–3.6 V |

- C1 0.1 uF X7R ±10%: VDD to GND.
- C2 2.2 uF X7R ±10%: VDD to GND.
- C3 10 nF X7R ±10%: VDDIO to GND.

## SPI contract

Four-wire SPI: SCLK, SDI, SDO, CS. CS is active-low. The maximum SCLK is 24 MHz per TDK DS-000348 v1.4. This candidate uses pin 9 as INT2.

The schematic is intentionally unconnected and the PCB is unrouted; this table documents intended interface mapping, not implemented electrical nets.
