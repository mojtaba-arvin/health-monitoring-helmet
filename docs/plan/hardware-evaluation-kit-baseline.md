# Laboratory evaluation-kit procurement baseline

**Status: REFERENCE EVALUATION PROFILE — NOT EXCLUSIVE, NOT PURCHASED, NOT PHYSICALLY VERIFIED**

This document describes one practical staged evaluation-kit profile based on ADR 0010's candidates. It is not the project's only supported hardware, not a whitelist, not a production BOM, not a unified assembly drawing, not a purchase order, and not evidence that any item is in the project's possession. Compatible hardware from other manufacturers or MCU families may be added or substituted through the vendor-neutral contracts in [the hardware platform architecture](../architecture/hardware-platforms.md).

## 1. Selected evaluation platforms

| Role | Selected exact orderable item | Quantity | Purpose | Important boundary |
|---|---|---:|---|---|
| MCU / firmware platform | Nordic nRF52840-DK, PCA10056 | 1 | Firmware, GPIO/SPI, BLE, debug and current-measurement development | Development kit only; not a helmet/wearable board |
| Optical AFE evaluation | Analog Devices MAX86140EVSYS# | 1 | Evaluate MAX86141 optical AFE using the supplied MAX86141 sensor daughterboard and acquisition system | Independent evaluation system; not a direct sensor daughterboard for PCA10056 |
| IMU evaluation | TDK DK-42686-P | 1 | Evaluate ICM-42686-P using its complete development kit | Independent evaluation system; not a PCA10056 plug-in module |
| Optical link | Vishay TFBS4711-TR3 | 0 initially; 2 only after controller design review | Conditional IrDA SIR physical-layer evaluation | Do not connect directly to UARTE; controller, logic/power and capture design remain conditional |

### 1.1 Nordic MCU platform

Select **nRF52840-DK / PCA10056**. Nordic describes it as its development kit for the nRF52840 and exposes GPIO through headers/edge connectors, with onboard debug and development interfaces. Use it for firmware development and later integration experiments. Do not mount it on a helmet or treat it as a product PCB.

Official product information: https://www.nordicsemi.com/Products/Development-hardware/nRF52840-DK/GetStarted

Distributor snapshots (volatile; reviewed 2026-12-12; recheck before ordering):
- DigiKey Germany: https://www.digikey.de/de/products/detail/nordic-semiconductor-asa/NRF52840-DK/1490-1072-ND/8593726 — snapshot showed 534 units and €43.45 before VAT (€51.71 including VAT). Exact stock, shipping and checkout price may change.

### 1.2 PPG evaluation system

Select **MAX86140EVSYS#**, not a bare MAX86141 WLP component for the first evaluation. ADI's official quick-start describes a three-board evaluation system containing the acquisition board, MAX86140 sensor board and MAX86141 sensor daughterboard, plus flex cable and USB-C cable. The system can be powered from USB-C or an optional LiPo battery; do not add a battery until its separate power and safety requirements are reviewed. The documented GUI setup is Windows-oriented and its BLE dongle is not included; plan a compatible Windows environment/dongle or a separately validated data path.

Official evaluation-system guide: https://www.analog.com/media/en/technical-documentation/data-sheets/MAX86140EVSYS.pdf

Distributor snapshot:
- DigiKey Germany: https://www.digikey.de/de/products/detail/analog-devices-inc-maxim-integrated/MAX86140EVSYS/7597515 — snapshot showed 38 in stock and €160.03 before VAT (€190.44 including VAT). The EVSYS order code includes the # suffix in the manufacturer ordering designation; verify the exact item at checkout. Recheck stock, VAT and shipping.

This kit evaluates the AFE and optical daughterboard independently. It does not establish a mechanical optical stack, helmet placement, contact pressure, signal quality, calibration or physiological accuracy.

### 1.3 IMU evaluation system — correction to the earlier shortlist

Select **TDK DK-42686-P** as the complete ICM-42686-P evaluation kit.

