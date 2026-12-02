"""Browsers and their tabs. Tabs are read through Windows accessibility; nothing is installed in them."""

from __future__ import annotations

import json
import os
import subprocess
import time
import winreg
from dataclasses import dataclass
from pathlib import Path

from ..core.tools import ToolError
from . import desktop

# what people say -> program name
NAMES = {"google chrome": "chrome.exe", "chrome": "chrome.exe", "brave": "brave.exe", "microsoft edge": "msedge.exe",
         "edge": "msedge.exe", "opera gx": "opera.exe", "opera": "opera.exe", "firefox": "firefox.exe",
         "vivaldi": "vivaldi.exe"}
LABELS = {"chrome.exe": "Chrome", "brave.exe": "Brave", "msedge.exe": "Edge", "opera.exe": "Opera GX",
          "firefox.exe": "Firefox", "vivaldi.exe": "Vivaldi"}


@dataclass(frozen=True)
class Tab:
    window: desktop.Window
    index: int
    name: str


def windows(program: str | None = None) -> list[desktop.Window]:
    return [w for w in desktop.windows()
            if (w.program.lower() == program if program else w.program.lower() in LABELS)]


def _script(**values: str) -> str:
    try:
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
             str(Path(__file__).with_name("tabs.ps1"))],
            capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env={**os.environ, **{f"IGRUS_{key.upper()}": value for key, value in values.items()}},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError("Reading the browser's tabs took too long.") from exc
    if done.returncode:
        raise ToolError("I could not read the browser's tabs.")
    return done.stdout.decode("utf-8", errors="replace").strip()


def tabs(found: list[desktop.Window]) -> list[Tab]:
    if not found:
        return []
    by_handle = {w.handle: w for w in found}
    try:
        items = json.loads(_script(mode="list", window=",".join(str(h) for h in by_handle)) or "[]")
        return [Tab(by_handle[i["window"]], i["index"], i["name"]) for i in items if i["name"]]
    except (ValueError, KeyError, TypeError) as exc:
        raise ToolError("I could not read the browser's tabs.") from exc


def select(tab: Tab) -> bool:
    """True only if that very tab is now the selected one."""
    return _script(mode="select", window=str(tab.window.handle), index=str(tab.index), name=tab.name) == "OK"


def close(tab: Tab) -> bool:
    """Close exactly this tab: by its own close button, or by Ctrl+W once it is proven to be in front."""
    if _script(mode="close", window=str(tab.window.handle), index=str(tab.index), name=tab.name) == "OK":
        return True
    if not select(tab):  # Opera GX has no readable close button
        return False
    desktop.focus(tab.window)
    time.sleep(0.3)
    if not in_front(tab):
        return False
    desktop.press("close tab")
    return True


def in_front(tab: Tab) -> bool:
    """The window's title names the tab being shown."""
    return any(w.handle == tab.window.handle and w.title.startswith(tab.name[:60]) for w in desktop.windows())


def path(program: str) -> str | None:
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            value = winreg.QueryValue(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{program}")
        except OSError:
            continue
        value = value.strip().strip('"')
        if Path(value).is_file():
            return value
    return None


def open_in(program: str, address: str) -> None:
    """Open an https address, built by IGRUS, in one particular browser."""
    found = path(program)
    if not found:
        raise ToolError(f"I could not find {LABELS.get(program, program)} on this laptop.")
    if not address.startswith("https://"):
        raise ToolError("I only open https addresses.")
    subprocess.Popen([found, address])
