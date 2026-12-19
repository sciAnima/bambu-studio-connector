"""Core logic for the Bambu Studio print-settings connector.

Pure standard library, so it can be tested without the MCP package.

What it does:
  * finds Bambu Studio (exe, bundled profiles, downloaded profiles, user preset folders)
  * resolves ("flattens") Bambu system presets through their `inherits` / `include` chain
  * writes user presets (process / filament) that inherit from a system preset, in the same
    JSON layout Bambu Studio uses, so they can be imported (File > Import > Import Configs)
    or dropped into the user preset folder
  * builds a ready-to-open Bambu project .3mf (optionally sliced) through the Bambu Studio
    command line, with the chosen printer / process / filament presets embedded
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

KINDS = ("machine", "process", "filament")
DEFAULT_COLOURS = ["#000000", "#FFFFFF", "#F2754E", "#00AE42"]
SETTINGS_ID_KEY = {"machine": "printer_settings_id", "process": "print_settings_id", "filament": "filament_settings_id"}
META_KEYS = {"name", "inherits", "include", "from", "instantiation", "setting_id", "type", "description"}


class ConnectorError(RuntimeError):
    pass


# --------------------------------------------------------------------------------------------
# Locating Bambu Studio
# --------------------------------------------------------------------------------------------
def _default_exe_candidates() -> list[Path]:
    sysname = platform.system()
    c: list[Path] = []
    if sysname == "Windows":
        for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                c += [Path(base) / "Bambu Studio" / "bambu-studio.exe",
                      Path(base) / "Programs" / "Bambu Studio" / "bambu-studio.exe"]
    elif sysname == "Darwin":
        c.append(Path("/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"))
    else:
        c += [Path.home() / "Applications" / "BambuStudio.AppImage", Path("/usr/bin/bambu-studio")]
    which = shutil.which("bambu-studio")
    if which:
        c.append(Path(which))
    return c


def _default_data_dir() -> Path:
    sysname = platform.system()
    if sysname == "Windows":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "BambuStudio"
    if sysname == "Darwin":
        return Path.home() / "Library" / "Application Support" / "BambuStudio"
    return Path.home() / ".config" / "BambuStudio"


@dataclass
class Studio:
    exe: Path | None
    data_dir: Path
    profile_dirs: list[Path]          # BBL vendor folders, newest first (downloaded, then bundled)
    full_dirs: dict[str, Path] = field(default_factory=dict)  # bundled *_full folders if present
    vendor_version: str = "02.00.00.00"

    @classmethod
    def locate(cls) -> "Studio":
        exe_env = os.environ.get("BAMBU_STUDIO_EXE")
        exe = Path(exe_env) if exe_env else next((p for p in _default_exe_candidates() if p.exists()), None)
        data_dir = Path(os.environ.get("BAMBU_STUDIO_DATA_DIR", _default_data_dir()))

        profile_dirs: list[Path] = []
        if os.environ.get("BAMBU_PROFILES_ROOT"):
            profile_dirs.append(Path(os.environ["BAMBU_PROFILES_ROOT"]))
        profile_dirs.append(data_dir / "system" / "BBL")              # updates downloaded by Studio
        if exe is not None:
            res = exe.parent / "resources"
            if platform.system() == "Darwin":
                res = exe.parent.parent / "Resources"
            profile_dirs.append(res / "profiles" / "BBL")
        profile_dirs = [p for p in profile_dirs if (p / "process").is_dir()]

        full_dirs = {}
        for p in profile_dirs:
            for kind in KINDS:
                fd = p / f"{kind}_full"
                if fd.is_dir() and kind not in full_dirs:
                    full_dirs[kind] = fd

        version = "02.00.00.00"
        for p in profile_dirs:
            vf = p.parent / "BBL.json"
            if vf.is_file():
                try:
                    version = json.loads(vf.read_text(encoding="utf-8"))["version"]
                    break
                except Exception:
                    pass
        return cls(exe, data_dir, profile_dirs, full_dirs, version)

    # ---- user preset folders -------------------------------------------------------------
    def user_dirs(self) -> list[Path]:
        root = self.data_dir / "user"
        if not root.is_dir():
            return []
        dirs = [d for d in root.iterdir() if d.is_dir()]
        # most recently used first
        return sorted(dirs, key=lambda d: max((f.stat().st_mtime for f in d.rglob("*")), default=0), reverse=True)

    def info(self) -> dict[str, Any]:
        return {
            "bambu_studio_exe": str(self.exe) if self.exe else None,
            "data_dir": str(self.data_dir),
            "profile_dirs": [str(p) for p in self.profile_dirs],
            "bundled_full_profile_dirs": {k: str(v) for k, v in self.full_dirs.items()},
            "vendor_profile_version": self.vendor_version,
            "user_preset_dirs": [str(d) for d in self.user_dirs()],
            "cli_available": bool(self.exe and self.exe.exists()),
        }


# --------------------------------------------------------------------------------------------
# Profile index + flattening
# --------------------------------------------------------------------------------------------
class Profiles:
    def __init__(self, studio: Studio):
        self.studio = studio
        self._index: dict[str, dict[str, Path]] = {k: {} for k in KINDS}
        # later dirs are lower priority: index in reverse so newest wins
        for pdir in reversed(studio.profile_dirs):
            for kind in KINDS:
                d = pdir / kind
                if not d.is_dir():
                    continue
                for f in d.rglob("*.json"):
                    try:
                        name = json.loads(f.read_text(encoding="utf-8")).get("name") or f.stem
                    except Exception:
                        continue
                    self._index[kind][name] = f
        self._cache: dict[tuple[str, str], dict] = {}

    def raw(self, kind: str, name: str) -> dict:
        path = self._index[kind].get(name)
        if path is None:
            raise ConnectorError(f"{kind} preset not found: {name!r}")
        return json.loads(path.read_text(encoding="utf-8"))

    def resolve(self, kind: str, name: str, _stack: tuple = ()) -> dict:
        """Full settings of a system preset: parents first, then include templates, then own keys."""
        key = (kind, name)
        if key in self._cache:
            return dict(self._cache[key])
        if name in _stack:
            raise ConnectorError(f"inheritance loop at {name!r}")
        raw = self.raw(kind, name)
        out: dict = {}
        parent = raw.get("inherits")
        if parent:
            out.update(self.resolve(kind, parent, _stack + (name,)))
        includes = raw.get("include") or []
        if isinstance(includes, str):
            includes = [includes]
        for inc in includes:
            inc_raw = self.resolve(kind, inc, _stack + (name,))
            out.update({k: v for k, v in inc_raw.items() if k not in META_KEYS})
        out.update(raw)
        out.pop("include", None)
        self._cache[key] = dict(out)
        return out

    def full(self, kind: str, name: str) -> dict:
        """Prefer the *_full file Bambu Studio ships (already flattened by Bambu); else resolve."""
        fd = self.studio.full_dirs.get(kind)
        if fd and (fd / f"{name}.json").is_file():
            return json.loads((fd / f"{name}.json").read_text(encoding="utf-8"))
        return self.resolve(kind, name)

    def list(self, kind: str, printer: str | None = None, contains: str | None = None) -> list[str]:
        names = []
        for name in self._index[kind]:
            raw = self.raw(kind, name)
            if str(raw.get("instantiation", "true")).lower() != "true":
                continue
            if contains and contains.lower() not in name.lower():
                continue
            if printer and kind != "machine":
                cp = self.resolve(kind, name).get("compatible_printers") or []
                if cp and printer not in cp:
                    continue
            names.append(name)
        return sorted(names)


# --------------------------------------------------------------------------------------------
# Overrides
# --------------------------------------------------------------------------------------------
def _to_str(v: Any) -> str:
    if isinstance(v, bool):
        return "1" if v else "0"
    return str(v)


def apply_overrides(base: dict, overrides: dict[str, Any]) -> tuple[dict, list[str]]:
    """Apply overrides with Bambu's value conventions (all values are strings; per-variant
    settings are lists). A scalar given for a list setting fills every variant slot."""
    out = dict(base)
    warnings = []
    for k, v in overrides.items():
        if k not in base:
            warnings.append(f"'{k}' is not set in the base preset files (Bambu's built-in default applies there); "
                            "written as given, so check the key name is right")
        cur = base.get(k)
        if isinstance(cur, list):
            if isinstance(v, list):
                out[k] = [_to_str(x) for x in v]
            else:
                out[k] = [_to_str(v)] * max(1, len(cur))
        else:
            out[k] = [_to_str(x) for x in v] if isinstance(v, list) else _to_str(v)
    return out, warnings


# --------------------------------------------------------------------------------------------
# User presets
# --------------------------------------------------------------------------------------------
_SAFE = re.compile(r'[<>:"/\\|?*]')


def make_user_preset(profiles: Profiles, kind: str, name: str, inherits: str,
                     overrides: dict[str, Any]) -> tuple[dict, list[str]]:
    if kind not in ("process", "filament"):
        raise ConnectorError("kind must be 'process' or 'filament'")
    parent_full = profiles.resolve(kind, inherits)
    full, warnings = apply_overrides(parent_full, overrides)
    # Bambu stores only the differences plus identity keys, exactly like a preset saved in the GUI.
    preset: dict[str, Any] = {
        "type": kind,
        "name": name,
        "inherits": inherits,
        "from": "User",
        "instantiation": "true",
        "version": profiles.studio.vendor_version,
        SETTINGS_ID_KEY[kind]: name,
    }
    if kind == "filament" and parent_full.get("filament_id"):
        preset["filament_id"] = parent_full["filament_id"]
    for k in overrides:
        preset[k] = full[k]
    return preset, warnings


def write_user_preset(preset: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / (_SAFE.sub("_", preset["name"]) + ".json")
    path.write_text(json.dumps(preset, indent=4), encoding="utf-8")
    return path


def install_user_preset(profiles: Profiles, preset: dict, user_dir: Path | None = None) -> list[Path]:
    """Copy a preset straight into Bambu Studio's user folder (Studio must be closed)."""
    from . import live
    if live.is_running():
        raise ConnectorError("Bambu Studio is open. It loads its preset folder at start-up and keeps its own "
                             "copy while it runs, so nothing was installed. While it is open, use "
                             "File > Import > Import Configs with the preset file instead, or close "
                             "Bambu Studio and install again.")
    studio = profiles.studio
    if user_dir is None:
        dirs = studio.user_dirs()
        if not dirs:
            raise ConnectorError(f"No user preset folder under {studio.data_dir / 'user'}; "
                                 "open Bambu Studio once, or use the import file instead.")
        user_dir = dirs[0]
    kind = preset["type"]
    target = user_dir / kind
    path = write_user_preset(preset, target)
    parent = profiles.raw(kind, preset["inherits"])
    info = path.with_suffix(".info")
    info.write_text(
        "sync_info = \n"
        f"user_id = {user_dir.name if user_dir.name != 'default' else ''}\n"
        "setting_id = \n"
        f"base_id = {parent.get('setting_id', '')}\n"
        f"updated_time = {int(time.time())}\n",
        encoding="utf-8")
    return [path, info]


