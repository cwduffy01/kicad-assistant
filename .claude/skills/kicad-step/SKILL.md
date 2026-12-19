---
name: kicad-step
description: Execute a single cataloged KiCad operation via run_step.py. Use when the user asks to extract a datasheet, dump design context, fetch a part, draw an outline, test IPC, or run a specific named action. Do not explore kipy or MCP for steps listed in steps.yaml.
---

# KiCad Step Runner

## Rule: one step = one command

Never grep kipy, read API docs, or run ERC/DRC unless the step id is `verify-erc`, `verify-drc`, or `verify-all`, or the user explicitly asks to verify.

```powershell
uv run python scripts/run_step.py <step-id> [--project my-board] [--project-dir C:/path/to/my-board] [--lcsc-id C80200] [--board <id>]
```

`--board` narrows a step to one board of a multi-board project (`design.yaml` `boards:`); without it, steps cover every board.

Project path comes from `activeProject` in `kicad-assistant.yaml` unless `--project` or `--project-dir` is passed.

List steps: `uv run python scripts/run_step.py --list`

## Step ids

| Id | When | Role |
|----|------|------|
| `worklist` | Pending IC / datasheet / research work for every part on every board — `--phase`, `--board`, `--format yaml` optional | `/component-select`, `/datasheet-research` |
| `extract-datasheet` | PDF → `<project>/datasheets/extracted/<stem>/` — requires `--pdf` | `/datasheet-research` |
| `extract-pending` | Extract every PDF in `datasheets/` that has no current extraction | `/component-select`, `/datasheet-research` |
| `fetch-part` | Import LCSC part — requires `--lcsc-id` | `/component-select` |
| `fix-symbol-lib` | After `fetch-part` | `/component-select` |
| `dump-design-context` | Export as-built schematic context to `<project>/design-context/`, with per-board tags and the interconnect pin check | `/schematic-review` |
| `verify-erc` | Schematic ERC — required in a formal review | `/schematic-review`, `/design-verify` |
| `verify-drc` | PCB DRC (board must be saved first) — optional in schematic phase | `/design-verify` |
| `verify-all` | User explicitly wants both | `/design-verify` |
| `draw-board-outline` | Board outline(s) on Edge.Cuts — side by side per board in a KiKit project — PCB phase | `/pcb-layout` |
| `kikit-separate` | `layout: kikit` — split the multi-board PCB into `kikit-out/<board>.kicad_pcb` | `/pcb-layout` |
| `kikit-panelize` | `layout: kikit` — panelize one board; requires `--board`, optional `--config`, `--panel-layout` | `/pcb-layout` |
| `test-ipc` | Confirm KiCad IPC + PCB editor connection — PCB phase | — |

Full catalog: [steps.yaml](../../../steps.yaml)

## Retired

`run-block` is retired (`retiredSteps:` in steps.yaml). Agents no longer generate schematic content — the user draws. Use `/schematic-draw` for a drawing brief and `/schematic-review` to check the result.

## On failure

If an IPC step fails, tell the user to open the PCB Editor and enable IPC. Do not chain `test-ipc` + `draw-board-outline` + `verify-drc` unless asked.

## Adding new steps

Add an entry to `steps.yaml` and implement the script. Do not inline kipy in chat.
