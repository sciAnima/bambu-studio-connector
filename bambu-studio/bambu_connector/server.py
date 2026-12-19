"""MCP server: "Bambu Studio settings" connector for Claude Desktop.

Run:  python -m bambu_connector.server        (stdio transport)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:                                    # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:                     # MCP Python SDK 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from . import core, live, project

from mcp.types import ToolAnnotations

mcp = _Server("bambu-studio-settings")


def _ann(title: str, read_only: bool, destructive: bool, idempotent: bool) -> ToolAnnotations:
    # Everything stays on this computer: no tool reaches the internet.
    return ToolAnnotations(title=title, read_only_hint=read_only, destructive_hint=destructive,
                           idempotent_hint=idempotent, open_world_hint=False)

_state: dict[str, Any] = {}


def _profiles() -> core.Profiles:
    if "profiles" not in _state:
        studio = core.Studio.locate()
        if not studio.profile_dirs:
            raise core.ConnectorError(
                "Could not find Bambu Studio's BBL profiles. Install Bambu Studio, or set "
                "BAMBU_STUDIO_EXE / BAMBU_PROFILES_ROOT in the connector config.")
        _state["profiles"] = core.Profiles(studio)
    return _state["profiles"]


def _default_out() -> Path:
    return Path.home() / "Documents" / "Bambu Connector"


def _install(prof: core.Profiles, preset: dict, res: dict) -> None:
    try:
        res["installed"] = [str(p) for p in core.install_user_preset(prof, preset)]
    except core.ConnectorError as e:
        res["not_installed"] = str(e)


def _project_path(p: str) -> Path:
    return live.resolve_project(p, core.Studio.locate().data_dir, [_default_out()])


@mcp.tool(title="Find Bambu Studio", annotations=_ann("Find Bambu Studio", read_only=True, destructive=False, idempotent=True))
def bambu_info() -> dict:
    """Where Bambu Studio, its system profiles and the user preset folders are on this computer."""
    return core.Studio.locate().info()


@mcp.tool(title="List printer presets", annotations=_ann("List printer presets", read_only=True, destructive=False, idempotent=True))
def list_printers(contains: str = "") -> list[str]:
    """List Bambu printer presets (e.g. 'Bambu Lab H2S 0.4 nozzle'). Optional name filter."""
    return _profiles().list("machine", contains=contains or None)


@mcp.tool(title="List process or filament presets", annotations=_ann("List process or filament presets", read_only=True, destructive=False, idempotent=True))
def list_presets(kind: str, printer: str = "", contains: str = "") -> list[str]:
    """List system presets of a kind ('process' or 'filament') compatible with a printer preset name."""
    return _profiles().list(kind, printer=printer or None, contains=contains or None)


@mcp.tool(title="Show preset values", annotations=_ann("Show preset values", read_only=True, destructive=False, idempotent=True))
def get_preset_values(kind: str, name: str, keys: list[str] | None = None) -> dict:
    """Fully resolved values of a system preset (kind: machine/process/filament). Pass keys to limit output."""
    full = _profiles().resolve(kind, name)
    return {k: full.get(k) for k in keys} if keys else full


@mcp.tool(title="List part recipes", annotations=_ann("List part recipes", read_only=True, destructive=False, idempotent=True))
def list_recipes() -> list[dict]:
    """Saved setting recipes for specific parts (e.g. a strong functional part)."""
    return core.list_recipes()


@mcp.tool(title="Show a recipe for a printer", annotations=_ann("Show a recipe for a printer", read_only=True, destructive=False, idempotent=True))
def show_recipe(recipe_id: str, printer: str) -> dict:
    """A recipe resolved for one printer: which system presets it builds on, the overrides, and why."""
    return core.resolve_recipe(_profiles(), core.load_recipe(recipe_id), printer)


@mcp.tool(title="Create a user preset", annotations=_ann("Create a user preset", read_only=False, destructive=False, idempotent=True))
def create_user_preset(kind: str, name: str, inherits: str, overrides: dict,
                       output_dir: str = "", install: bool = False) -> dict:
    """Make a Bambu Studio user preset (kind 'process' or 'filament') that inherits a system preset
    and changes only `overrides` (Bambu setting keys, e.g. {"wall_loops": 4}).

    Always writes an importable .json (Bambu Studio: File > Import > Import Configs).
    install=True also copies it into Bambu Studio's user preset folder: close Bambu Studio first."""
    prof = _profiles()
    preset, warnings = core.make_user_preset(prof, kind, name, inherits, overrides)
    out_dir = Path(output_dir) if output_dir else _default_out() / "presets"
    path = core.write_user_preset(preset, out_dir)
    res = {"import_file": str(path), "preset": preset, "warnings": warnings}
    if install:
        _install(prof, preset, res)
    return res


