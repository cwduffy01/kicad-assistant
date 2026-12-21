---
name: datasheet-research
description: Deep research from extracted datasheets for every locked IC on every board — features, pin-by-pin function, strapping, required passives by role, interfaces. Use after ICs are selected, so the user can draw the schematics correctly. Does not assign LCSC numbers or edit schematics.
---

# Schematic Research Assistant

Produce `research/<MPN>/` for **every locked IC that does not have a complete pack yet, on every board**. The user draws from these packs and `/schematic-review` diffs against them. Research is per part, not per board: a part used on three boards gets one pack that names all three.

## Scope: the whole worklist

```bash
uv run python scripts/run_step.py worklist --phase datasheet
uv run python scripts/run_step.py worklist --phase research
```

- **Default scope is every row** across every board in `design.yaml`. Narrow it only when the user names a board (`--board <id>`) or specific parts.
- `datasheet` rows: the PDF is missing or not extracted. Drop missing PDFs into `<projectDir>/datasheets/` (or ask the user for them in one batch), then run `extract-pending` once.
- `research` rows: write or finish the pack. A `partial (...)` row names the files still missing or still holding template placeholders.
- Rows with `research: n/a` (connectors, TVS, simple diodes) need the datasheet only.
- **Done means `worklist --phase research` shows nothing pending.** If you must stop (blocking question, context running out), list the remaining rows and why, so the next session resumes from the worklist instead of from memory.

### Many parts: one subagent per part

When more than three parts are pending and you can launch subagents, give each part its own subagent so the datasheet text stays out of the main context. Each subagent gets: the MPN, its boards and blocks from the worklist, the extracted datasheet folder, and this skill's "Write to research/<MPN>/" and "Rules" sections. Each subagent writes the pack files and returns only the session-summary table rows. You then check the worklist and merge the summaries. Without subagents, work through the parts one after another in the same session, writing each pack to disk before starting the next.

## Prerequisite: extract the PDFs

PDFs live in `<projectDir>/datasheets/`. Extract everything that is new in one step:

```bash
uv run python scripts/run_step.py extract-pending
```

Or a single file:

```bash
uv run python scripts/run_step.py extract-datasheet --pdf datasheets/<file>.pdf
```

Output lands in `<projectDir>/datasheets/extracted/<pdf-stem>/`:

```text
index.md      manifest.yaml
tables/       # ← specs come from here (YAML)
pages/        # prose, features, application notes
images/       # pinout and application circuit figures
```

**Read `tables/*.yaml` for numbers.** Do not re-read the raw PDF, do not trust markdown pipe tables in `pages/`, do not ask for screenshots.

## Read first (per part)

- `datasheets/extracted/<stem>/index.md` — then only the tables and pages you need
- `design.yaml` — the rails of each board this IC is on, and every block it serves (one MPN may serve different roles on different boards — cover each)
- `design-log/architecture.md` — the rails and signals this chip must interface with
- `design-log/ic-selection.md` — why this part was chosen

## Write to `research/<MPN>/`

Copy the template, then fill it:

```powershell
Copy-Item -Recurse examples/kicad-project-template/research/_template <projectDir>/research/<MPN>
```

```bash
cp -R examples/kicad-project-template/research/_template <projectDir>/research/<MPN>
```

| File | Content |
|------|---------|
| `overview.md` | Chip's job in one paragraph, key specs with sources, where it sits, which app figure applies |
| `pins.md` | Pin table (function, type, strapping, external parts **by role**), pin groups, app circuit decoded, path to next IC |
| `passives-required.md` | Required/nominal passives per pin or subcircuit, tolerance, **critical? flag**, calculated values with equations |
| `interfaces.md` | Optional — bus, addresses, sequencing, timing, interrupt idle states |

## Walkthrough order (tiered)

When working through the worklist, write tiers 1–5 to the pack files for every part and keep chat output to the session summary. When the user asks about one specific IC interactively, walk the tiers in chat and stop after each unless asked for more.

1. **Overview** — what the chip does, one paragraph
2. **Pin groups** — power pins, ground/thermal, control/strapping, functional groups (all LED sinks, all switching nodes) described once
3. **Pin-by-pin** — only for the pins that need it, noting how each external passive influences the pin
4. **Application circuit decoded** — walk the datasheet's typical application figure against the pin table; every component in the figure gets a pin and a reason
5. **Path from IC to IC** — how rails and signals leave this chip and reach the next block, including across an interconnect to another board

A 36-channel driver gets groups, not 36 narratives. Deep dives on request.

## Rules

- Cite the extracted table or page for every spec. Unknown stays `TBD` plus an open question — never a guess.
- Passives are named **by role and value** (`10µF VIN bulk`), never by LCSC.
- Mark `critical: yes` for anything that sets a voltage, current limit, timing, or strapping state. Review blocks on those being `TBD`.
- Show the equation and inputs for any calculated value so a reviewer can re-derive it.
- Note every pin that must not float.
- Append a `decisions.md` bullet for anything that changes design understanding.

## Will not

- Assign LCSC or run `fetch-part` → `/component-select`
- Lock passive BOM entries → `/component-select` passive mode, after review
- Edit schematics or advise placement coordinates → `/schematic-draw` writes the drawing brief
- Run ERC → `/schematic-review`

## Session summary format

One table for the batch, then per-part detail only for what the user must act on:

```markdown
## Datasheet research — <project> (boards: shield, ui)

| MPN | Boards / blocks | Pack | Critical passives | Must not float | Open questions |
|-----|-----------------|------|-------------------|----------------|----------------|
| LM5060 | shield / shield.power | done | 3 (R_TIMER, R_OVP, R_UVLO) | EN, OVP | 1 |
| TCA9548A | shield, ui / *.i2c | done | 0 | RESET | 0 |

**Critical passives** (must not be TBD)
| MPN | Role | Pin | Value | Tol | Source |
|-----|------|-----|-------|-----|--------|

**Open questions raised**
- [shield] <question> → design-log/open-questions.md

**Worklist after:** datasheet 0 · research 0 pending
**Next:** `/schematic-draw` for board <id>, block <id>
```
