# Reviews

One file per formal schematic review: `<YYYY-MM-DD>.md` (add `-2` for a second pass the same day).

Written by `/schematic-review`. Every report includes ERC output — a review without ERC is incomplete.

## Report template

```markdown
# Schematic review — YYYY-MM-DD

- **Schematic:** <root .kicad_sch>, saved <mtime>
- **Context dump:** design-context/manifest.yaml generatedAt <timestamp>
- **Scope:** all boards | board <id> | block <id> | sheet <name>
- **Layout:** single | kikit | projects

## ERC

- Errors: N | Warnings: N
| Severity | Rule | Ref / net | Verdict |
|----------|------|-----------|---------|
| error | pin_not_connected | U1.PG | fix — needs pull-up |

## Intent diff

| Expected (source) | As-built | Verdict |
|-------------------|----------|---------|
| V3V3 from buck-boost (architecture.md) | matches | ok |

## Passive value audit

| Ref | Value | Critical? | Verdict |
|-----|-------|-----------|---------|
| R7 | TBD | yes — feedback divider | blocker |

## Interconnects (multi-board)

From `design-context/interconnects.md`.

| Interconnect | Pin | Expected | From net | To net | Verdict |
|--------------|-----|----------|----------|--------|---------|
| ic-main-ui | J3.3 → J1.3 | I2C_SDA | `/I2C_SDA` | `/I2C_SDA` | ok |

- Nets crossing boards outside an interconnect: …
- KiKit only — global labels / power symbols on board sheets: …
- Connector rating and cable drop vs `architecture.md`: …

## Connectivity

- Power pins / GND: …
- PWR_FLAG on sources: …
- Pull-ups: …
- Net naming vs constraints.md: …

## Gate

- [ ] Topology approved
- [ ] ERC clean or waived with rationale
- [ ] All passives have values
- [ ] Critical passives match research
- [ ] Interconnect pins ok on every board pair (multi-board)

**Verdict:** pass → passive finalize | blocked (list blockers)
```
