"""Board model: read design.yaml and bom-targets.yaml as one or more boards.

A project is a set of boards. A single-board project is one board, so every
consumer (worklist, design context, ERC, KiKit steps) works the same way for
both.

design.yaml shapes understood:

  Multi-board (preferred when there is more than one PCB):
    layout: kikit | projects | single
    boards:
      - id: shield
        blocks: [{id: shield.power, ics: [LM5060]}]
    interconnects: [...]

  Legacy single board (no `boards:` key):
    name: my-board
    blocks: [{id: power, ics: [TPS63802]}]

The legacy shape becomes one board whose id is `name` (or `main`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

LAYOUTS = ("single", "kikit", "projects")
DEFAULT_BOARD_ID = "main"


@dataclass
class Board:
    id: str
    role: str = "main"
    qty: int = 1
    description: str = ""
    sheet: str = ""          # kikit: hierarchical sheet name or file for this board
    kikitRef: str = ""       # kikit: reference of the kikit:Board annotation (e.g. B1)
    projectDir: str = ""     # projects: KiCad project folder, relative to the metadata root
    rails: list[str] = field(default_factory=list)
    blocks: list[dict[str, Any]] = field(default_factory=list)
    constraints: dict[str, Any] = field(default_factory=dict)


@dataclass
class DesignModel:
    name: str
    layout: str
    boards: list[Board]
    interconnects: list[dict[str, Any]]
    legacy: bool
    raw: dict[str, Any]

    @property
    def isMultiBoard(self) -> bool:
        return len(self.boards) > 1

    def boardIds(self) -> list[str]:
        return [board.id for board in self.boards]

    def board(self, boardId: str) -> Optional[Board]:
        for board in self.boards:
            if board.id == boardId:
                return board
        return None

    def blockBoard(self, blockId: str) -> Optional[str]:
        for board in self.boards:
            for block in board.blocks:
                if str(block.get("id", "")) == blockId:
                    return board.id
        return None


def _railNames(raw: Any) -> list[str]:
    names: list[str] = []
    if not isinstance(raw, list):
        return names
    for rail in raw:
        if isinstance(rail, dict) and rail.get("name"):
            names.append(str(rail["name"]))
        elif isinstance(rail, str):
            names.append(rail)
    return names


def _blocks(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    blocks: list[dict[str, Any]] = []
    for block in raw:
        if isinstance(block, dict):
            blocks.append(block)
        elif isinstance(block, str):
            blocks.append({"id": block})
    return blocks


def _parseBoard(raw: dict[str, Any], index: int) -> Board:
    return Board(
        id=str(raw.get("id") or f"board{index + 1}"),
        role=str(raw.get("role") or ("main" if index == 0 else "satellite")),
        qty=int(raw.get("qty") or 1),
        description=str(raw.get("description") or ""),
        sheet=str(raw.get("sheet") or ""),
        kikitRef=str(raw.get("kikitRef") or ""),
        projectDir=str(raw.get("projectDir") or ""),
        rails=_railNames(raw.get("rails")),
        blocks=_blocks(raw.get("blocks")),
        constraints=raw.get("constraints") if isinstance(raw.get("constraints"), dict) else {},
    )


def modelFromDict(raw: dict[str, Any]) -> DesignModel:
    name = str(raw.get("name") or DEFAULT_BOARD_ID)
    interconnects = [item for item in raw.get("interconnects") or [] if isinstance(item, dict)]
    rawBoards = raw.get("boards")

    if isinstance(rawBoards, list) and rawBoards:
        boards = [_parseBoard(item, index) for index, item in enumerate(rawBoards) if isinstance(item, dict)]
        layout = str(raw.get("layout") or "")
        if not layout:
            if len(boards) <= 1:
                layout = "single"
            elif any(board.projectDir for board in boards):
                layout = "projects"
            else:
                layout = "kikit"
        return DesignModel(name, layout, boards, interconnects, legacy=False, raw=raw)

    board = Board(
        id=str(raw.get("name") or DEFAULT_BOARD_ID),
        description=str(raw.get("description") or ""),
        rails=_railNames(raw.get("rails")),
        blocks=_blocks(raw.get("blocks")),
        constraints=raw.get("constraints") if isinstance(raw.get("constraints"), dict) else {},
    )
    return DesignModel(name, str(raw.get("layout") or "single"), [board], interconnects, legacy=True, raw=raw)


def readYaml(path: Path) -> Any:
    """Parse a project YAML file; raise ValueError naming the file and line on bad syntax."""
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f" line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        problem = getattr(error, "problem", None) or str(error)
        raise ValueError(
            f"{path}{where}: invalid YAML ({problem}). Quote values that contain ': ' or start with special characters."
        ) from error


def loadDesign(projectDir: Path) -> DesignModel:
    path = projectDir / "design.yaml"
    if not path.is_file():
        return modelFromDict({"name": projectDir.name})
    data = readYaml(path)
    return modelFromDict(data if isinstance(data, dict) else {})


def validate(model: DesignModel) -> list[str]:
    """Return human-readable problems with the board model. Empty list means OK."""
    problems: list[str] = []
    if model.layout not in LAYOUTS:
        problems.append(f"layout '{model.layout}' is not one of {', '.join(LAYOUTS)}")

    seenBoards: set[str] = set()
    seenBlocks: dict[str, str] = {}
    for board in model.boards:
        if board.id in seenBoards:
            problems.append(f"duplicate board id '{board.id}'")
        seenBoards.add(board.id)
        for block in board.blocks:
            blockId = str(block.get("id", ""))
            if not blockId:
                problems.append(f"board '{board.id}' has a block without an id")
                continue
            if blockId in seenBlocks:
                problems.append(
                    f"block id '{blockId}' is used on boards '{seenBlocks[blockId]}' and '{board.id}' — "
                    "block ids must be unique across the project (prefix with the board id)"
                )
            seenBlocks[blockId] = board.id
        if model.layout == "projects" and not board.projectDir:
            problems.append(f"layout is 'projects' but board '{board.id}' has no projectDir")
        if model.layout == "kikit" and model.isMultiBoard:
            if not board.kikitRef:
                problems.append(f"board '{board.id}' has no kikitRef (kikit:Board annotation reference)")
            if not board.sheet:
                problems.append(f"board '{board.id}' has no sheet (its hierarchical sheet name or file)")

    if model.layout == "single" and model.isMultiBoard:
        problems.append("layout is 'single' but design.yaml lists more than one board — use 'kikit' or 'projects'")

    for item in model.interconnects:
        itemId = item.get("id", "<no id>")
        for side in ("from", "to"):
            end = item.get(side)
            if not isinstance(end, dict) or not end.get("board"):
                problems.append(f"interconnect '{itemId}' is missing {side}.board")
            elif end["board"] not in seenBoards:
                problems.append(f"interconnect '{itemId}' {side}.board '{end['board']}' is not a board id")
    return problems


# --- Part intent -----------------------------------------------------------


@dataclass
class PartIntent:
    mpn: str
    board: str
    source: str              # block id or interconnect id
    kind: str = "ic"         # ic | connector
    research: bool = True    # whether a research/<MPN>/ pack is expected


def _icEntries(raw: Any) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return entries
    for item in raw:
        if isinstance(item, str) and item.strip():
            entries.append({"mpn": item.strip()})
        elif isinstance(item, dict) and item.get("mpn"):
            entries.append(item)
    return entries


def partIntents(model: DesignModel) -> list[PartIntent]:
    """Every IC and electromechanical part the design calls for, on every board."""
    intents: list[PartIntent] = []
    for board in model.boards:
        for block in board.blocks:
            blockId = str(block.get("id", ""))
            for entry in _icEntries(block.get("ics")):
                intents.append(
                    PartIntent(
                        mpn=str(entry["mpn"]),
                        board=board.id,
                        source=blockId,
                        kind=str(entry.get("kind") or "ic"),
                        research=bool(entry.get("research", True)),
                    )
                )
            for entry in _icEntries(block.get("connectors")):
                intents.append(
                    PartIntent(
                        mpn=str(entry["mpn"]),
                        board=board.id,
                        source=blockId,
                        kind="connector",
                        research=bool(entry.get("research", False)),
                    )
                )

    for item in model.interconnects:
        itemId = str(item.get("id", "interconnect"))
        for side in ("from", "to"):
            end = item.get(side)
            if isinstance(end, dict) and end.get("mpn"):
                intents.append(
                    PartIntent(str(end["mpn"]), str(end.get("board", "")), itemId, "connector", research=False)
                )
        cable = item.get("cable")
        if isinstance(cable, dict):
            for part in cable.get("parts") or []:
                mpn = part.get("mpn") if isinstance(part, dict) else part
                if mpn:
                    boards = [str(item.get("from", {}).get("board", "")), str(item.get("to", {}).get("board", ""))]
                    intents.append(
                        PartIntent(str(mpn), " + ".join(b for b in boards if b), itemId, "cable", research=False)
                    )
    return intents


def unchosenInterconnectEnds(model: DesignModel) -> list[tuple[str, str, str]]:
    """(interconnect id, side, board) for interconnect ends with no connector MPN yet."""
    missing: list[tuple[str, str, str]] = []
    for item in model.interconnects:
        for side in ("from", "to"):
            end = item.get(side)
            if isinstance(end, dict) and not end.get("mpn"):
                missing.append((str(item.get("id", "interconnect")), side, str(end.get("board", ""))))
    return missing


# --- bom-targets.yaml ------------------------------------------------------


def loadBom(projectDir: Path) -> list[dict[str, Any]]:
    path = projectDir / "bom-targets.yaml"
    if not path.is_file():
        return []
    data = readYaml(path)
    if not isinstance(data, dict):
        return []
    return [part for part in data.get("parts") or [] if isinstance(part, dict)]


def partBoards(part: dict[str, Any], model: DesignModel) -> list[str]:
    """Boards a bom-targets entry is used on.

    Order: `boards:` (list of ids or {board, qty}), `board:`, the board owning `block:`,
    else the only board in a single-board project.
    """
    raw = part.get("boards")
    if isinstance(raw, list) and raw:
        boards: list[str] = []
        for entry in raw:
            if isinstance(entry, dict) and entry.get("board"):
                boards.append(str(entry["board"]))
            elif isinstance(entry, str):
                boards.append(entry)
        if boards:
            return boards
    if part.get("board"):
        return [str(part["board"])]
    if part.get("block"):
        owner = model.blockBoard(str(part["block"]))
        if owner:
            return [owner]
    if not model.isMultiBoard and model.boards:
        return [model.boards[0].id]
    return []


# --- Matching helpers ------------------------------------------------------


def normalizePartName(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def namesMatch(candidate: str, mpn: str) -> bool:
    """True when a file or folder name plausibly refers to `mpn`.

    Exact after normalization; one is a prefix of the other with at least five
    significant characters (bq25895.pdf ↔ BQ25895RTWR); or one contains the other
    with at least eight (74AHCT1G125 ↔ SN74AHCT1G125DBVR).
    """
    a = normalizePartName(candidate)
    b = normalizePartName(mpn)
    if not a or not b:
        return False
    if a == b:
        return True
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if len(shorter) >= 5 and longer.startswith(shorter):
        return True
    # Manufacturer prefixes: 74AHCT1G125 ↔ SN74AHCT1G125DBVR
    return len(shorter) >= 8 and shorter in longer


# --- KiCad project targets -------------------------------------------------


def kicadProjectTargets(
    metadataDir: Path, model: DesignModel, boardId: Optional[str] = None
) -> list[tuple[Optional[str], Path]]:
    """KiCad project folders to run kicad-cli against.

    `projects` layout: one folder per board (boards[].projectDir, relative to the
    metadata root). Other layouts: the metadata root holds the one .kicad_pro.
    """
    if model.layout == "projects":
        targets: list[tuple[Optional[str], Path]] = []
        for board in model.boards:
            if boardId and board.id != boardId:
                continue
            if not board.projectDir:
                raise ValueError(f"board '{board.id}' has no projectDir (layout: projects)")
            directory = (metadataDir / board.projectDir).expanduser().resolve()
            if not directory.is_dir():
                raise FileNotFoundError(f"board '{board.id}' projectDir not found: {directory}")
            targets.append((board.id, directory))
        if boardId and not targets:
            raise ValueError(f"Unknown board '{boardId}'. Boards: {', '.join(model.boardIds())}")
        return targets

    if boardId and model.board(boardId) is None:
        raise ValueError(f"Unknown board '{boardId}'. Boards: {', '.join(model.boardIds())}")
    return [(None, metadataDir)]