# --------------------------------------------------------------------------------------------
# Project 3MF through the Bambu Studio CLI
# --------------------------------------------------------------------------------------------
def _flat_for_cli(cfg: dict, kind: str, name: str, from_: str, inherits: str | None, version: str) -> dict:
    out = {k: v for k, v in cfg.items() if k not in ("include", "instantiation")}
    out["name"] = name
    out["type"] = kind
    out["from"] = from_
    out["version"] = version
    out[SETTINGS_ID_KEY[kind]] = name
    if inherits:
        out["inherits"] = inherits
    else:
        out.pop("inherits", None)
    return out


def build_project(profiles: Profiles, models: list[str], printer: str, process: str, filament: str | list[str],
                  output_3mf: str, process_overrides: dict | None = None, process_name: str | None = None,
                  filament_overrides: dict | list[dict] | None = None, slice_plates: bool = False,
                  bed_type: str | None = None, arrange: bool = True, timeout: int = 600) -> dict:
    """`filament` may be a list (one entry per AMS slot / extruder number used by the models);
    `filament_overrides` then is a matching list of dicts (e.g. {"filament_colour": "#FFFFFF"})."""
    studio = profiles.studio
    if not (studio.exe and studio.exe.exists()):
        raise ConnectorError("Bambu Studio executable not found. Set BAMBU_STUDIO_EXE to bambu-studio.exe.")
    for m in models:
        if not Path(m).is_file():
            raise ConnectorError(f"model not found: {m}")

    version = studio.vendor_version
    machine = _flat_for_cli(profiles.full("machine", printer), "machine", printer, "system", None, version)

    proc_full = profiles.full("process", process)
    warnings: list[str] = []
    if process_overrides:
        proc_full, w = apply_overrides(proc_full, process_overrides)
        warnings += w
        pname = process_name or f"{process} (connector)"
        proc = _flat_for_cli(proc_full, "process", pname, "User", process, version)
    else:
        proc = _flat_for_cli(proc_full, "process", process, "system", None, version)
    cp = proc.get("compatible_printers") or []
    if cp and printer not in cp:
        raise ConnectorError(f"process {process!r} is not compatible with {printer!r} (compatible: {cp})")

    fil_names = [filament] if isinstance(filament, str) else list(filament)
    if isinstance(filament_overrides, dict) or filament_overrides is None:
        fil_ovr = [filament_overrides or {}] + [{} for _ in fil_names[1:]]
    else:
        fil_ovr = list(filament_overrides) + [{} for _ in range(len(fil_names) - len(filament_overrides))]
    fils = []
    for i, (fname, ovr) in enumerate(zip(fil_names, fil_ovr)):
        fil_full = profiles.full("filament", fname)
        colour = ovr.get("filament_colour") if ovr else None
        ovr = {k: v for k, v in (ovr or {}).items() if k != "filament_colour"}
        if ovr:
            fil_full, w = apply_overrides(fil_full, ovr)
            warnings += w
            f = _flat_for_cli(fil_full, "filament", f"{fname} (connector {i + 1})", "User", fname, version)
        else:
            f = _flat_for_cli(fil_full, "filament", fname, "system", None, version)
        # one colour per slot: the CLI can crash when a later slot has no colour of its own
        f["filament_colour"] = [colour or DEFAULT_COLOURS[i % len(DEFAULT_COLOURS)]]
        fils.append(f)

    out = Path(output_3mf).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="bambu_conn_"))
    files = {}
    for kind, cfg in (("machine", machine), ("process", proc)):
        p = work / f"{kind}.json"
        p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        files[kind] = p
    fil_paths = []
    for i, cfg in enumerate(fils):
        p = work / f"filament{i + 1}.json"
        p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        fil_paths.append(p)
        files[f"filament{i + 1}"] = p

    cmd = [str(studio.exe)]
    if arrange:
        cmd += ["--arrange", "1"]
    cmd += ["--load-settings", f"{files['machine']};{files['process']}",
            "--load-filaments", ";".join(str(p) for p in fil_paths)]
    if bed_type:
        cmd += ["--curr-bed-type", bed_type]
    if slice_plates:
        cmd += ["--slice", "0"]
    cmd += ["--outputdir", str(out.parent), "--export-3mf", out.name]
    cmd += [str(Path(m).resolve()) for m in models]

    proc_run = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(out.parent))
    result = {
        "ok": proc_run.returncode == 0 and out.is_file(),
        "returncode": proc_run.returncode,
        "output_3mf": str(out),
        "command": cmd,
        "settings_files": {k: str(v) for k, v in files.items()},
        "warnings": warnings,
        "stdout_tail": proc_run.stdout[-3000:],
        "stderr_tail": proc_run.stderr[-3000:],
    }
    # The CLI leaves `different_settings_to_system` empty, and Bambu Studio then drops every
    # override when it opens the project. List the changed keys so they survive.
    fil_keys = {i: list(o) for i, o in enumerate(fil_ovr) if o and any(k != "filament_colour" for k in o)}
    if result["ok"] and (process_overrides or fil_keys):
        from . import project as _project
        _project.mark_differences(out, list(process_overrides or {}),
                                  {i: [k for k in o if k != "filament_colour"] for i, o in fil_keys.items()})
    result_json = out.parent / "result.json"   # the CLI writes its exit reason here
    if result_json.is_file():
        try:
            result["cli_result"] = json.loads(result_json.read_text(encoding="utf-8"))
        except Exception:
            pass
    return result


