"""Moving, copying and editing files. The caller has already checked permission and asked the user.

Nothing is ever overwritten by a move or copy, and every edit keeps a copy of the file as it was.
"""

from __future__ import annotations

import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from ..config import data_dir
from ..core.tools import ToolError
from .access import inside, skip_folder

# Plain text only. Anything Windows could run (scripts, .bat, .js, .py) is deliberately left out.
EDITABLE = (".txt", ".md", ".csv", ".log", ".json", ".yaml", ".yml")
LARGEST_EDIT = 1_000_000


def find_folders(name: str, roots: list[Path]) -> list[Path]:
    """Folders with this name among the allowed ones. An allowed folder itself wins over a deeper one."""
    wanted = name.lower()
    top = [root for root in roots if root.name.lower() == wanted]
    if top:
        return top
    found: list[Path] = []
    seen = 0
    for root in roots:
        for current, directories, _ in os.walk(root):
            directories[:] = [d for d in directories if not skip_folder(d)]
            found += [folder for folder in (Path(current) / d for d in directories if d.lower() == wanted)
                      if any(inside(folder, allowed) for allowed in roots)]  # not a shortcut leading out
            seen += 1
            if seen > 5_000:
                return found
    return found


def transfer(source: Path, target: Path, keep_original: bool) -> None:
    if target.exists():
        raise ToolError(f"{target.parent.name} already has a file called {target.name}, so I did nothing.")
    if keep_original:
        with source.open("rb") as reading, target.open("xb") as writing:  # "x" refuses to overwrite
            shutil.copyfileobj(reading, writing)
        shutil.copystat(source, target)
    else:
        shutil.move(source, target)


def read(path: Path) -> tuple[bytes, str, str]:
    """The file's bytes, its text and the encoding to write it back with."""
    if path.stat().st_size > LARGEST_EDIT:
        raise ToolError(f"{path.name} is too large for me to edit safely.")
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ("utf-16",)
    elif raw.startswith(b"\xef\xbb\xbf"):
        encodings = ("utf-8-sig",)
    else:
        encodings = ("utf-8", "cp1252")
    for encoding in encodings:
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\0" not in text:
            return raw, text, encoding
    raise ToolError(f"{path.name} does not look like a text file, so I will not edit it.")


def appended(text: str, line: str) -> str:
    newline = "\r\n" if "\r\n" in text or not text else "\n"
    gap = "" if not text or text.endswith(("\n", "\r")) else newline
    return text + gap + line + newline


def replaced(text: str, old: str, new: str) -> tuple[str, int]:
    """Every whole-word match of old, whatever its capitals."""
    start = r"(?<!\w)" if old[:1].isalnum() else ""
    end = r"(?!\w)" if old[-1:].isalnum() else ""
    return re.subn(start + re.escape(old) + end, lambda _: new, text, flags=re.I)


def save(path: Path, before: bytes, text: str, encoding: str) -> Path:
    """Write the new text, after copying the old file to the backups folder. Returns the backup."""
    if path.read_bytes() != before:
        raise ToolError(f"{path.name} changed after I asked you, so I left it alone. Ask again.")
    try:
        data = text.encode(encoding)
    except UnicodeEncodeError:
        data = text.encode("utf-8")
    folder = data_dir() / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    backup = folder / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{path.name}"
    backup.write_bytes(before)
    temporary = path.with_name(path.name + ".igrus-tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return backup
