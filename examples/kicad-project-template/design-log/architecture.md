# Architecture

Owner: `/design-consultant`. The narrative behind `design.yaml` — power tree, data paths, block interfaces.

## Power tree

```text
USB-C VBUS 5V ──> charger ──> VSYS ──> buck-boost ──> V3V3 ──> MCU, sensors
                     │
                   VBAT (1S Li-ion 3.0–4.2V)
```

For each rail: source, nominal voltage, worst-case current, sequencing requirement. In a multi-board project, name the board that generates each rail and every board that consumes it.

| Rail | Board | Source | Voltage | Max current | Sequencing |
|------|-------|--------|---------|-------------|------------|
| VBUS | main | USB-C | 5.0 V | 1.5 A | — |
| VSYS | main | charger power path | 3.0–5.0 V | — | after VBUS or VBAT |
| V3V3 | main | buck-boost | 3.3 V | TBD | after VSYS |

## Data paths

| Bus | Master | Devices | Notes |
|-----|--------|---------|-------|
| I²C | MCU | charger, fuel gauge | pull-ups on V3V3, addresses must not collide |

## Boards

Multi-board projects only. One row per board in `design.yaml`.

| Board | Role | Qty | Job | Powered from |
|-------|------|-----|-----|--------------|
| main | main | 1 | controller, power conversion | USB-C |

## Interconnects

Multi-board projects only. One row per `design.yaml` interconnect. Size each power pin for the worst case of every downstream board: current per pin against the connector rating, voltage drop over the cable, and which board holds the protection (fuse, TVS, reverse polarity).

| Id | From → to | Family | Pins | Worst-case current | Drop at length | Protection on |
|----|-----------|--------|------|--------------------|----------------|---------------|
| ic-main-ui | main J3 → ui J1 | JST PH 4-pin | V5V, GND, SDA, SCL | 0.5 A (pin rating 2 A) | 40 mV @ 200 mm | main |

## Block interfaces

For each block in `design.yaml`: inputs, outputs, and the signals crossing to other blocks. This is the contract the schematic review diffs against.

| Block | Board | In | Out | Crossing signals |
|-------|-------|----|-----|------------------|
| input | main | USB-C | VBUS | VBUS, GND |
| regulation | main | VBUS, VBAT | V3V3 | V3V3, GND, PG |
| mcu | main | V3V3 | — | I2C_SDA, I2C_SCL |

## Risks

- <risk> → mitigation, and which open question tracks it