Do **not** order **EV_ICM-42686-P** by itself as though it were a standalone complete kit. Distributor documentation describes that EVB as working with a separately supplied **DK_UNIVERSAL-I** host board. The complete DK-42686-P is the simpler orderable evaluation platform for this stage.

- TDK product page: https://www.invensense.tdk.com/en-us/products/inertial-sensors/evicm-42686-p
- DigiKey Germany DK-42686-P listing: https://www.digikey.de/en/products/detail/tdk-invensense/DK-42686-P/26813180 — snapshot showed 23 in stock and €108.91 before VAT.
- Mouser Germany DK-42686-P listing: https://www.mouser.de/en/ProductDetail/TDK-InvenSense/DK-42686-P — snapshot showed 3 in stock at €99.41 (VAT/shipping shown at checkout).
- Mouser Germany EV_ICM-42686-P: the separate evaluation board snapshot showed 5 in stock at €30.34, but it is an EVB intended to be used with a separately supplied DK_UNIVERSAL-I host board. It is not the complete DK-42686-P kit; do not buy it alone for a turnkey evaluation.

The IMU kit is an independent evaluation system. Its output path and host interface must be verified from the exact kit documentation before integration with the nRF52840-DK.

### 1.4 IrDA optical link

Keep **TFBS4711-TR3** conditional and defer initial purchase. ADR 0011 rejects direct UARTE-to-TFBS4711 wiring. The native TIMER/GPIOTE/PPI design remains a prototype candidate with unresolved receive capture capacity, CPU load, timing and recovery. Revisit purchase only after the controller's deterministic timing and electrical isolation design is accepted. If the project requirement permits replacing the optical link, compare BLE as a separately governed architecture change; do not silently substitute it.

Official datasheet: https://www.vishay.com/docs/82633/tfbs4711.pdf

## 2. Interoperability boundary

These are **three independent laboratory platforms**, not a single assembled helmet:

1. PCA10056 develops and debugs the nRF52840 firmware.
2. MAX86140EVSYS# evaluates the MAX86141 AFE and its optical daughterboard using ADI's acquisition system.
3. DK-42686-P evaluates the ICM-42686-P using TDK's development platform.

Data captured on independent evaluation systems may support component-level characterization and software fixtures. It must not be presented as end-to-end sensor-to-nRF firmware integration or physical HIL on the target assembly. A later carrier/adapter or custom PCB design must define exact interfaces, rails, translators, connectors, wiring, mechanical/optical stack and power sequencing.

## 3. Staged execution without owner-provided serial numbers

The project may proceed without a serial number during design and software development:

- Pin the candidate platform and evaluation-kit order codes in source control.
- Develop host-side parsing, contract validation, deterministic replay, fault injection and software adapters against documented interfaces and explicitly labelled fixtures.
- Build a reviewed interconnect and power-domain design before combining boards.
- Keep every physical identity field UNVERIFIED until a real item is inspected.
- Keep power-on, calibration, physical driver conformance, HIL, brownout, thermal and optical-range results NOT RUN until the corresponding physical procedure and calibrated instrumentation are available.

A serial/asset identifier is required only when recording a physical run, not to continue software-only engineering.

## 4. Procurement and evidence policy

- Distributor stock and prices are snapshots, not guarantees. Recheck the exact order code, suffix, VAT, shipping, region, lifecycle and stock at checkout.
- No purchase, payment, account action, shipment, import, customs, or receipt is performed or implied by this document.
- Do not purchase optional LiPo cells, chargers, custom PCBs, WLP sensors, regulators or level translators until the reviewed assembly design defines exact parts and ratings.
- Preserve supplier invoices/packing labels outside public GitHub if they contain personal or commercial data; publish only sanitized part/revision/lot evidence when needed.
- Never fabricate serial numbers, lots, calibration certificates, measurements, physical test outcomes or participant evidence.

## 5. Sources and access context

