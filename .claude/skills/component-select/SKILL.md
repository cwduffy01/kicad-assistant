---
name: component-select
description: Part sourcing and library management in two modes — IC intake (LCSC + fetch-part for ICs after design consultation) and passive finalize (LCSC for passives only after schematic review). Use when assigning LCSC numbers, importing symbols, or updating bom-targets.yaml.
---

# Component Selection

Two modes with a **hard gate** between them. State which mode you are in before doing anything.

| Mode | Entry condition | Scope |
|------|-----------------|-------|
| **A — IC intake** | `/design-consultant` locked IC intent per block | ICs and electromechanical parts only |
| **B — Passive finalize** | `/schematic-review` signed off | Passives only |

**Never assign passive LCSC numbers in mode A.** While the user is drawing, passives carry a value field and nothing else.

## Scope: every part on every board

`design.yaml` may describe several boards (`boards:`) joined by cables (`interconnects:`). **Your scope is every board** unless the user names one board, block, or part. Do not stop after the main board and wait to be asked for the next.

1. Start from the worklist. It reads `design.yaml`, `bom-targets.yaml`, `datasheets/`, and `research/`:

   ```bash
   uv run python scripts/run_step.py worklist --phase ic
   ```

   Add `--board <id>` only when the user narrowed the scope. If it prints `design.yaml problems`, report them before selecting anything.
2. Work through **every** row. A part shared by several boards is one row and one selection.
3. Finish by running the worklist again. The session is done when `--phase ic` shows nothing pending, including `interconnect connectors not chosen yet`. If you must stop early (a blocking question, context running out), list the rows left and why.

Single-board projects work the same way; the worklist simply shows one board.

## Shared: library lookup

Use the path from `kicad-assistant.yaml` (`symbolLibrary.path`):

```bash
rg 'BQ25895|C80200' <symbolLibrary.path>/global.kicad_sym
```

Symbol names are usually the manufacturer MPN, not the LCSC ID.

## Shared: JLC lookup

Konnect, read-only (`/konnect`): `load_toolset("jlcpcb_parts")`, then `search_jlcpcb_parts` / `get_jlcpcb_part`. One-time `download_jlcpcb_database`.

Check: stock, package, basic vs extended, price at build quantity.

## Shared: import

```powershell
uv run python scripts/run_step.py fetch-part --lcsc-id C80200
```

Symbol repair runs automatically (`fix-symbol-lib`). Set the schematic footprint field to `global:<footprint_name>`.

---

## Mode A — IC intake

**Entry:** `design.yaml` `boards[].blocks[].ics` (or legacy top-level `blocks[].ics`) has MPN intent, or the user names an IC.

For each worklist row in phase `ic`:

1. Read `bom-targets.yaml` — reuse a listed part if it fits.
2. Search the symbol library for the MPN.
3. Verify against the datasheet before committing — supply range and absolute max, package availability, control interface, thermal pad:
   - Run `extract-datasheet` if `datasheets/extracted/<stem>/` is missing or stale
   - Read `tables/*.yaml` for specs; `pages/*.md` for prose
   - Do not guess a critical spec — cite the section or ask
4. JLC check: stock and package match the design's assembly constraints.
5. `fetch-part` if not in the library.
6. Write `bom-targets.yaml` entry with `status: ic-locked` (LCSC required, `null` only when sourcing is deliberately off-JLC — say so in `notes`). Set `boards:` to **every** board the part is on (from the worklist row), with `{board, qty}` when a board uses more than one. Add `research: false` for parts that need a datasheet but no research pack (TVS, simple diodes, connectors).
7. Get the datasheet PDF into `<projectDir>/datasheets/` (name it after the MPN, or set `datasheet:` in the bom entry), then run `extract-pending` once for the whole batch:

   ```bash
   uv run python scripts/run_step.py extract-pending
   ```

