# Reference-design electrical power budget

## Purpose and evidence boundary

`tools/power_budget.py` calculates source-bound current and power ranges for one exact KiCad reference-design `component-manifest.json`. It keeps three distinct things separate:

- Declared rail voltage ranges and nominal design targets.
- Per-component operating-state current declarations copied from the exact component source revision.
- Derived rail current and power sensitivity ranges.

The tool does **not** infer current from a BOM population status, a device name, a datasheet voltage range, a simulator, or the existing resource-budget tool. If a component does not declare a current for a state, that component's contribution and the aggregate rail result remain `UNKNOWN`; unknown is never zero.

These reference designs are candidate pinout/component packages. Their schematics are intentionally unconnected and their PCBs are unrouted. No measured current, battery runtime, thermal performance, electrical safety, physical operation, or manufacturing readiness is claimed.

## Generate reports

Run once for each candidate reference design:

```sh
python tools/power_budget.py \
  --manifest docs/hardware/reference-designs/helmet-nrf52840-max86141/component-manifest.json \
  --output /tmp/nrf52840-max86141-power-budget.json

python tools/power_budget.py \
  --manifest docs/hardware/reference-designs/helmet-stm32h7-icm42686/component-manifest.json \
  --output /tmp/stm32h7-icm42686-power-budget.json
```

The report is deterministic JSON. It binds the SHA-256 of the exact input file bytes, the design stage, schematic/routing status, physical-verification state, rail sources and every component source used for current declarations. It emits no generation timestamp.

## Source-backed rail inventory

| Reference design | Rail | Nominal target | Declared range | Manufacturer source |
|---|---|---:|---:|---|
| nRF52840 / MAX86141 | VDD_MAIN | 1.8 V | 1.8 V nominal-only | Analog Devices MAX86140/MAX86141 Rev. 5 |
| nRF52840 / MAX86141 | VLED | Not selected | 3.1–5.5 V | Analog Devices MAX86140/MAX86141 Rev. 5 |
| nRF52840 / MAX86141 | NINA_VCC | 1.8 V target | 1.7–3.6 V | u-blox UBX-17052099 R15 |
| STM32H7 / ICM-42686-P | VDD | 3.3 V target | 1.71–3.6 V | TDK InvenSense DS-000348 v1.4 |
| STM32H7 / ICM-42686-P | VDDIO | 3.3 V target | 1.71–3.6 V | TDK InvenSense DS-000348 v1.4 |
| STM32H7 / ICM-42686-P | STM32_VDD | 3.3 V target | 1.62–3.6 V | STMicroelectronics DS12117 Rev. 10 |

These values are the declared candidate interface constraints in the source manifests. They do not prove that the external host module or MCU is populated on the sensor carrier, that rails are connected, or that a regulator exists. In particular, the nRF reference design explicitly does not generate VDD_MAIN or VLED.

## Declaring operating-state current

A component may add a `power_draw` object to its existing component-manifest entry only when the exact manufacturer source supplies the value and operating condition. The source URL and revision must exactly match that component's `datasheet_url` and `source_revision`.

Example shape (illustrative structure only; the numbers below are placeholders and must not be copied as device specifications):

```json
{
  "power_draw": {
    "rail": "VDD",
    "operating_states": {
      "active": {
        "current_ma": {
          "min_ma": 1.0,
          "typical_ma": 1.5,
          "max_ma": 2.0
        },
        "source_url": "https://manufacturer.example/datasheet.pdf",
        "source_revision": "exact manufacturer revision"
      },
      "sleep": {
        "current_ma": {
          "min_ma": 0.1,
          "typical_ma": 0.2,
          "max_ma": 0.3
        },
        "source_url": "https://manufacturer.example/datasheet.pdf",
        "source_revision": "exact manufacturer revision"
      },
      "transmit": {
        "current_ma": {
          "min_ma": 2.0,
          "typical_ma": 3.0,
          "max_ma": 4.0
        },
        "source_url": "https://manufacturer.example/datasheet.pdf",
        "source_revision": "exact manufacturer revision"
      }
    }
  }
}
```

The example is a schema illustration, not evidence for either reference design. If a manufacturer source omits a state or range endpoint, leave it undeclared. Do not copy illustrative numbers into the manifests.

## Calculation and sensitivity

For a rail with declared voltage bounds and source-backed component currents:

- `I_state_min = sum(component min_ma)`
- `I_state_max = sum(component max_ma)`
- `P_state_min_mW = rail min_v × I_state_min`
- `P_state_max_mW = rail max_v × I_state_max`
- Typical power is emitted only when both the rail nominal voltage and every component's typical current are declared.

The tool marks an aggregate state `UNKNOWN` if any declared load on that rail lacks that operating state. This prevents a partial sum from being presented as the whole rail load. A missing nominal voltage or typical current does not invalidate known min/max sensitivity bounds, but typical power remains unknown.

The tool uses decimal arithmetic and records the exact source for each component current. It does not derive duty cycles, combine mutually exclusive states, assume simultaneity, infer conversion efficiency, or calculate battery runtime.

## Current repository evidence

The two current component manifests declare rail voltages and source revisions, but no source-backed active/sleep/transmit current declarations. Therefore all three state-current and state-power results are correctly reported as `UNKNOWN` for both candidate designs. The nRF design's VLED nominal value is also unknown because no nominal LED supply has been selected.

## Verification boundary

Run the focused tests with:

```sh
python -m unittest discover -s tests -p test_power_budget.py
```

KiCad ERC/DRC and BOM consistency remain covered by the existing reference-design workflow. A successful software report or KiCad CI run is not an electrical simulation or physical measurement. Unknown rail connectivity, component derating, startup/inrush current, regulator efficiency, battery capacity, temperature effects, layout parasitics, and board-level operating states remain explicitly unverified.