Official manufacturer references:
- Nordic nRF52840-DK: https://www.nordicsemi.com/Products/Development-hardware/nRF52840-DK/GetStarted
- Analog Devices MAX86140/MAX86141 EVSYS guide: https://www.analog.com/media/en/technical-documentation/data-sheets/MAX86140EVSYS.pdf
- TDK ICM-42686-P product and EVB: https://www.invensense.tdk.com/en-us/products/inertial-sensors/evicm-42686-p
- TDK ICM-42686-P datasheet: https://invensense.tdk.com/wp-content/uploads/documentation/ds-000348__icm-42686-p-datasheet.pdf
- Vishay TFBS4711: https://www.vishay.com/docs/82633/tfbs4711.pdf

The distributor snapshots above were reviewed on 2026-12-12. Availability and prices must be checked again at purchase time.


## 6. Verified distributor snapshot — 2026-12-12

The following is a point-in-time sourcing check for Germany-facing distributor pages, not a reservation or guarantee. Prices are listed before VAT unless noted.

| Item | Distributor snapshot | Price snapshot | Procurement status |
|---|---:|---:|---|
| NRF52840-DK | DigiKey Germany: 534 in stock | €43.45 | Candidate for first batch |
| MAX86140EVSYS# | DigiKey Germany: 38 in stock; manufacturer stock also displayed | €160.03 | Candidate for first batch |
| DK-42686-P | DigiKey Germany: 23 in stock; Mouser Germany: 3 in stock | €108.91 at DigiKey; €99.41 at Mouser | Candidate for first batch |
| TFBS4711-TR3 | DigiKey Germany: 948 in stock | €5.94 cut tape | Defer; controller/electrical design not accepted |

### 6.1 Accessory and host-platform caveats

- MAX86140EVSYS consists of the MAXSensor BLE acquisition board, MAX86140 and MAX86141 sensor daughterboards, flex cable and USB-C cable. The BLE dongle required by the documented Windows GUI is not shipped with the kit; a Windows host and compatible dongle or a separately validated capture path are additional dependencies. The optional LiPo battery is not included and is not part of this recommendation.
- DK-42686-P is a complete TDK development kit with an onboard ICM-42686-P, SAMG55 host MCU, embedded debugger and USB data/power path. It is an independent evaluation platform, not an SPI/I2C plug-in board for PCA10056.
- EV_ICM-42686-P is a separate evaluation board and requires the DK_UNIVERSAL-I host board. It is not a substitute for the complete DK-42686-P kit unless the host board and software path are also procured.
- The evaluation platforms are independent. Do not connect their outputs to the nRF52840-DK until interface levels, grounding, connector pinouts, host protocols and power/back-power behavior are reviewed.

### 6.2 Recommended purchasing sequence

1. **First evaluation batch:** one NRF52840-DK, one MAX86140EVSYS#, and one DK-42686-P. This is the minimum practical set for parallel firmware, PPG and IMU component evaluation.
2. **Do not include TFBS4711-TR3 in the first batch.** The IrDA controller, logic-domain isolation and pulse-capture design remain conditional under ADR 0011. The transceiver is inexpensive but would be premature to integrate before the controller/electrical review.
3. Do not order a bare MAX86141 WLP, loose ICM-42686-P IC, LiPo battery, charger, PMIC, regulator, translator, custom PCB, or mechanical helmet mount as part of this batch. Their exact requirements depend on the later reviewed assembly and power architecture.
4. No purchase has been made or authorized by this document. The user may procure the listed evaluation kits independently; stock and prices must be checked again at checkout.

### 6.3 Source revision note

The DigiKey and Mouser snapshots are volatile distributor data. Manufacturer documentation remains authoritative for electrical and functional characteristics. The DigiKey listing for TFBS4711-TR3 currently presents a 2.7 V minimum supply attribute, while the Vishay TFBS4711 datasheet revision cited by ADR 0011 specifies 2.4 V. This discrepancy is recorded rather than silently reconciled; do not use the distributor summary as an electrical-design specification.