# --------------------------------------------------------------------------------------------
# Multi-part objects (e.g. a lid plus a coloured inlay) as one 3MF for Bambu Studio
# --------------------------------------------------------------------------------------------
def read_stl(path: str) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    """Read binary or ASCII STL; merge identical vertices so the mesh stays closed."""
    import struct
    data = Path(path).read_bytes()
    tris_xyz = []
    is_binary = len(data) >= 84 and 84 + 50 * struct.unpack("<I", data[80:84])[0] == len(data)
    if is_binary:
        n = struct.unpack("<I", data[80:84])[0]
        for i in range(n):
            v = struct.unpack("<9f", data[84 + 50 * i + 12: 84 + 50 * i + 48])
            tris_xyz.append((v[0:3], v[3:6], v[6:9]))
    else:
        pts = [tuple(map(float, ln.split()[1:4])) for ln in data.decode("utf-8", "replace").splitlines()
               if ln.strip().startswith("vertex")]
        tris_xyz = [tuple(pts[i:i + 3]) for i in range(0, len(pts) - 2, 3)]
    index: dict = {}
    verts: list = []
    tris: list = []
    for tri in tris_xyz:
        ids = []
        for p in tri:
            key = (round(p[0], 5), round(p[1], 5), round(p[2], 5))
            if key not in index:
                index[key] = len(verts)
                verts.append(key)
            ids.append(index[key])
        if len(set(ids)) == 3:
            tris.append(tuple(ids))
    return verts, tris