8. Append to `design-log/ic-selection.md`: decision, key specs, stock, alternatives rejected, boards.

### Interconnects (multi-board)

Each `design.yaml` `interconnects:` entry is chosen as one **mating set**: the connector on the `from` board, the connector on the `to` board, and the housing and crimps (or one cable assembly).

- Size it from the interconnect's `pins` and `cable`: current per pin with margin, pin count including spare grounds, cable length, locking, and keying.
- Connectors carrying different voltages in the same family must not mate with each other (different pin count, keying, or family).
- Write the chosen MPNs back to `interconnects[].from.mpn`, `to.mpn`, and `cable.parts` in `design.yaml`, and add `bom-targets.yaml` entries with `kind: connector`, `interconnect: <id>`, `research: false`.
- Crimps and housings are often not on JLC; `lcsc: null` with a note is fine for hand-assembled cables.

**Will not:** assign passive LCSC numbers; walk pins (→ `/datasheet-research`).

**Hand off:** `/datasheet-research` for every row that the worklist now shows in phase `research`.

### Report per IC

```markdown
- **MPN**: BQ25895RTWR
- **LCSC**: C80200 (stock 4.2k, extended)
- **Symbol**: global:BQ25895RTWR
- **Footprint**: global:QFN-24_L4.0-W4.0-P0.50-TL-EP2.7
- **Status**: in library | imported via fetch-part
- **Boards / block**: main / input
- **Rationale**: one line, with the spec that decided it
```

### Session summary

Group by board so the user can see nothing was skipped:

```markdown
## IC intake — <project> (boards: shield, ui, power-jack)

| Board | Block | MPN | LCSC | Stock | Library | Datasheet |
|-------|-------|-----|------|-------|---------|-----------|
| shield | shield.power | LM5060 | C... | 1.2k | imported | extracted |
| shield, ui | shield.i2c, ui.i2c | TCA9548A | C... | 8k | in library | extracted |

**Interconnects:** ic-ui — JST PH 4-pin (B4B-PH-K-S both ends, PHR-4 + SPH-002T crimps)
**Worklist after:** ic 0 pending · datasheet N · research N
**Next:** `/datasheet-research` for N parts
```

---

## Mode B — Passive finalize

**Entry gate — verify all of these before touching a single LCSC number:**

- [ ] `design-log/reviews/<date>.md` exists with a pass verdict covering every board being finalized
- [ ] ERC errors fixed or waived with written rationale
- [ ] Every passive on the schematic has a value field
- [ ] Critical values match `research/*/passives-required.md`

If any box fails, stop and hand back to `/schematic-review`.

1. Build the distinct value/package list from `design-context/as-built.yaml` across **every board** (group refs by value — one LCSC per value/package, not per ref). In a `projects` layout read each `design-context/<board>/as-built.yaml`; in other layouts each component carries a `board` field.
2. For each group, apply the rating rules in `constraints.md`: capacitor voltage ≥ 2× the highest rail any ref in the group sits on (on any board), X7R/X5R for decoupling (no Y5V), 1% resistors by default, tighter where research demands.
3. JLC search per group — prefer basic parts, check stock against build quantity.
4. `fetch-part` only if the package/value symbol is missing from the library.
5. Update `bom-targets.yaml` passive entries to `status: passive-locked` with LCSC and `boards:`.
6. Write `design-log/passive-bom.md`: value → LCSC table with refs grouped by board, package, rating notes, and any intentional generics.

**Will not:** re-architect blocks, redo pin walkthroughs, or change values — a value change means going back to `/datasheet-research` or `/design-consultant`.

### Report

```markdown
## Passive finalize — <board>

| Value | Package | Rating | LCSC | Refs | Basic? |
|-------|---------|--------|------|------|--------|

**Imported:** N new symbols via fetch-part
**Intentional generics:** <ref> — reason
**Written:** bom-targets.yaml (passive-locked), design-log/passive-bom.md
```
