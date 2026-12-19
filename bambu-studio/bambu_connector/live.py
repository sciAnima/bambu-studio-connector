"""Working alongside a running Bambu Studio.

Bambu Studio has no API for changing settings while it runs, and it opens a new window for every
file it is given. So a live change is: ask the window that shows the project to close (Bambu
Studio itself asks the user to save or discard unsaved edits), wait for it to exit, change the
saved project, then open it again. Nothing is closed without Bambu Studio's own prompt, and if the
user cancels, nothing is changed.

Window handling is Windows-only; elsewhere the connector reports that and leaves Studio alone.
"""
from __future__ import annotations

import os
import platform
import subprocess
import time
from pathlib import Path

IS_WINDOWS = platform.system() == "Windows"
EXE_NAMES = {"bambu-studio.exe", "bambustudio.exe"}


def _win_api():
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM), wintypes.LPARAM]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
    user32.GetWindow.restype = wintypes.HWND
    user32.PostMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    return ctypes, wintypes, user32, kernel32


def _exe_of(pid: int) -> str:
    ctypes, wintypes, _, kernel32 = _win_api()
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(h)


def studio_windows() -> list[dict]:
    """Visible top-level Bambu Studio windows: [{hwnd, pid, title}]."""
    if not IS_WINDOWS:
        return []
    ctypes, wintypes, user32, _ = _win_api()
    found: list[dict] = []
    exe_cache: dict[int, str] = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):  # GW_OWNER: skip dialogs
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in exe_cache:
            exe_cache[pid.value] = os.path.basename(_exe_of(pid.value)).lower()
        if exe_cache[pid.value] not in EXE_NAMES:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        found.append({"hwnd": int(hwnd), "pid": pid.value, "title": buf.value})
        return True

    user32.EnumWindows(cb, 0)
    return found


def is_running() -> bool:
    if IS_WINDOWS:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout.lower()
        return any(f'"{n}"' in out for n in EXE_NAMES)
    out = subprocess.run(["ps", "-A", "-o", "comm="], capture_output=True, text=True).stdout.lower()
    return "bambu" in out


def windows_for(project: str | Path) -> list[dict]:
    """Studio windows whose title names this project (Bambu Studio shows the file name, without
    .3mf, in the title; an asterisk marks unsaved changes)."""
    stem = Path(project).stem.lower()
    return [w for w in studio_windows() if project_name(w["title"]).lower() == stem]


def project_name(title: str) -> str:
    """'* my_part - BambuStudio' -> 'my_part'."""
    t = title.strip()
    if t.startswith("*"):
        t = t[1:].strip()
    for suffix in (" - BambuStudio", " - Bambu Studio"):
        if t.endswith(suffix):
            t = t[: -len(suffix)]
    return t.strip()


def unsaved(title: str) -> bool:
    return title.strip().startswith("*")


def recent_projects(data_dir: Path) -> list[str]:
    """Bambu Studio's own recent-projects list (newest first). Only that list is read from its config."""
    import json
    conf = Path(data_dir) / "BambuStudio.conf"
    try:
        text = conf.read_text(encoding="utf-8")
        cfg = json.loads(text[text.index("{"):])
    except Exception:
        return []
    rp = cfg.get("recent_projects") or {}
    return [rp[k] for k in sorted(rp)]


def resolve_project(name_or_path: str, data_dir: Path, search_dirs: list[Path] = ()) -> Path:
    """A path to a .3mf, or a bare project name as Bambu Studio's title shows it."""
    p = Path(name_or_path)
    if p.suffix.lower() == ".3mf" and p.is_file():
        return p.resolve()
    stem = p.stem if p.suffix.lower() == ".3mf" else p.name
    for r in recent_projects(data_dir):
        if Path(r).suffix.lower() == ".3mf" and Path(r).stem.lower() == stem.lower() and Path(r).is_file():
            return Path(r)
    for d in search_dirs:
        hits = sorted(Path(d).rglob(f"{stem}.3mf"), key=lambda f: f.stat().st_mtime, reverse=True) \
            if Path(d).is_dir() else []
        if hits:
            return hits[0]
    raise FileNotFoundError(f"no project named {name_or_path!r} found (give the full path to the .3mf)")


def _pid_alive(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return f'"{pid}"' in out


def close_project_windows(project: str | Path, timeout: float = 180) -> dict:
    """Ask each Studio window showing `project` to close, the same as clicking its X. Bambu Studio
    asks the user about unsaved changes. Waits until those processes exit or `timeout` passes."""
    if not IS_WINDOWS:
        return {"closed": [], "still_open": [], "note": "window control is only available on Windows"}
    _, _, user32, _ = _win_api()
    wins = windows_for(project)
    for w in wins:
        user32.SetForegroundWindow(w["hwnd"])        # so a save prompt shows on top
        user32.PostMessageW(w["hwnd"], 0x0010, 0, 0)  # WM_CLOSE
    pids = {w["pid"] for w in wins}
    end = time.time() + timeout
    while pids and time.time() < end:
        pids = {p for p in pids if _pid_alive(p)}
        if pids:
            time.sleep(1)
    return {"closed": [w["title"] for w in wins if w["pid"] not in pids],
            "still_open": [w["title"] for w in wins if w["pid"] in pids]}