def write_assembly_3mf(objects: list[dict], out_path: str) -> str:
    """objects: [{"name": str, "parts": [{"model": path, "name": str, "filament": int}]}].
    Each object becomes one Bambu object; each part keeps its own filament (AMS slot number).
    Parts are placed exactly as in their STL files (export them pre-aligned)."""
    import zipfile
    from xml.sax.saxutils import quoteattr
    meshes, comps, items, cfg = [], [], [], []
    next_id = 1
    for obj in objects:
        part_ids = []
        cfg_parts = []
        for part in obj["parts"]:
            verts, tris = read_stl(part["model"])
            pid = next_id; next_id += 1
            v_xml = "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in verts)
            t_xml = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
            meshes.append(f'<object id="{pid}" type="model"><mesh><vertices>{v_xml}</vertices>'
                          f'<triangles>{t_xml}</triangles></mesh></object>')
            part_ids.append(pid)
            pname = part.get("name") or Path(part["model"]).stem
            cfg_parts.append(f'<part id="{pid}" subtype="normal_part">'
                             f'<metadata key="name" value={quoteattr(pname)}/>'
                             f'<metadata key="extruder" value="{int(part.get("filament", 1))}"/></part>')
        oid = next_id; next_id += 1
        comps.append(f'<object id="{oid}" type="model"><components>'
                     + "".join(f'<component objectid="{i}"/>' for i in part_ids) + "</components></object>")
        items.append(f'<item objectid="{oid}"/>')
        first = int(obj["parts"][0].get("filament", 1))
        cfg.append(f'<object id="{oid}"><metadata key="name" value={quoteattr(obj["name"])}/>'
                   f'<metadata key="extruder" value="{first}"/>' + "".join(cfg_parts) + "</object>")
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n'
             '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             '<metadata name="Application">bambu-connector</metadata>'
             "<resources>" + "".join(meshes) + "".join(comps) + "</resources>"
             "<build>" + "".join(items) + "</build></model>")
    model_cfg = '<?xml version="1.0" encoding="UTF-8"?>\n<config>' + "".join(cfg) + "</config>"
    content_types = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
                     '<Default Extension="config" ContentType="text/xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
            'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("3D/3dmodel.model", model)
        z.writestr("Metadata/model_settings.config", model_cfg)
    return str(out)


