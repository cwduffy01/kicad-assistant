"""KiKit multi-board helpers: separate boards or panelize one board.

Only for design.yaml `layout: kikit`. One KiCad project holds every board side
by side in one .kicad_pcb; each board outline carries a `kikit:Board`
annotation whose reference is boards[].kikitRef in design.yaml.

  separate   kikit separate --source 'annotation; ref: <kikitRef>' for each board
  panelize   kikit panelize --source 'annotation; ref: <kikitRef>' for one board

Output goes to <projectDir>/kikit-out/. KiKit is optional: when it is not
installed this script explains how to get it and exits non-zero.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from board_model import Board, loadDesign
from kicad_assistant_config import addProjectArgs, findProjectFiles, loadConfig, resolveProjectDir

# Where `pip install kikit` lands when run with KiCad's bundled Python on macOS.
KIKIT_CANDIDATES = (
    Path("/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/kikit"),
)


def resolveKikit() -> Optional[Path]:
    configured = loadConfig().get("kikit")
    if configured:
        path = Path(str(configured)).expanduser()
        if path.is_file():
            return path
    onPath = shutil.which("kikit")
    if onPath:
        return Path(onPath)
    for candidate in KIKIT_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


def annotationSource(board: Board) -> str:
    return f"annotation; ref: {board.kikitRef}"


def run(cmd: list[str]) -> int:
    print("$", " ".join(f"'{part}'" if " " in part else part for part in cmd))
    return subprocess.run(cmd).returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["separate", "panelize"])
    addProjectArgs(parser)
    parser.add_argument("--board", help="Board id from design.yaml (required for panelize)")
    parser.add_argument("--config", help="panelize: KiKit preset (:name) or JSON config path")
    parser.add_argument("--panel-layout", help="panelize: layout override, e.g. 'rows: 2; cols: 2'")
    parser.add_argument("--out-dir", type=Path, help="Output directory (default: <project>/kikit-out)")
    args = parser.parse_args()

    try:
        projectDir = resolveProjectDir(args.project_dir, args.project)
        model = loadDesign(projectDir)
        _, pcb, _ = findProjectFiles(projectDir)
    except (FileNotFoundError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    if model.layout != "kikit":
        print(
            f"ERROR: design.yaml layout is '{model.layout}'. KiKit steps apply to layout: kikit "
            "(every board in one .kicad_pcb with kikit:Board annotations).",
            file=sys.stderr,
        )
        return 2

    if not pcb.is_file():
        print(f"ERROR: PCB not found: {pcb}. Save the board in KiCad first.", file=sys.stderr)
        return 2

    boards = [board for board in model.boards if not args.board or board.id == args.board]
    if args.board and not boards:
        print(f"ERROR: unknown board '{args.board}'. Boards: {', '.join(model.boardIds())}", file=sys.stderr)
        return 2
    if args.action == "panelize" and not args.board:
        print("ERROR: panelize needs --board <id>", file=sys.stderr)
        return 2

    missingRefs = [board.id for board in boards if not board.kikitRef]
    if missingRefs:
        print(
            "ERROR: no kikitRef in design.yaml for: " + ", ".join(missingRefs) + ". Place a kikit:Board "
            "annotation on each outline (arrow tip on the Edge.Cuts line) and record its reference.",
            file=sys.stderr,
        )
        return 2

    kikit = resolveKikit()
    if kikit is None:
        print(
            "ERROR: kikit not found. Install KiKit (https://github.com/yaqwsx/KiKit) through the KiCad "
            "Plugin and Content Manager plus `pip install kikit` into KiCad's Python, or set `kikit:` in "
            "kicad-assistant.yaml to the executable.",
            file=sys.stderr,
        )
        return 2

    outDir = (args.out_dir or (projectDir / "kikit-out")).resolve()
    outDir.mkdir(parents=True, exist_ok=True)
    print("NOTE: KiKit reads the saved .kicad_pcb — save in KiCad (Ctrl+S) first.")

    failures = 0
    for board in boards:
        if args.action == "separate":
            output = outDir / f"{board.id}.kicad_pcb"
            cmd = [str(kikit), "separate", "--source", annotationSource(board), str(pcb), str(output)]
        else:
            output = outDir / f"{board.id}-panel.kicad_pcb"
            cmd = [str(kikit), "panelize"]
            if args.config:
                cmd += ["-p", args.config]
            if args.panel_layout:
                cmd += ["--layout", args.panel_layout]
            cmd += ["--source", annotationSource(board), str(pcb), str(output)]
        code = run(cmd)
        if code == 0:
            print(f"  {board.id} → {output}")
        else:
            print(f"  {board.id}: kikit exited {code}", file=sys.stderr)
            failures += 1

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
