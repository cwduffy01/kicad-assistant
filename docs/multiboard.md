# Multi-board projects

A product is often several PCBs: a main board plus satellites on cables (LED boards, a power-jack board, button boards). kicad-assistant treats a project as **a set of boards**. One metadata folder describes all of them, and every skill works across all of them, so IC selection and datasheet research for five boards happen in one session instead of five.

Single-board projects work exactly as before: a `design.yaml` without `boards:` is one board.

## The model

`design.yaml` gains three things:

```yaml
layout: kikit            # single | kikit | projects

boards:
  - id: shield
    role: main
    qty: 1
    sheet: shield         # kikit: hierarchical sheet name (or file) for this board
    kikitRef: B1          # kikit: reference of its kikit:Board annotation
    rails: [V12V, V5V, V3V3, GND]
    constraints: {boardSizeMm: [65, 56], layers: 2}
    blocks:
      - id: shield.power
        ics: [LM5060, {mpn: SMBJ15A, research: false}]
      - id: shield.i2c
        ics: [TCA9548A]

  - id: ui
    role: satellite
    qty: 4
    sheet: ui
    kikitRef: B2
    rails: [V5V, GND]
    constraints: {boardSizeMm: [30, 20], layers: 2}
    blocks:
      - id: ui.leds
        ics: [IS31FL3236A]

interconnects:
  - id: ic-ui-1
    from: {board: shield, connector: J3}
    to:   {board: ui,     connector: J1}
    family: JST PH 4-pin
    cable: {lengthMm: 200}
    pins:
      - {pin: 1, net: V5V, currentA: 0.3}
      - {pin: 2, net: GND}
      - {pin: 3, net: I2C_SDA}
      - {pin: 4, net: I2C_SCL}
```

| Field | Meaning |
|-------|---------|
| `layout` | Where the KiCad files are (below). Defaults: one board → `single`; several boards with `projectDir` → `projects`; otherwise `kikit` |
| `boards[].id` | Short id used everywhere: `bom-targets.yaml` `boards:`, `[board-id]` tags in the design log, `--board` on steps |
| `boards[].blocks[].ics` | MPN intent. An entry is an MPN, or `{mpn, research: false}` for parts that need a datasheet but no research pack |
| `boards[].blocks[].connectors` | On-board connectors that are not part of an interconnect |
| `interconnects[]` | One entry per cable or board-to-board joint. Both ends name a board and connector ref; `mpn` is filled in at IC intake |
| `pins[].toPin` | Pin number on the `to` end when the cable does not map pin to pin |
| `pins[].fromNet` / `toNet` | Per-end net names when they differ (e.g. `UI2_SDA` on the shield, `I2C_SDA` on the satellite) |
| `wiredAtRoot: false` | KiKit: this cable is not drawn on the root sheet (see "Several copies of one board"); its nets are compared by name |

Block ids must be unique across the project. Prefix them with the board id.

Everything else is shared across boards:

- **`bom-targets.yaml`:** one entry per distinct part, with `boards:` listing every board it is on (`[shield, {board: ui, qty: 2}]`). A legacy `block:` still resolves to its board.
- **`datasheets/`, `research/<MPN>/`:** per part. A part used on three boards is extracted and researched once.
- **`design-log/`:** one log. Tag one-board entries `[board-id]`.

## Layouts

### `single`

One board, one KiCad project. The default.

### `kikit`: one KiCad project, boards split by KiKit