def _start_outside_job(command_line: str) -> bool:
    """Start a program through WMI (Win32_Process.Create). Returns False if that failed."""
    ps = ("$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create "
          "-Arguments @{CommandLine = $env:BAMBU_CONNECTOR_CMD}; exit [int]$r.ReturnValue")
    env = dict(os.environ, BAMBU_CONNECTOR_CMD=command_line)
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60,
                           creationflags=0x08000000)  # no console window
        _last_launch["result"] = (r.returncode, r.stderr[-500:])
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired) as e:
        _last_launch["result"] = (None, repr(e))
        return False


_last_launch: dict[str, Any] = {}


def open_in_studio(studio: Studio, path: str) -> str:
    if not (studio.exe and studio.exe.exists()):
        raise ConnectorError("Bambu Studio executable not found.")
    cmd = [str(studio.exe), str(Path(path).resolve())]
    kw: dict[str, Any] = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              close_fds=True)
    if platform.system() == "Windows":
        # MCP clients run the server inside a Windows job that kills every child process when the
        # server stops, and the job does not allow breaking away. A Bambu Studio started as our
        # child would close (losing unsaved edits) when Claude quits. So ask Windows' WMI service
        # to start it: that process is not ours and not in the job.
        if _start_outside_job(subprocess.list2cmdline(cmd)):
            return f"Opened {path} in Bambu Studio"
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        try:
            subprocess.Popen(cmd, creationflags=flags | 0x01000000, **kw)  # + CREATE_BREAKAWAY_FROM_JOB
        except OSError:
            subprocess.Popen(cmd, creationflags=flags, **kw)
    else:
        subprocess.Popen(cmd, start_new_session=True, **kw)
    return f"Opened {path} in Bambu Studio"


