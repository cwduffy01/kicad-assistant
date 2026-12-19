"""Resolve kicad-assistant paths from config, env vars, and CLI flags."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path
from typing import Optional

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILENAMES = ("kicad-assistant.yaml", ".kicad-assistant.yaml")
KICAD_CLI_CANDIDATES_BY_PLATFORM = {
    "win32": (
        Path("C:/Program Files/KiCad/10.0/bin/kicad-cli.exe"),
        Path("C:/Program Files/KiCad/9.0/bin/kicad-cli.exe"),
    ),
    "darwin": (
        Path("/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"),
        Path("/Applications/KiCad.app/Contents/MacOS/kicad-cli"),
        Path.home() / "Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
    ),
}
KICAD_CLI_CANDIDATES_POSIX = (
    Path("/usr/bin/kicad-cli"),
    Path("/usr/local/bin/kicad-cli"),
    Path("/snap/bin/kicad.kicad-cli"),
    Path("/var/lib/flatpak/exports/bin/org.kicad.KiCad"),
)


def kicadCliCandidates() -> tuple[Path, ...]:
    if sys.platform == "win32":
        return KICAD_CLI_CANDIDATES_BY_PLATFORM["win32"]
    if sys.platform == "darwin":
        return KICAD_CLI_CANDIDATES_BY_PLATFORM["darwin"]
    return KICAD_CLI_CANDIDATES_POSIX


def configFilePath() -> Optional[Path]:
    for name in CONFIG_FILENAMES:
        path = REPO_ROOT / name
        if path.is_file():
            return path
    return None


def defaultConfigFilePath() -> Path:
    return configFilePath() or (REPO_ROOT / CONFIG_FILENAMES[0])


def loadConfig() -> dict:
    path = configFilePath()
    if path is None:
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def saveConfig(config: dict) -> Path:
    path = defaultConfigFilePath()
    path.write_text(yaml.safe_dump(config, sort_keys=False, default_flow_style=False), encoding="utf-8")
    return path


def parseProjectsMap(raw: object) -> dict[str, Path]:
    if not isinstance(raw, dict):
        return {}

    projects: dict[str, Path] = {}
    for name, entry in raw.items():
        pathValue: Optional[str] = None
        if isinstance(entry, str):
            pathValue = entry
        elif isinstance(entry, dict) and entry.get("path"):
            pathValue = str(entry["path"])
        if pathValue:
            projects[str(name)] = Path(pathValue).expanduser()
    return projects


def listProjectTargets() -> dict[str, Path]:
    return parseProjectsMap(loadConfig().get("projects"))


def activeProjectName() -> Optional[str]:
    active = loadConfig().get("activeProject")
    return str(active) if active else None


def formatProjectChoices() -> str:
    projects = listProjectTargets()
    if not projects:
        return ""

    active = activeProjectName()
    lines = ["Configured project targets:"]
    for name in sorted(projects):
        marker = " (active)" if name == active else ""
        lines.append(f"  {name}: {projects[name]}{marker}")
    return "\n".join(lines)


def resolveProjectPathFromName(name: str) -> Path:
    projects = listProjectTargets()
    if name not in projects:
        choices = ", ".join(sorted(projects)) or "(none)"
        raise ValueError(f"Unknown project target '{name}'. Configured targets: {choices}")
    return projects[name]


def resolveProjectDir(
    cliPath: Optional[Path] = None,
    projectName: Optional[str] = None,
) -> Path:
    if cliPath is not None:
        directory = cliPath.expanduser().resolve()
        if not directory.is_dir():
            raise FileNotFoundError(f"KiCad project directory not found: {directory}")
        return directory

    envPath = os.environ.get("KICAD_PROJECT_DIR")
    if envPath:
        directory = Path(envPath).expanduser().resolve()
        if not directory.is_dir():
            raise FileNotFoundError(f"KICAD_PROJECT_DIR is not a directory: {directory}")
        return directory

    if projectName:
        directory = resolveProjectPathFromName(projectName).resolve()
        if not directory.is_dir():
            raise FileNotFoundError(f"Project target '{projectName}' is not a directory: {directory}")
        return directory

    envProject = os.environ.get("KICAD_PROJECT")
    if envProject:
        directory = resolveProjectPathFromName(envProject).resolve()
        if not directory.is_dir():
            raise FileNotFoundError(f"KICAD_PROJECT target '{envProject}' is not a directory: {directory}")
        return directory

    config = loadConfig()
    active = config.get("activeProject")
    projects = parseProjectsMap(config.get("projects"))
    if active and active in projects:
        directory = projects[active].resolve()
        if not directory.is_dir():
            raise FileNotFoundError(
                f"activeProject '{active}' in kicad-assistant.yaml is not a directory: {directory}"
            )
        return directory

    configPath = config.get("projectDir")
    if configPath:
        directory = Path(str(configPath)).expanduser().resolve()
        if not directory.is_dir():
            raise FileNotFoundError(f"projectDir in kicad-assistant.yaml is not a directory: {directory}")
        return directory

    hint = formatProjectChoices()
    message = (
        "No KiCad project configured. Copy kicad-assistant.yaml.example to kicad-assistant.yaml "
        "and set projects + activeProject (or legacy projectDir), or pass --project / --project-dir, "
        "or set KICAD_PROJECT / KICAD_PROJECT_DIR."
    )
    if hint:
        message = f"{message}\n{hint}"
    raise ValueError(message)


def setActiveProject(name: str) -> Path:
    config = loadConfig()
    projects = parseProjectsMap(config.get("projects"))
    if name not in projects:
        choices = ", ".join(sorted(projects)) or "(none)"
        raise ValueError(f"Unknown project target '{name}'. Configured targets: {choices}")

    config["activeProject"] = name
    path = saveConfig(config)
    return path


def addProjectTarget(name: str, projectPath: Path) -> Path:
    directory = projectPath.expanduser().resolve()
    if not directory.is_dir():
        raise FileNotFoundError(f"KiCad project directory not found: {directory}")

    config = loadConfig()
    projects = config.get("projects")
    if not isinstance(projects, dict):
        projects = {}
    projects[name] = str(directory).replace("\\", "/")
    config["projects"] = projects
    if not config.get("activeProject"):
        config["activeProject"] = name
    return saveConfig(config)


def addProjectArgs(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--project-dir",
        type=Path,
        help="Path to KiCad project directory (overrides named target)",
    )
    parser.add_argument(
        "--project",
        "-p",
        help="Named project target from kicad-assistant.yaml (overrides activeProject)",
    )


def resolveSymbolLibraryBase(cliPath: Optional[Path] = None) -> Path:
    if cliPath is not None:
        return cliPath.expanduser().resolve()

    envPath = os.environ.get("KICAD_SYMBOL_LIBRARY")
    if envPath:
        return Path(envPath).expanduser().resolve()

    config = loadConfig()
    symbolLibrary = config.get("symbolLibrary")
    if isinstance(symbolLibrary, dict) and symbolLibrary.get("path"):
        return Path(str(symbolLibrary["path"])).expanduser().resolve()
    if config.get("symbolLibraryPath"):
        return Path(str(config["symbolLibraryPath"])).expanduser().resolve()

    raise ValueError(
        "No symbol library configured. Set symbolLibrary.path in kicad-assistant.yaml "
        "or pass --symbol-library, or set KICAD_SYMBOL_LIBRARY."
    )


def resolveSymbolLibraryNickname() -> str:
    symbolLibrary = loadConfig().get("symbolLibrary")
    if isinstance(symbolLibrary, dict) and symbolLibrary.get("nickname"):
        return str(symbolLibrary["nickname"])
    return "global"


def resolveKicadCli(cliPath: Optional[Path] = None) -> Path:
    if cliPath is not None:
        path = cliPath.expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"kicad-cli not found: {path}")
        return path

    envPath = os.environ.get("KICAD_CLI")
    if envPath:
        path = Path(envPath).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"KICAD_CLI is not a file: {path}")
        return path

    configPath = loadConfig().get("kicadCli")
    if configPath:
        path = Path(str(configPath)).expanduser().resolve()
        if path.is_file():
            return path

    onPath = shutil.which("kicad-cli")
    if onPath:
        return Path(onPath).resolve()

    for candidate in kicadCliCandidates():
        if candidate.is_file():
            return candidate

    raise FileNotFoundError(
        "kicad-cli not found on PATH or in the default KiCad location for this platform. "
        "Install KiCad 10 or set kicadCli in kicad-assistant.yaml."
    )


def findProjectFiles(projectDir: Path) -> tuple[Path, Path, str]:
    proFiles = sorted(projectDir.glob("*.kicad_pro"))
    if not proFiles:
        raise FileNotFoundError(f"No .kicad_pro file in {projectDir}")
    if len(proFiles) > 1:
        names = ", ".join(path.name for path in proFiles)
        raise ValueError(f"Multiple .kicad_pro files in {projectDir}: {names}")

    projectFile = proFiles[0]
    projectName = projectFile.stem
    schematic = projectFile.with_suffix(".kicad_sch")
    pcb = projectFile.with_suffix(".kicad_pcb")
    return schematic, pcb, projectName


def projectDatasheetsDir(projectDir: Path) -> Path:
    return projectDir / "datasheets"
