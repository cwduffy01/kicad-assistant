"""List pending part work across every board in the project.

Reads design.yaml (boards, blocks, interconnects), bom-targets.yaml,
datasheets/ and research/, and prints one row per distinct MPN with what is
still missing. Skills start from this list and are done when their phase has
no pending rows.

Phases:
  ic         IC / connector not yet locked in bom-targets.yaml (LCSC + fetch-part)
  datasheet  locked, but the datasheet PDF is missing or not extracted
  research   extracted, but research/<MPN>/ is missing or incomplete
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

from board_model import (
    DesignModel,
    loadBom,
    loadDesign,
    namesMatch,
    normalizePartName,
    partBoards,
    partIntents,
    unchosenInterconnectEnds,
    validate,
)
from kicad_assistant_config import addProjectArgs, resolveProjectDir

RESEARCH_FILES = ("overview.md", "pins.md", "passives-required.md")
TEMPLATE_MARKER = "<MPN>"
PHASES = ("ic", "datasheet", "research")


@dataclass
class WorkItem:
    mpn: str
    kind: str = "ic"
    boards: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    research: bool = True
    status: str = ""
    lcsc: str = ""
    datasheet: str = ""
    extracted: bool = False
    researchState: str = "none"
    missingResearch: list[str] = field(default_factory=list)

    @property
    def locked(self) -> bool:
        return self.status == "ic-locked"

    @property
    def phase(self) -> str:
        if not self.locked:
            return "ic"
        if not self.datasheet or not self.extracted:
            return "datasheet"
        if self.research and self.researchState != "done":
            return "research"
        return "done"

    @property
    def nextAction(self) -> str:
        phase = self.phase
        if phase == "ic":
            return "/component-select IC mode: LCSC, fetch-part, bom-targets ic-locked"
        if phase == "datasheet":
            if not self.datasheet:
                return "add PDF to datasheets/, then extract-datasheet"
            return f"extract-datasheet --pdf {self.datasheet}"
        if phase == "research":
            if self.researchState == "none":
                return "/datasheet-research: write research pack"
            return f"/datasheet-research: finish {', '.join(self.missingResearch)}"
        return "—"


def _addUnique(values: list[str], value: str) -> None:
    if value and value not in values:
        values.append(value)


CONNECTOR_WORDS = ("connector", "header", "jst", "socket", "receptacle")


def findBomPart(bom: list[dict[str, Any]], mpn: str) -> Optional[dict[str, Any]]:
    """Exact MPN/symbol match first, then a fuzzy one (TMP102 ↔ TMP102AIDRLR) among IC entries."""
    key = normalizePartName(mpn)
    for part in bom:
        for field_ in ("mpn", "symbol"):
            if part.get(field_) and normalizePartName(str(part[field_])) == key:
                return part
    for part in bom:
        if part.get("status") in ("value-only", "passive-locked"):
            continue
        for field_ in ("mpn", "symbol"):
            if part.get(field_) and namesMatch(str(part[field_]), mpn):
                return part
    return None


def bomKind(part: dict[str, Any]) -> str:
    if part.get("kind"):
        return str(part["kind"])
    text = f"{part.get('role', '')} {part.get('symbol', '')}".lower()
    return "connector" if any(word in text for word in CONNECTOR_WORDS) else "ic"


def findDatasheet(projectDir: Path, mpn: str, part: Optional[dict[str, Any]]) -> str:
    datasheetsDir = projectDir / "datasheets"
    if part and part.get("datasheet"):
        declared = str(part["datasheet"])
        candidate = projectDir / declared
        if candidate.is_file():
            return declared
        candidate = datasheetsDir / declared
        if candidate.is_file():
            return f"datasheets/{declared}"
    if not datasheetsDir.is_dir():
        return ""
    names = [mpn]
    if part and part.get("symbol"):
        names.append(str(part["symbol"]))
    for pdf in sorted(datasheetsDir.glob("*.pdf")):
        if any(namesMatch(pdf.stem, name) for name in names):
            return f"datasheets/{pdf.name}"
    return ""


def isExtracted(projectDir: Path, datasheet: str) -> bool:
    if not datasheet:
        return False
    stem = Path(datasheet).stem
    return (projectDir / "datasheets" / "extracted" / stem / "manifest.yaml").is_file()


def researchState(projectDir: Path, mpn: str, part: Optional[dict[str, Any]]) -> tuple[str, list[str]]:
    researchDir = projectDir / "research"
    if not researchDir.is_dir():
        return "none", list(RESEARCH_FILES)
    names = [mpn]
    if part and part.get("symbol"):
        names.append(str(part["symbol"]))
    folder: Optional[Path] = None
    for candidate in sorted(researchDir.iterdir()):
        if candidate.is_dir() and not candidate.name.startswith("_") and any(namesMatch(candidate.name, n) for n in names):
            folder = candidate
            break
    if folder is None:
        return "none", list(RESEARCH_FILES)
    missing: list[str] = []
    for name in RESEARCH_FILES:
        path = folder / name
        if not path.is_file() or TEMPLATE_MARKER in path.read_text(encoding="utf-8", errors="replace"):
            missing.append(name)
    if not missing:
        return "done", []
    if len(missing) == len(RESEARCH_FILES):
        return "none", missing
    return "partial", missing


def buildWorklist(projectDir: Path, model: Optional[DesignModel] = None) -> tuple[DesignModel, list[WorkItem]]:
    model = model or loadDesign(projectDir)
    bom = loadBom(projectDir)
    items: dict[str, WorkItem] = {}

    for intent in partIntents(model):
        key = normalizePartName(intent.mpn)
        item = items.setdefault(key, WorkItem(mpn=intent.mpn, kind=intent.kind, research=False))
        for board in intent.board.split(" + "):
            _addUnique(item.boards, board)
        _addUnique(item.sources, intent.source)
        item.research = item.research or intent.research
        if intent.kind == "ic":
            item.kind = "ic"

    matched: set[int] = set()
    for item in items.values():
        part = findBomPart(bom, item.mpn)
        if part:
            matched.add(id(part))
            if part.get("mpn"):
                item.mpn = str(part["mpn"])  # the locked, full MPN beats the intent shorthand
            item.status = str(part.get("status") or "")
            item.lcsc = str(part.get("lcsc") or "")
            for board in partBoards(part, model):
                _addUnique(item.boards, board)
            if "research" in part:
                item.research = bool(part["research"])

    # Locked parts that design.yaml does not mention still need datasheets and research.
    for part in bom:
        mpn = str(part.get("mpn") or part.get("symbol") or "")
        if part.get("status") != "ic-locked" or not mpn or id(part) in matched:
            continue
        kind = bomKind(part)
        item = WorkItem(
            mpn=mpn,
            kind=kind,
            research=bool(part.get("research", kind == "ic")),
            status="ic-locked",
            lcsc=str(part.get("lcsc") or ""),
        )
        _addUnique(item.sources, str(part.get("block") or "bom-targets"))
        for board in partBoards(part, model):
            _addUnique(item.boards, board)
        items[normalizePartName(mpn)] = item

    for item in items.values():
        part = findBomPart(bom, item.mpn)
        item.datasheet = findDatasheet(projectDir, item.mpn, part)
        item.extracted = isExtracted(projectDir, item.datasheet)
        if item.research:
            item.researchState, item.missingResearch = researchState(projectDir, item.mpn, part)
        else:
            item.researchState = "n/a"

    ordered = sorted(items.values(), key=lambda it: (PHASES.index(it.phase) if it.phase in PHASES else 9, it.mpn))
    return model, ordered


def filterItems(items: list[WorkItem], board: Optional[str], phase: Optional[str]) -> list[WorkItem]:
    selected = items
    if board:
        selected = [item for item in selected if board in item.boards]
    if phase and phase != "all":
        selected = [item for item in selected if item.phase == phase]
    return selected


def renderTable(
    model: DesignModel,
    items: list[WorkItem],
    problems: list[str],
    unchosen: list[tuple[str, str, str]],
    boards: Optional[list[str]] = None,
) -> str:
    lines = [
        f"project: {model.name}  layout: {model.layout}  boards: {', '.join(model.boardIds())}",
        "",
    ]
    if problems:
        lines.append("design.yaml problems:")
        lines.extend(f"  - {problem}" for problem in problems)
        lines.append("")

    headers = ["MPN", "kind", "boards", "phase", "lcsc", "datasheet", "extracted", "research", "next"]
    rows = []
    for item in items:
        rows.append(
            [
                item.mpn,
                item.kind,
                ", ".join(item.boards) or "?",
                item.phase,
                item.lcsc or ("—" if not item.locked else "off-JLC"),
                item.datasheet or "—",
                "yes" if item.extracted else "no",
                item.researchState if item.researchState != "partial" else f"partial ({', '.join(item.missingResearch)})",
                item.nextAction,
            ]
        )
    widths = [max(len(str(value)) for value in [header, *[row[i] for row in rows]]) for i, header in enumerate(headers)]
    widths[-1] = len(headers[-1])  # don't pad the last column
    lines.append("  ".join(header.ljust(widths[i]) for i, header in enumerate(headers)).rstrip())
    for row in rows:
        lines.append("  ".join(str(value).ljust(widths[i]) for i, value in enumerate(row)).rstrip())
    if not rows:
        lines.append("(no parts)")

    if unchosen:
        lines.extend(["", "interconnect connectors not chosen yet:"])
        lines.extend(f"  - {itemId} {side} ({board})" for itemId, side, board in unchosen)

    lines.append("")
    counts = {phase: sum(1 for item in items if item.phase == phase) for phase in PHASES}
    pending = sum(counts.values()) + len(unchosen)
    summary = ", ".join(f"{phase}: {count}" for phase, count in counts.items())
    lines.append(f"pending: {pending} ({summary}, interconnect ends: {len(unchosen)})")
    for board in boards or model.boardIds():
        boardItems = [item for item in items if board in item.boards]
        boardPending = sum(1 for item in boardItems if item.phase != "done")
        lines.append(f"  {board}: {len(boardItems)} parts, {boardPending} pending")
    return "\n".join(lines) + "\n"


def renderYaml(model: DesignModel, items: list[WorkItem], problems: list[str], unchosen: list[tuple[str, str, str]]) -> str:
    data = {
        "project": model.name,
        "layout": model.layout,
        "boards": model.boardIds(),
        "problems": problems,
        "items": [
            {
                "mpn": item.mpn,
                "kind": item.kind,
                "boards": item.boards,
                "sources": item.sources,
                "phase": item.phase,
                "status": item.status or None,
                "lcsc": item.lcsc or None,
                "datasheet": item.datasheet or None,
                "extracted": item.extracted,
                "research": item.researchState,
                "missingResearch": item.missingResearch,
                "next": item.nextAction,
            }
            for item in items
        ],
        "unchosenInterconnectEnds": [
            {"interconnect": itemId, "side": side, "board": board} for itemId, side, board in unchosen
        ],
    }
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    addProjectArgs(parser)
    parser.add_argument("--board", help="Only parts used on this board")
    parser.add_argument("--phase", choices=[*PHASES, "done", "all"], default="all", help="Only parts in this phase")
    parser.add_argument("--format", choices=["table", "yaml"], default="table")
    args = parser.parse_args()

    try:
        projectDir = resolveProjectDir(args.project_dir, args.project)
        model, items = buildWorklist(projectDir)
    except (FileNotFoundError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    if args.board and model.board(args.board) is None:
        print(f"ERROR: unknown board '{args.board}'. Boards: {', '.join(model.boardIds())}", file=sys.stderr)
        return 2
    problems = validate(model)
    unchosen = [end for end in unchosenInterconnectEnds(model) if not args.board or end[2] == args.board]
    if args.phase not in ("all", "ic"):
        unchosen = []
    selected = filterItems(items, args.board, args.phase)

    if args.format == "yaml":
        sys.stdout.write(renderYaml(model, selected, problems, unchosen))
    else:
        sys.stdout.write(renderTable(model, selected, problems, unchosen, [args.board] if args.board else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