# --------------------------------------------------------------------------------------------
# Recipes (named setting bundles for a part)
# --------------------------------------------------------------------------------------------
RECIPE_DIR = Path(__file__).resolve().parent.parent / "recipes"   # recipes shipped with the plugin


def recipe_dirs() -> list[Path]:
    """Where recipes are looked up, first match wins. A recipe's model paths are relative to the
    folder that holds its recipes/ folder. BAMBU_RECIPES_DIR may list several folders (os.pathsep)."""
    dirs = [Path(d) for d in os.environ.get("BAMBU_RECIPES_DIR", "").split(os.pathsep) if d]
    dirs.append(RECIPE_DIR)
    repo_examples = RECIPE_DIR.parent.parent / "examples"           # a git checkout of the repo
    if repo_examples.is_dir():
        dirs += sorted(repo_examples.glob("*/recipes"))
    dirs.append(Path.home() / "Documents" / "Bambu Connector" / "recipes")
    seen, out = set(), []
    for d in dirs:
        if d.is_dir() and d.resolve() not in seen:
            seen.add(d.resolve())
            out.append(d)
    return out


def _recipe_file(recipe_id: str) -> Path:
    for d in recipe_dirs():
        f = d / f"{recipe_id}.json"
        if f.is_file():
            return f
    raise ConnectorError(f"recipe not found: {recipe_id} (looked in {', '.join(map(str, recipe_dirs()))})")


