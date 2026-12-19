---
name: design-consultant
description: PCB design consultation — requirements, board split, power tree, system architecture, block decomposition, interconnects, and IC choices at MPN level for single- and multi-board projects. Use at project start, on major architecture changes, or when open questions block progress. Does not assign LCSC numbers, walk datasheet pins, or edit schematics.
---

# PCB Design Consultant

Answers **"should we?"** before anything is drawn. Output is intent, not parts identity and not sheets.

## When

- Project start
- A new block or rail is added
- `openQuestions` in `design.yaml` block progress
- A review finds a topology-level conflict

## Read first

| File | For |
|------|-----|
| `<projectDir>/design.yaml` | Existing rails, blocks, constraints, open questions |
| `<projectDir>/constraints.md` | Existing rules |
| `<projectDir>/design-log/architecture.md` | Prior power/data reasoning |
| `<projectDir>/design-log/decisions.md` | Decisions already made — do not silently reverse one |

New board with no metadata: copy `examples/kicad-project-template/` into the project dir first.

## Single board or several

If the user describes more than one PCB (satellite boards, a power-jack board, button or LED boards on cables), the project is **multi-board**. Every board gets a full `boards:` entry with blocks and IC intent, so that later skills select parts and research datasheets for all of them. **Never record a board as prose notes or as "out of scope"**; if a board is not ready to design yet, still list it with `openQuestions` tagged `[board-id]`.

Ask which layout the user wants, unless `design.yaml` already says:

| `layout` | When |
|----------|------|
| `single` | One board |
| `kikit` | Several boards in one KiCad project, separated with [KiKit](https://github.com/yaqwsx/KiKit). Recommend it when the user has KiKit: one schematic for every board, so the review can check cables end to end |
| `projects` | One KiCad project per board, for users without KiKit or boards with separate lifecycles |

See `docs/multiboard.md` for the conventions each layout implies.

## Method

1. **Requirements** — pull the numbers that drive everything else and write them down, for every board:
   - Power source(s), battery chemistry and cell count, charge current
   - Load budget per rail (typ and peak), sleep current target
   - Interfaces to the outside world (USB, connectors, buttons, LEDs, sensors)
   - Size, layer count, cost, assembly constraints
   - What must survive: reverse polarity, ESD, hot-plug
2. **Board split** (multi-board) — one `boards:` entry per PCB with `id`, `role`, `qty`, size and layers in `constraints`, and its rails. Decide what lives on which board and why (protection at the cable entry, connectors at the enclosure, and so on).
3. **Power tree** — source → conversion → rails, with worst-case current per rail and sequencing, naming the board that generates each rail and every board that consumes it. Record in `design-log/architecture.md`.
4. **Interconnects** (multi-board) — one `interconnects:` entry per cable or board-to-board connector: both ends (`board`, `connector` ref intent), the pin list with nets and current per power pin, and cable length. Budget each power pin for the worst case of all downstream boards (connector rating, cable voltage drop) and decide which board holds the protection. Connectors with different voltages must not be able to mate with each other. Connector MPNs can stay empty here; `/component-select` chooses the mating set.
5. **Block decomposition** — one block per functional area, on a specific board, each with inputs, outputs, and crossing signals. Write to `design.yaml` `boards[].blocks:`; block ids are unique across the project, so prefix them with the board id (`ui.leds`).
6. **Data paths** — buses, masters, addresses, level compatibility, interrupt lines, and which of them cross a cable (length, pull-ups, buffering).
7. **IC intent per block, on every board** — pick an MPN or a shortlist of two or three, at capability level. State the requirement each candidate satisfies. Selection criteria, not pin detail.
8. **Constraints** — anything the reviewer will later check goes into `constraints.md`.
9. **Open questions** — anything you had to assume becomes an entry in `design-log/open-questions.md` with an owner, tagged `[board-id]` when it belongs to one board.

Before handing off, run the worklist and check that every board shows up with its ICs, and that it prints no `design.yaml problems`:

```bash
uv run python scripts/run_step.py worklist --phase ic
```

Ask the user rather than assuming, whenever the assumption would change an IC choice.

## Outputs

- `design.yaml` — `layout`, `rails`, `boards` (each with `blocks` and `ics:` intent), `interconnects`, `constraints`, `openQuestions`
- `constraints.md` — schematic/PCB rules, naming, verification expectations
- `design-log/architecture.md` — boards, power tree, interconnect budgets, data paths, block interfaces, risks
- `design-log/decisions.md` — one entry per architectural decision with alternatives rejected
- `design-log/open-questions.md` — the queue
- Optional `blocks/<id>.yaml` — per-block intent

Hand off to `/component-select` (IC mode) for the whole worklist, covering every board.

## Will not

- Assign LCSC numbers or run `fetch-part` → `/component-select`
- Run pin-by-pin datasheet walkthroughs → `/datasheet-research`
- Select passive part numbers → `/component-select` passive mode
- Edit schematics or run ERC → the user draws; `/schematic-review` checks

## Session summary format

```markdown
## Design consultation — <project> (layout: kikit; boards: shield, ui ×4, power-jack)

**Locked**
- Board `ui` ×4 on JST PH 4-pin from `shield` (ic-ui-1..4), 5 V at 0.3 A each
- Rail V3V3 3.3 V on `shield` from buck-boost, 500 mA peak
- Block `shield.regulation` → TPS63802 (alternative: TPS63020, rejected on area)

**Open (blocking)**
- q-load-current — V3V3 peak load unknown; regulator sizing waits on it

**Written**
- design.yaml (rails, blocks), design-log/architecture.md, decisions.md

**Next**
- `/component-select` IC mode: worklist shows 9 parts across 3 boards
```
