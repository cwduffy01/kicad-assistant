---
name: schematic-draw
description: Guidance and checklists for the human drawing a KiCad schematic block by hand — what to place, how to wire it, value fields, net naming. Use when the user is about to draw or is mid-draw on a block and wants direction. The agent never places or wires anything.
---

# Schematic drawing guidance (human draws)

The agent's job here is to **tell the user what to draw**, then get out of the way. No `.kicad_sch` edits, no Konnect placement tools, no ERC (that belongs to `/schematic-review`).

## Scope

Drawing happens one board at a time, so a brief covers one board, or one block on one board. When the user doesn't say which, ask, or offer the next board that the worklist shows as fully researched. In a multi-board project, state the board in every brief's heading.

## Inputs before advising

1. `<projectDir>/design.yaml` — `layout`, the board's rails and blocks, its `interconnects`, `openQuestions`
2. `<projectDir>/constraints.md` — net naming, decoupling, value-field rules
3. `<projectDir>/research/<mpn>/pins.md` + `passives-required.md` — per-IC truth
4. `<projectDir>/bom-targets.yaml` — which symbols are already in the library

If `research/<mpn>/` is missing for the block's IC (`worklist --board <id> --phase research` shows it), run `/datasheet-research` first — do not improvise pin advice.

## Per-block drawing brief

Give the user one block at a time, in this shape:

```markdown
### Board <board-id> · block <id> — drawing brief

**Symbols to place**
- U1 `global:<MPN>` — from bom-targets (status: ic-locked)
- C1, C2 `global:C0402` — values below
- R1 `global:R0402` — value below

**Nets**
- VBUS → U1.VIN, C1.1
- GND → U1.GND, C1.2, C2.2
- I2C_SDA → U1.SDA, R1.1  (label, crosses to mcu sheet)

**Values (required before review)**
| Ref | Value | Role | Source |
|-----|-------|------|--------|
| C1 | 10µF | VIN bulk | research/<MPN>/passives-required.md |
| R1 | 4.7k | SDA pull-up | constraints.md |

**Interconnect connectors** (multi-board)
| Ref | Interconnect | Pin → net | Mates with |
|-----|--------------|-----------|------------|
| J3 | ic-main-ui | 1 V5V, 2 GND, 3 I2C_SDA, 4 I2C_SCL | ui J1 |

**Watch out**
- <strapping pin, sequencing, or polarity note from pins.md>
```

## Drawing rules the user should follow

- **Every passive gets a value field** (`100nF`, `10k`, `0.01Ω`). `TBD` is only acceptable on non-critical nets and will be flagged at review.
- Passive **LCSC numbers are not needed yet** — they are assigned after review by `/component-select` passive mode.
- ICs use `global:<MPN>` symbols already imported into the library.
- Net names: uppercase with underscores (`V3V3`, `I2C_SDA`, `ESP32_EN`); match rail names in `design.yaml`.
- Power symbols per rail; one GND style per sheet; `PWR_FLAG` on every source net.
- One functional block per hierarchical sheet when `design.yaml` lists multiple blocks; hierarchical labels for sheet ports.

### Multi-board rules

- Connector refs and pin numbers must match `design.yaml` `interconnects:` exactly — the review checks every pin against it. If the drawing has to differ, update `design.yaml` (via `/design-consultant`) rather than drifting.
- **`layout: kikit`:** draw each board on its own hierarchical sheet under the root (`boards[].sheet`). On board sheets use **local labels only — no global labels and no global power symbols** (use local labels such as `V5V` and `GND`, with a `PWR_FLAG` per board). Bring each interconnect connector's pins out as hierarchical pins and join the two ends on the root sheet. That wiring stands for the cable. Keep the root sheet to board sheets and those cable wires.
- **`layout: kikit`, several copies of one satellite:** draw the satellite once. Wire one shield port to it on the root sheet; the other ports' interconnects get `wiredAtRoot: false` in `design.yaml`, and their nets are checked by name.
- **`layout: projects`:** each board is its own KiCad project. Name the nets on both ends of a cable exactly as in `interconnects[].pins[].net` (or `fromNet`/`toNet`), since that is the only link the review can see.
- Reference designators: `U` ICs, `R` resistors, `C` capacitors, `L` inductors, `D` diodes, `Q` transistors, `J` connectors.

## Common minimums

| Block | Minimum parts |
|-------|---------------|
| IC power pin | 100 nF close to the pin, per pin |
| IC cluster rail | Bulk 4.7–10 µF |
| LDO | 1 µF + 100 nF in, 10 µF + 100 nF out |
| Buck / boost | Input cap, output cap, inductor per datasheet |
| I²C bus | 4.7 kΩ pull-ups to the bus rail (if not internal) |
| Reset / EN | Pull-up, optional button to GND |

Datasheet-specific values always beat this table.

## Hand-off checklist (before `/schematic-review`)

- [ ] All symbols for the block placed, refs annotated (no `?`)
- [ ] Every passive has a value field
- [ ] Rails and GND connected; `PWR_FLAG` on sources
- [ ] Cross-sheet signals labeled consistently
- [ ] Multi-board: interconnect connector refs and pins match `design.yaml`; KiKit board sheets use local labels only
- [ ] Strapping / config pins set per `research/<mpn>/pins.md`
- [ ] **Saved in KiCad (Ctrl+S)** — review reads the file on disk

Then hand off: `/schematic-review`.

## Will not

- Place, wire, or annotate anything in `.kicad_sch`
- Run ERC (`/schematic-review` or `/design-verify`)
- Pick passive LCSC numbers (`/component-select` passive mode)
- Re-architect the block (`/design-consultant`)