def list_recipes() -> list[dict]:
    out, seen = [], set()
    for d in recipe_dirs():
        for f in sorted(d.glob("*.json")):
            if f.stem in seen:
                continue
            seen.add(f.stem)
            r = json.loads(f.read_text(encoding="utf-8"))
            out.append({"id": f.stem, "title": r.get("title"), "summary": r.get("summary"), "file": str(f)})
    return out


def load_recipe(recipe_id: str) -> dict:
    f = _recipe_file(recipe_id)
    r = json.loads(f.read_text(encoding="utf-8"))
    r["_root"] = str(f.parent.parent)
    return r


def pick_preset(profiles: Profiles, kind: str, prefix: str | list[str], printer: str) -> str:
    """First system preset whose name starts with one of `prefix` (tried in order) and that lists
    `printer` as compatible. Plain names win over nozzle-specific variants."""
    prefixes = [prefix] if isinstance(prefix, str) else list(prefix)
    names = profiles.list(kind, printer=printer)
    for pre in prefixes:
        matches = [n for n in names if n.startswith(pre)]
        if matches:
            return sorted(matches, key=lambda n: ("nozzle" in n, len(n)))[0]
    raise ConnectorError(f"no {kind} preset starting with {prefixes} is compatible with {printer!r}")


def resolve_recipe(profiles: Profiles, recipe: dict, printer: str) -> dict:
    """Turn a printer-neutral recipe into concrete preset names for one printer."""
    r = dict(recipe)
    r["printer"] = printer
    r["process_base"] = recipe.get("process_base") or pick_preset(profiles, "process", recipe["process_base_prefix"], printer)
    r["filament_base"] = recipe.get("filament_base") or pick_preset(profiles, "filament", recipe["filament_base_prefix"], printer)
    if recipe.get("filaments"):          # multi-colour: one entry per AMS slot
        r["filament_list"] = [pick_preset(profiles, "filament", f["prefix"], printer) for f in recipe["filaments"]]
        r["filament_overrides_list"] = [dict(f.get("overrides") or {}) for f in recipe["filaments"]]
    code = r["process_base"].split("@BBL")[-1].strip() if "@BBL" in r["process_base"] else ""
    r["process_name"] = f"{recipe.get('process_name', 'Connector process')} @BBL {code}".strip()
    return r


def run_recipe(profiles: Profiles, recipe_id: str, printer: str, out_dir: Path, models: list[str] | None = None,
               slice_plates: bool = False, bed_type: str | None = "Textured PEI Plate") -> tuple[dict, dict]:
    """Resolve a recipe and build its project. Returns (resolved recipe, build result)."""
    r = resolve_recipe(profiles, load_recipe(recipe_id), printer)
    root = Path(r["_root"])
    out_dir.mkdir(parents=True, exist_ok=True)
    if not models:
        if r.get("objects"):
            objs = [{"name": o["name"], "parts": [dict(p, model=str(root / p["model"])) for p in o["parts"]]}
                    for o in r["objects"]]
            models = [write_assembly_3mf(objs, str(out_dir / f"{recipe_id}_parts.3mf"))]
        else:
            models = [str(root / m) for m in r.get("models", [])]
    target = out_dir / f"{recipe_id}.3mf"
    if target.exists():
        target.unlink()
    res = build_project(profiles, models, printer, r["process_base"], r.get("filament_list") or r["filament_base"],
                        str(target), process_overrides=r["process_overrides"], process_name=r["process_name"],
                        filament_overrides=r.get("filament_overrides_list") or r.get("filament_overrides") or None,
                        slice_plates=slice_plates, bed_type=bed_type)
    return r, res
