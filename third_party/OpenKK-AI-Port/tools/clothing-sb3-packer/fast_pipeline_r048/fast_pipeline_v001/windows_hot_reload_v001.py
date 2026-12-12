"""Explicit KK hot-reload session gate; does not alter the closed-game gate."""
from __future__ import annotations

import configparser
import ctypes
import json
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from .util import require_file


def validate_session(rows: list[dict], game_root: Path) -> dict:
    expected = (game_root / "Koikatu.exe").resolve()
    if len(rows) != 1:
        raise RuntimeError("Hot deployment requires exactly one Koikatu session and no manager/other KK session")
    row = rows[0]
    if (str(row.get("Name", "")).lower() != "koikatu.exe"
            or not row.get("ExecutablePath")
            or Path(row["ExecutablePath"]).resolve() != expected
            or not row.get("CreationDate") or not row.get("ProcessId")):
        raise RuntimeError("Hot deployment game executable/session identity is not proven")
    return row


def game_session(game_root: Path) -> dict:
    if os.name != "nt":
        raise RuntimeError("KK hot deployment requires Windows")
    command = """$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new()
$names=@('Koikatu.exe','Koikatsu.exe','KoikatuVR.exe','KoikatsuVR.exe','CharaStudio.exe','KKManager.exe')
@(Get-CimInstance Win32_Process | Where-Object { $_.Name -in $names } | Select-Object Name,ExecutablePath,ProcessId,@{Name='CreationDate';Expression={$_.CreationDate.ToUniversalTime().ToString('o')}}) | ConvertTo-Json -Compress
"""
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, encoding="utf-8-sig", check=True, timeout=15,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    rows = json.loads(result.stdout) if result.stdout.strip() else []
    return validate_session(rows if isinstance(rows, list) else [rows], game_root)


def preflight(profile: dict) -> dict:
    game = Path(profile["gameRoot"]).resolve()
    require_file(game / "Koikatu.exe")
    plugin = profile["sideloader"]
    if not Path(plugin["path"]).resolve().is_relative_to(game / "BepInEx/plugins"):
        raise ValueError("Qualified Sideloader must belong to the configured game installation")
    require_file(Path(plugin["path"]), sha256=plugin["sha256"], label="qualified hot-reload Sideloader")
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(game / "BepInEx/config/com.bepis.bepinex.sideloader.cfg", encoding="utf-8-sig")
    if (cfg.get("Hot Reload", "Enable zipmod hot reload", fallback="").lower() != "true"
            or cfg.get("Hot Reload", "Reload zipmods", fallback="") != "F6 + LeftControl"
            or cfg.get("General", "Additional mods directory", fallback="").strip()):
        raise RuntimeError("Hot reload must be enabled with Ctrl+F6 and no unindexed additional mods root")
    log = game / "BepInEx/LogOutput.log"
    if "Hot-reload bundle disk cache ready" not in require_file(log).read_text(encoding="utf-8-sig", errors="replace"):
        raise RuntimeError("Current game log does not prove the hot-reload bundle cache is active")
    return game_session(game)


def send_reload(game_root: Path, expected_session: dict) -> dict:
    if game_session(game_root) != expected_session:
        raise RuntimeError("Game session changed before hotkey; no keys sent")
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetForegroundWindow.restype = wintypes.HWND
    user.SetForegroundWindow.argtypes = [wintypes.HWND]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user.GetAsyncKeyState.restype = ctypes.c_short
    user.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
    windows = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def visit(hwnd, _):
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        class_name = ctypes.create_unicode_buffer(128)
        user.GetClassNameW(hwnd, class_name, len(class_name))
        # BepInEx also owns a visible ConsoleWindowClass in the same PID.
        if (pid.value == expected_session["ProcessId"] and user.IsWindowVisible(hwnd)
                and class_name.value == "UnityWndClass"):
            windows.append(hwnd)
        return True

    user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user.EnumWindows(visit, 0)
    if len(windows) != 1:
        raise RuntimeError("Cannot uniquely target the game window; no keys sent")
    if any(user.GetAsyncKeyState(key) & 0x8000 for key in (0x10, 0x11, 0x12, 0x75)):
        raise RuntimeError("A modifier/F6 is physically held; no keys sent")
    hwnd = windows[0]
    user.ShowWindow(hwnd, 9)
    user.SetForegroundWindow(hwnd)
    if user.GetForegroundWindow() != hwnd:
        # Windows restricts foreground changes from background processes. Join
        # the foreground input queue temporarily; never emit a shortcut blind.
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentThreadId.restype = wintypes.DWORD
        user.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        user.BringWindowToTop.argtypes = [wintypes.HWND]
        current = kernel.GetCurrentThreadId()
        foreground_thread = user.GetWindowThreadProcessId(user.GetForegroundWindow(), None)
        attached = foreground_thread != current and user.AttachThreadInput(current, foreground_thread, True)
        try:
            user.BringWindowToTop(hwnd)
            user.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user.AttachThreadInput(current, foreground_thread, False)
    time.sleep(0.25)
    if user.GetForegroundWindow() != hwnd:
        raise RuntimeError("Game did not accept focus; no keys sent (press Ctrl+F6 manually)")
    try:
        user.keybd_event(0xA2, 0x1D, 0, 0)
        user.keybd_event(0x75, 0x40, 0, 0)
        time.sleep(0.18)
    finally:
        user.keybd_event(0x75, 0x40, 2, 0)
        user.keybd_event(0xA2, 0x1D, 2, 0)
    return {"pid": expected_session["ProcessId"], "window": int(hwnd), "shortcut": "LeftControl+F6"}
