"""Draw a rectangular board outline on Edge.Cuts via KiCad IPC API."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from board_model import loadDesign
from kicad_assistant_config import addProjectArgs, resolveProjectDir
from kipy import KiCad
from kipy.board_types import BoardSegment
from kipy.geometry import Vector2
from kipy.proto.board.board_types_pb2 import BoardLayer
from kipy.util import from_mm


BOARD_GAP_MM = 10.0


def loadBoardSizeMm(projectDir: Path) -> tuple[float, float]:
    designFile = projectDir / "design.yaml"
    if designFile.is_file():
        data = yaml.safe_load(designFile.read_text(encoding="utf-8")) or {}
        size = (data.get("constraints") or {}).get("boardSizeMm", [50, 50])
        return float(size[0]), float(size[1])
    return 50.0, 50.0


def boardOutlines(projectDir: Path, boardId: str | None) -> list[tuple[str, float, float, float]]:
    """(board id, x origin, width, height) for each outline to draw.

    Multi-board: size comes from boards[].constraints.boardSizeMm. In a kikit layout every
    board shares one PCB, so outlines are laid side by side with a gap; the x origin is the
    same whether one board or all boards are drawn.
    """
    model = loadDesign(projectDir)
    if not model.isMultiBoard:
        only = model.boards[0]
        if "boardSizeMm" in only.constraints:
            size = only.constraints["boardSizeMm"]
            return [(only.id, 0.0, float(size[0]), float(size[1]))]
        width, height = loadBoardSizeMm(projectDir)
        return [(only.id, 0.0, width, height)]

    outlines: list[tuple[str, float, float, float]] = []
    x = 0.0
    for board in model.boards:
        size = board.constraints.get("boardSizeMm", [50, 50])
        width, height = float(size[0]), float(size[1])
        origin = x if model.layout == "kikit" else 0.0
        if not boardId or board.id == boardId:
            outlines.append((board.id, origin, width, height))
        x += width + BOARD_GAP_MM
    if boardId and not outlines:
        raise ValueError(f"Unknown board '{boardId}'. Boards: {', '.join(model.boardIds())}")
    if model.layout == "projects" and not boardId:
        raise ValueError("layout: projects — pass --board and open that board's PCB in KiCad")
    return outlines


def makeEdgeSegment(x1: float, y1: float, x2: float, y2: float, widthMm: float) -> BoardSegment:
    segment = BoardSegment()
    segment.layer = BoardLayer.BL_Edge_Cuts
    segment.start = Vector2.from_xy_mm(x1, y1)
    segment.end = Vector2.from_xy_mm(x2, y2)
    segment.attributes.stroke.width = from_mm(widthMm)
    return segment


def rectangleOutline(
    widthMm: float, heightMm: float, lineWidthMm: float = 0.1, originXMm: float = 0.0
) -> list[BoardSegment]:
    x0, x1 = originXMm, originXMm + widthMm
    return [
        makeEdgeSegment(x0, 0, x1, 0, lineWidthMm),
        makeEdgeSegment(x1, 0, x1, heightMm, lineWidthMm),
        makeEdgeSegment(x1, heightMm, x0, heightMm, lineWidthMm),
        makeEdgeSegment(x0, heightMm, x0, 0, lineWidthMm),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    addProjectArgs(parser)
    parser.add_argument("--width-mm", type=float, help="Override board width")
    parser.add_argument("--height-mm", type=float, help="Override board height")
    parser.add_argument("--board", help="Board id from design.yaml (multi-board projects)")
    args = parser.parse_args()

    try:
        projectDir = resolveProjectDir(args.project_dir, args.project)
        outlines = boardOutlines(projectDir, args.board)
    except (FileNotFoundError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 2

    kicad = KiCad()
    board = kicad.get_board()
    total = 0
    for boardId, originX, widthMm, heightMm in outlines:
        if args.width_mm is not None:
            widthMm = args.width_mm
        if args.height_mm is not None:
            heightMm = args.height_mm
        print(f"outline {boardId}: {widthMm} x {heightMm} mm at x={originX} (project: {projectDir})")
        segments = rectangleOutline(widthMm, heightMm, originXMm=originX)
        board.create_items(segments)
        total += len(segments)
    print(f"OK: drew {total} Edge.Cuts segments")
    if len(outlines) > 1:
        print("NOTE: place a kikit:Board annotation on each outline (arrow tip on the edge) and record its ref as kikitRef.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