@mcp.tool(title="Apply a recipe and build its project", annotations=_ann("Apply a recipe and build its project", read_only=False, destructive=True, idempotent=True))
def apply_recipe(recipe_id: str, printer: str, models: list[str] | None = None,
                 output_dir: str = "", make_project: bool = True, slice_project: bool = False,
                 install_presets: bool = False, bed_type: str = "") -> dict:
    """Apply a saved recipe for a printer: writes the user process preset (importable .json) and,
    if make_project, builds a Bambu project .3mf with the models and the settings embedded
    (slice_project=True also slices it). Models default to the recipe's own files when they
    are found next to the connector folder."""
    prof = _profiles()
    r = core.resolve_recipe(prof, core.load_recipe(recipe_id), printer)
    out_dir = Path(output_dir) if output_dir else _default_out() / recipe_id
    out_dir.mkdir(parents=True, exist_ok=True)

    preset, warnings = core.make_user_preset(prof, "process", r["process_name"], r["process_base"],
                                             r["process_overrides"])
    res: dict[str, Any] = {"recipe": r, "warnings": warnings,
                           "process_import_file": str(core.write_user_preset(preset, out_dir))}
    if install_presets:
        _install(prof, preset, res)
    if make_project and live.windows_for(out_dir / f"{recipe_id}.3mf"):
        res["note"] = ("This project is open in Bambu Studio. The rebuilt file replaces it on disk; if you "
                       "save in that window, your save wins. Use reload_project to see the rebuilt one.")

    if make_project:
        _, res["project"] = core.run_recipe(prof, recipe_id, printer, out_dir, models=models,
                                            slice_plates=slice_project, bed_type=bed_type or "Textured PEI Plate")
    return res


@mcp.tool(title="Build a project file", annotations=_ann("Build a project file", read_only=False, destructive=True, idempotent=True))
def build_project(models: list[str], printer: str, process: str, filament: str, output_3mf: str,
                  process_overrides: dict | None = None, filament_overrides: dict | None = None,
                  slice_project: bool = False, bed_type: str = "") -> dict:
    """Build a Bambu project .3mf from STL/STEP/3MF models with the given system presets and
    optional overrides embedded, via the Bambu Studio command line."""
    return core.build_project(_profiles(), models, printer, process, filament, output_3mf,
                              process_overrides=process_overrides,
                              filament_overrides=filament_overrides,
                              slice_plates=slice_project, bed_type=bed_type or None)


@mcp.tool(title="Open in Bambu Studio", annotations=_ann("Open in Bambu Studio", read_only=False, destructive=False, idempotent=False))
def open_in_bambu_studio(path: str) -> str:
    """Open a .3mf / .stl in Bambu Studio's window."""
    return core.open_in_studio(core.Studio.locate(), path)


