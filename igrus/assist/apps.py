"""Opening installed apps and the user's main folders.

Only items Windows itself lists in the Start menu, or the fixed folders below, can be opened.
No text from the user or the model is ever run as a command.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

_BLOCKED = re.compile(r"uninst|registry|regedit|recovery|reset", re.I)
_ALIASES = {"vs code": "visual studio code", "vscode": "visual studio code", "code editor": "visual studio code",
            "chrome": "google chrome", "edge": "microsoft edge", "files": "file explorer",
            "explorer": "file explorer", "browser": "brave", "whats app": "whatsapp", "calc": "calculator"}
_VALID_ID = re.compile(r"^[A-Za-z0-9 ._!{}()\\\-#+]+$")


@dataclass(frozen=True)
class Target:
    name: str
    kind: str  # "app" or "folder"
    value: str  # Start menu AppID, or a folder path

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.value}"


def list_apps() -> list[Target]:
    """Everything in the Start menu. The command is fixed."""
    try:
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
            capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        data = json.loads(done.stdout.decode("utf-8", errors="replace") or "[]")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        log.warning("Could not list installed apps: %s", exc)
        return []
    data = data if isinstance(data, list) else [data]
    return [Target(a["Name"], "app", a["AppID"]) for a in data
            if a.get("Name") and _VALID_ID.match(str(a.get("AppID", "")))
            and not _BLOCKED.search(a["Name"] + " " + a["AppID"])]


def folders() -> list[Target]:
    home = Path.home()
    found = []
    for name in ("Desktop", "Documents", "Pictures", "Downloads", "Music", "Videos"):
        path = home / "OneDrive" / name
        if not path.is_dir():
            path = home / name
        if path.is_dir():
            found.append(Target(f"{name} folder", "folder", str(path)))
    project = Path(__file__).resolve().parents[2]
    found.append(Target("IGRUS project folder", "folder", str(project)))
    return found


def _plain(name: str) -> str:
    return " ".join(re.findall(r"[a-z0-9+#]+", name.lower()))


def find(wanted: str, apps: list[Target]) -> Target | None:
    query = _plain(wanted)
    query = _ALIASES.get(query, query)
    if not query:
        return None
    folder_query = query.removesuffix(" folder").strip()
    if folder_query in ("igrus", "igrus project", "project", "this project"):
        folder_query = "igrus project"
    for folder in folders():
        if _plain(folder.name).removesuffix(" folder") == folder_query:
            return folder
    exact = [a for a in apps if _plain(a.name) == query]
    if exact:
        return exact[0]
    words = query.split()
    close = [a for a in apps if all(w in _plain(a.name).split() for w in words)]
    return min(close, key=lambda a: len(a.name)) if close else None


def launch(target: Target) -> None:
    """Raises OSError if Windows refuses."""
    if target.kind == "folder":
        os.startfile(target.value)  # noqa: S606 - one of the fixed folders
    else:
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + target.value])
