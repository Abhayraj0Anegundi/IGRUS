"""Which files may be looked at. Every read goes through `Access.check`."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from ..core.tools import ToolError

_SKIP_FOLDERS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", "appdata", ".cache", "$recycle.bin",
                 "site-packages", "dist", "build", ".idea", ".vscode"}
# Names that usually mean credentials. These are never opened, even inside an allowed folder.
_SECRET = re.compile(
    r"(^\.env)|\.(pem|key|pfx|p12|kdbx|ovpn)$|password|passwd|secret|credential|wallet|private[_ -]?key|id_rsa", re.I)


def is_secret(path: Path) -> bool:
    return bool(_SECRET.search(path.name))


def skip_folder(name: str) -> bool:
    return name.lower() in _SKIP_FOLDERS or name.startswith(".")


def inside(path: Path, folder: Path) -> bool:
    """True only if the real location is within the folder (links and '..' are resolved)."""
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except (ValueError, OSError):
        return False


class Access:
    """Folders the user has allowed: permanently (stored) or for this request only."""

    def __init__(self, permanent: Callable[[], list[str]]) -> None:
        self._permanent = permanent
        self.once: set[str] = set()

    def folders(self) -> list[Path]:
        """Allowed folders, each once: no duplicates and none inside another."""
        found: list[Path] = []
        candidates = {Path(f).resolve() for f in [*self._permanent(), *self.once] if Path(f).is_dir()}
        for folder in sorted(candidates, key=lambda f: len(f.parts)):
            if not any(inside(folder, outer) for outer in found):
                found.append(folder)
        return found

    def check(self, path: Path) -> Path:
        if is_secret(path):
            raise ToolError(f"{path.name} looks like it holds passwords or keys, so I will not open it.")
        if not any(inside(path, folder) for folder in self.folders()):
            raise ToolError(f"I do not have permission to read {path.name}.")
        return path
