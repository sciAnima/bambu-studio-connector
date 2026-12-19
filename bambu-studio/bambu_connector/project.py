"""Read and change the settings stored in a Bambu Studio project (.3mf) that Bambu Studio wrote.

Bambu Studio keeps every setting of a project in `Metadata/project_settings.config` (JSON). When it
opens a project it rebuilds each preset from its parent (`inherits_group`, or the preset itself
for a system preset) and keeps only the keys listed in `different_settings_to_system`. A changed
value that is not on that list is silently replaced by the parent's value, so every change made
here is also added to that list.

Slot order of `inherits_group` / `different_settings_to_system`: process, one per filament, printer.
Standard library only.
"""
from __future__ import annotations

import json
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any

SETTINGS = "Metadata/project_settings.config"


class ProjectError(RuntimeError):
    pass


def _to_str(v: Any) -> str:
    if isinstance(v, bool):
        return "1" if v else "0"
    return str(v)


def _load(path: Path) -> tuple[list[tuple[zipfile.ZipInfo, bytes]], dict]:
    if not path.is_file():
        raise ProjectError(f"project not found: {path}")
    try:
        with zipfile.ZipFile(path) as z:
            items = [(i, z.read(i.filename)) for i in z.infolist()]
    except zipfile.BadZipFile:
        raise ProjectError(f"not a 3mf (zip) file: {path}")
    raw = next((d for i, d in items if i.filename == SETTINGS), None)
    if raw is None:
        raise ProjectError(f"{path.name} has no {SETTINGS}. Only projects saved by Bambu Studio "
                           "(or built by this connector) carry their settings.")
    return items, json.loads(raw.decode("utf-8-sig"))


def _save(path: Path, items: list[tuple[zipfile.ZipInfo, bytes]], cfg: dict) -> None:
    data = json.dumps(cfg, indent=4).encode("utf-8")
    tmp = path.with_name(path.name + ".tmp3mf")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for info, blob in items:
            z.writestr(info, data if info.filename == SETTINGS else blob)
    tmp.replace(path)


def _slots(cfg: dict) -> int:
    return len(cfg.get("filament_settings_id") or [""])


def _diff_list(cfg: dict) -> list[str]:
    diff = list(cfg.get("different_settings_to_system") or [])
    while len(diff) < _slots(cfg) + 2:
        diff.append("")
    return diff


def _add_diff(diff: list[str], slot: int, keys: list[str]) -> None:
    have = {k for k in diff[slot].split(";") if k}
    diff[slot] = ";".join(sorted(have | set(keys)))


def mark_differences(path: str | Path, process_keys: list[str] | None = None,
                     filament_keys: dict[int, list[str]] | list[str] | None = None) -> None:
    """Add keys to `different_settings_to_system` so Bambu Studio keeps their values.
    filament_keys: list (every slot) or {slot_index (0-based): [keys]}."""
    path = Path(path)
    items, cfg = _load(path)
    diff = _diff_list(cfg)
    if process_keys:
        _add_diff(diff, 0, list(process_keys))
    if filament_keys:
        per = filament_keys if isinstance(filament_keys, dict) else {i: list(filament_keys) for i in range(_slots(cfg))}
        for i, keys in per.items():
            if keys:
                _add_diff(diff, 1 + int(i), list(keys))
    cfg["different_settings_to_system"] = diff
    _save(path, items, cfg)


def read_settings(path: str | Path, keys: list[str] | None = None) -> dict:
    """Presets a project uses, the settings Bambu Studio counts as changed, and (optionally) values."""
    path = Path(path)
    _, cfg = _load(path)
    diff = _diff_list(cfg)
    n = _slots(cfg)
    fil_ids = cfg.get("filament_settings_id") or []
    changed = {
        "process": [k for k in diff[0].split(";") if k],
        "filaments": {str(i + 1): [k for k in diff[1 + i].split(";") if k] for i in range(n)},
        "printer": [k for k in diff[n + 1].split(";") if k],
    }
    out: dict[str, Any] = {
        "project": str(path),
        "modified": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(path.stat().st_mtime)),
        "printer": cfg.get("printer_settings_id"),
        "process": cfg.get("print_settings_id"),
        "filaments": fil_ids,
        "inherits_group": cfg.get("inherits_group"),
        "bed_type": cfg.get("curr_bed_type"),
        "changed_from_presets": changed,
    }
    want = list(keys) if keys else sorted(set(changed["process"]) |
                                          {k for v in changed["filaments"].values() for k in v})
    out["values"] = {k: cfg.get(k, "<not in project>") for k in want}
    return out


def update_settings(path: str | Path, process: dict[str, Any] | None = None,
                    filaments: dict[str, dict[str, Any]] | None = None, backup: bool = True) -> dict:
    """Change settings inside a project in place.

    process:   {"wall_loops": 5, ...}. A scalar for a per-variant (list) setting fills every slot.
    filaments: {"1": {"nozzle_temperature": 225}, "all": {...}}; keys are 1-based filament slots.
    Unknown keys are refused, because Bambu Studio would drop them on load anyway.
    Returns the old and new values and the backup path."""
    path = Path(path)
    items, cfg = _load(path)
    diff = _diff_list(cfg)
    n = _slots(cfg)
    changes: list[dict] = []

    for k, v in (process or {}).items():
        if k not in cfg:
            raise ProjectError(f"'{k}' is not a setting in this project; check the key name "
                               "(get_preset_values lists the keys of a preset)")
        cur = cfg[k]
        if isinstance(cur, list):
            new = [_to_str(x) for x in v] if isinstance(v, list) else [_to_str(v)] * max(1, len(cur))
        else:
            new = _to_str(v)
        changes.append({"scope": "process", "key": k, "old": cur, "new": new})
        cfg[k] = new
        _add_diff(diff, 0, [k])

    for slot_key, ovr in (filaments or {}).items():
        slots = list(range(n)) if str(slot_key).lower() == "all" else [int(slot_key) - 1]
        for s in slots:
            if not 0 <= s < n:
                raise ProjectError(f"filament slot {slot_key} does not exist (project has {n})")
        for k, v in ovr.items():
            if k not in cfg:
                raise ProjectError(f"'{k}' is not a setting in this project")
            cur = cfg[k]
            # Per-filament settings hold one value per filament, or (on printers with several
            # extruder variants, e.g. H2 series) one per filament x variant, mapped by filament_self_index.
            owner = cfg.get("filament_self_index") or []
            if isinstance(cur, list) and len(cur) == n:
                idx_of = {s: [s] for s in slots}
            elif isinstance(cur, list) and owner and len(cur) == len(owner):
                idx_of = {s: [i for i, o in enumerate(owner) if str(o) == str(s + 1)] for s in slots}
            else:
                raise ProjectError(f"'{k}' is not a per-filament setting here ({cur!r}); "
                                   "put it in process_overrides, or change it in Bambu Studio")
            new = list(cur)
            for s in slots:
                for i in idx_of[s]:
                    new[i] = _to_str(v)
                _add_diff(diff, 1 + s, [k])
            changes.append({"scope": f"filament {slot_key}", "key": k, "old": cur, "new": new})
            cfg[k] = new

    if not changes:
        raise ProjectError("nothing to change")
    cfg["different_settings_to_system"] = diff
    bak = None
    if backup:
        bak = path.with_name(f"{path.stem}.backup-{time.strftime('%Y%m%d-%H%M%S')}{path.suffix}")
        shutil.copy2(path, bak)
    _save(path, items, cfg)
    return {"project": str(path), "backup": str(bak) if bak else None, "changes": changes}