The workflow [KiKit](https://github.com/yaqwsx/KiKit) recommends for multi-board designs. KiCad has no native support for several boards in one project, so:

- **Schematic:** one hierarchical sheet per board under the root (`boards[].sheet`). On board sheets, **use local labels only, with no global labels or global power symbols**, so each board keeps its own nets. Bring each interconnect connector's pins out as hierarchical pins and join the two ends on the root sheet. That wiring stands for the cable.
- **PCB:** every board side by side in one `.kicad_pcb`. Put a `kikit:Board` annotation footprint on each outline with the arrow tip on the Edge.Cuts line, and record its reference in `boards[].kikitRef`.
- **Before ordering:** `kikit-separate` writes `kikit-out/<board>.kicad_pcb` for every board; `kikit-panelize --board <id>` makes a panel.

Its advantage is that one netlist holds every board, so the review can check every cable pin end to end.

### `projects`: one KiCad project per board

For users without KiKit, or boards with separate lifecycles. The metadata folder (the `kicad-assistant.yaml` project target) holds `design.yaml`, `bom-targets.yaml`, `research/`, `datasheets/`, and `design-log/`. Each board's KiCad project lives in a subfolder named by `boards[].projectDir`:

```text
my-product/
  design.yaml  bom-targets.yaml  constraints.md
  datasheets/  research/  design-log/
  design-context/          # generated: <board>/ per board + interconnects.md
  boards/
    shield/shield.kicad_pro
    ui/ui.kicad_pro
```

The user creates the KiCad projects; agents never create `.kicad_*` files. `verify-erc`, `verify-drc`, and `dump-design-context` run once per board, and the interconnect check compares net names across the boards' netlists.

## How the skills use it

| Skill | Multi-board behavior |
|-------|----------------------|
| `/design-consultant` | Splits the product into boards first, then interconnects (with per-pin current, cable drop, protection placement), then blocks and IC intent **on every board**. Never leaves a board as prose |
| `/component-select` IC mode | Starts from `worklist --phase ic`, locks **every** pending part on every board, chooses each interconnect as a mating set, and finishes when nothing is pending |
| `/datasheet-research` | Starts from `worklist --phase datasheet` and `--phase research`, extracts every new PDF with `extract-pending`, writes a pack for every pending part (one subagent per part when there are many), and finishes when nothing is pending |
| `/schematic-draw` | One board at a time; briefs include the board's interconnect connectors and the KiKit label rules |
| `/schematic-review` | ERC on everything, intent diff per board, the interconnect pin check, and a verdict per board |
| `/component-select` passive mode | Groups values across all boards; ratings cover the highest rail any ref sits on |
| `/pcb-layout` | Outlines side by side, `kikit:Board` annotations, `kikit-separate` / `kikit-panelize` |

`--board <id>` narrows any of them when you only want one board.

## The worklist

```bash
uv run python scripts/run_step.py worklist
uv run python scripts/run_step.py worklist --phase research --board ui
uv run python scripts/run_step.py worklist --format yaml
```

```text
project: kiosk  layout: kikit  boards: shield, ui

MPN          kind       boards      phase      lcsc  datasheet               extracted  research  next
IS31FL3236A  ic         ui          ic         —     —                       no         none      /component-select IC mode: ...
TCA9548A     ic         shield, ui  datasheet  C...  datasheets/TCA9548A.pdf no         none      extract-datasheet --pdf ...
LM5060       ic         shield      research   C...  datasheets/lm5060.pdf   yes        partial   /datasheet-research: finish pins.md

interconnect connectors not chosen yet:
  - ic-ui-1 to (ui)

pending: 4 (ic: 1, datasheet: 1, research: 1, interconnect ends: 1)
  shield: 2 parts, 2 pending
  ui: 2 parts, 2 pending
```

It reads `design.yaml`, `bom-targets.yaml`, `datasheets/` (a PDF matches when its name matches the MPN, or via `datasheet:` in the bom entry), `datasheets/extracted/`, and `research/` (a pack is done when `overview.md`, `pins.md`, and `passives-required.md` exist with no `<MPN>` template placeholders). It also prints `design.yaml problems`: duplicate block ids, missing `kikitRef`, interconnects naming unknown boards.

## The interconnect check

`dump-design-context` writes `design-context/interconnects.md`:

- **Pin check:** for every `interconnects[].pins` entry, the net on each end's connector pin. In a `kikit` or `single` layout a correct pin has both ends on the same net (joined at the root sheet). In a `projects` layout, or with `wiredAtRoot: false`, the net names must match `net` (or `fromNet`/`toNet`).
- **Nets crossing boards outside an interconnect:** usually a global label or global power symbol bridging two boards.
- **KiKit only:** global labels and power symbols found on board sheets.

`/schematic-review` turns these into blockers or warnings.

## Several copies of one board

Order quantity is `boards[].qty`. Draw the satellite once. In a KiKit project only one shield port can be wired to that one sheet on the root, so declare one interconnect per port, wire the first at the root, and give the others `wiredAtRoot: false` with `fromNet`/`toNet` so they are checked by name:

```yaml
interconnects:
  - id: ic-ui-1
    from: {board: shield, connector: J3}
    to:   {board: ui, connector: J1}
    pins: [{pin: 3, net: I2C_SDA}]
  - id: ic-ui-2
    wiredAtRoot: false
    from: {board: shield, connector: J4}
    to:   {board: ui, connector: J1}
    pins: [{pin: 3, fromNet: UI2_SDA, toNet: I2C_SDA}]
```

## Moving a single-board project to multi-board

1. Wrap the existing top-level `blocks:` in a `boards:` entry and add `layout:`.
2. Add the other boards and an `interconnects:` entry per cable (`/design-consultant` can do this).
3. Add `boards:` to `bom-targets.yaml` entries (entries with `block:` resolve on their own).
4. Run `worklist` and work down the list.
