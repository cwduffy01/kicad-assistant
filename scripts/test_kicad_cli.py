"""Run kicad-cli ERC/DRC against a project (no IPC required)."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from board_model import kicadProjectTargets, loadDesign
from kicad_assistant_config import addProjectArgs, findProjectFiles, resolveKicadCli, resolveProjectDir


def runCli(kicadCli: Path, args: list[str]) -> int:
    cmd = [str(kicadCli), *args]
    print("$", " ".join(cmd))
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.stdout:
        print(result.stdout.rstrip())
    if result.stderr:
        print(result.stderr.rstrip(), file=sys.stderr)
    return result.returncode


def checkProject(kicadCli: Path, label: str, projectDir: Path, runErc: bool, runDrc: bool) -> tuple[int, int]:
    """Run the requested checks for one KiCad project. Returns (ercCode, drcCode); 2 = file missing."""
    try:
        sch, pcb, _ = findProjectFiles(projectDir)
    except (FileNotFoundError, ValueError) as error:
        print(f"FAIL: {label}: {error}", file=sys.stderr)
        return (2 if runErc else 0, 2 if runDrc else 0)

    ercCode = 0
    drcCode = 0
    if runErc:
        print(f"=== ERC (schematic){label} ===")
        if sch.is_file():
            ercCode = runCli(kicadCli, ["sch", "erc", str(sch)])
        else:
            print(f"FAIL: schematic missing: {sch}", file=sys.stderr)
            ercCode = 2
    if runDrc:
        print(f"=== DRC (pcb){label} ===")
        if pcb.is_file():
            drcCode = runCli(kicadCli, ["pcb", "drc", str(pcb)])
        else:
            print(f"FAIL: pcb missing: {pcb}", file=sys.stderr)
            drcCode = 2
    return ercCode, drcCode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    addProjectArgs(parser)
    parser.add_argument("--erc-only", action="store_true")
    parser.add_argument("--drc-only", action="store_true")
    parser.add_argument("--board", help="Board id from design.yaml (layout: projects runs every board by default)")
    args = parser.parse_args()

    try:
        projectDir = resolveProjectDir(args.project_dir, args.project)
        kicadCli = resolveKicadCli()
        targets = kicadProjectTargets(projectDir, loadDesign(projectDir), args.board)
    except (FileNotFoundError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 2

    runErc = not args.drc_only
    runDrc = not args.erc_only

    results: list[tuple[str, int, int]] = []
    for boardId, kicadDir in targets:
        label = f" — board {boardId}" if boardId else ""
        ercCode, drcCode = checkProject(kicadCli, label, kicadDir, runErc, runDrc)
        results.append((boardId or "project", ercCode, drcCode))

    if all(erc == 0 and drc == 0 for _, erc, drc in results):
        print("\nOK: checks completed")
    else:
        for name, erc, drc in results:
            print(f"\nNOTE: {name}: ERC exit={erc}, DRC exit={drc}")
    if any(erc == 2 or drc == 2 for _, erc, drc in results):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