# ---- working with Bambu Studio while it is open ------------------------------------------------
@mcp.tool(title="Show what Bambu Studio has open", annotations=_ann("Show what Bambu Studio has open", read_only=True, destructive=False, idempotent=True))
def studio_status() -> dict:
    """Is Bambu Studio open, which projects its windows show, and which have unsaved changes.
    Use the project names with read_project_settings / update_project_settings."""
    wins = live.studio_windows()
    data_dir = core.Studio.locate().data_dir
    out = []
    for w in wins:
        name = live.project_name(w["title"])
        try:
            path = str(live.resolve_project(name, data_dir, [_default_out()]))
        except FileNotFoundError:
            path = None
        out.append({"project": name, "path": path, "unsaved_changes": live.unsaved(w["title"])})
    return {"running": live.is_running(), "windows": out,
            "window_control": live.IS_WINDOWS}


@mcp.tool(title="Read a project's settings", annotations=_ann("Read a project's settings", read_only=True, destructive=False, idempotent=True))
def read_project_settings(project_path: str, keys: list[str] | None = None) -> dict:
    """Settings saved in a Bambu project (.3mf): its printer, process and filament presets, which
    settings differ from those presets, and their values (or the values of `keys`).
    project_path: a .3mf path, or a project name as Bambu Studio's window shows it.
    Reads the file on disk: edits made in Bambu Studio count once they are saved there."""
    p = _project_path(project_path)
    res = project.read_settings(p, keys)
    wins = live.windows_for(p)
    res["open_in_bambu_studio"] = bool(wins)
    if any(live.unsaved(w["title"]) for w in wins):
        res["note"] = "The open window has unsaved changes, which are not in these values yet."
    return res


@mcp.tool(title="Change a project's settings", annotations=_ann("Change a project's settings", read_only=False, destructive=True, idempotent=False))
def update_project_settings(project_path: str, process_overrides: dict | None = None,
                            filament_overrides: dict | None = None, reload: bool = True,
                            wait_seconds: int = 180) -> dict:
    """Change settings in a Bambu project, including one that is open in Bambu Studio right now.

    process_overrides: Bambu setting keys, e.g. {"wall_loops": 5, "sparse_infill_density": "25%"}.
    filament_overrides: per 1-based filament slot, or "all", e.g. {"1": {"nozzle_temperature": 225}}.
    If the project is open, its window is asked to close first (Bambu Studio asks the user to save
    or discard unsaved edits, so those are kept if saved), then the file is changed and reopened.
    If the user cancels the close, nothing is changed. A backup copy is kept next to the project.
    reload=False with the project open is refused, since a later save in Studio would undo it."""
    p = _project_path(project_path)
    wins = live.windows_for(p)
    steps: dict[str, Any] = {}
    if wins:
        if not reload:
            raise core.ConnectorError("The project is open in Bambu Studio. Use reload=True (it closes "
                                      "and reopens that window), or close it first.")
        if not live.IS_WINDOWS:
            raise core.ConnectorError("The project is open in Bambu Studio. Close it there, then try again.")
        steps["closing"] = live.close_project_windows(p, timeout=wait_seconds)
        if steps["closing"]["still_open"]:
            return {"changed": False, "project": str(p), **steps,
                    "note": "Bambu Studio did not close (cancelled, or still waiting on its save prompt), "
                            "so nothing was changed."}
    res = project.update_settings(p, process_overrides, filament_overrides)
    res.update(steps)
    res["changed"] = True
    if reload:
        res["reopened"] = core.open_in_studio(core.Studio.locate(), str(p))
    return res


@mcp.tool(title="Reload a project in Bambu Studio", annotations=_ann("Reload a project in Bambu Studio", read_only=False, destructive=True, idempotent=False))
def reload_project(project_path: str, wait_seconds: int = 180) -> dict:
    """Close and reopen a project's Bambu Studio window, e.g. after it was rebuilt on disk.
    Bambu Studio asks about unsaved edits before it closes."""
    p = _project_path(project_path)
    res: dict[str, Any] = {"project": str(p)}
    if live.windows_for(p):
        res["closing"] = live.close_project_windows(p, timeout=wait_seconds)
        if res["closing"]["still_open"]:
            res["note"] = "Bambu Studio did not close, so it was not reopened."
            return res
    res["reopened"] = core.open_in_studio(core.Studio.locate(), str(p))
    return res


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
