"""Propose a new project folder, and create it only after approval. Never overwrites anything."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from pathlib import Path

from ..core.tools import ToolError

_REQUEST = re.compile(
    r"\b(?:prepare|create|set ?up|make|start)\b[^.?!]*\b(?:project )?(?:workspace|project folder|folder structure"
    r"|new project|project(?= (?:called|named)\b))\b", re.I)
_NAME = re.compile(r"\b(?:called|named|name it)\s+[\"']?([A-Za-z0-9][A-Za-z0-9 _-]{0,40})", re.I)
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10))}

KINDS = {
    "python": (["src", "tests", "docs"], {
        "README.md": "# {name}\n\nWhat this project does.\n\n## Run\n\n```\npython src/main.py\n```\n",
        "src/main.py": 'def main() -> None:\n    print("{name}")\n\n\nif __name__ == "__main__":\n    main()\n',
        "tests/test_main.py": "def test_placeholder() -> None:\n    assert True\n",
        "docs/notes.md": "# Notes\n",
        "requirements.txt": "",
        ".gitignore": "__pycache__/\n.venv/\n.env\n",
    }),
    "web": (["css", "js", "assets"], {
        "README.md": "# {name}\n",
        "index.html": '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<title>{name}</title>\n'
                      '<link rel="stylesheet" href="css/style.css">\n</head>\n<body>\n<h1>{name}</h1>\n'
                      '<script src="js/app.js"></script>\n</body>\n</html>\n',
        "css/style.css": "body {{ font-family: system-ui, sans-serif; }}\n",
        "js/app.js": "",
        ".gitignore": "node_modules/\n.env\n",
    }),
    "general": (["documents", "references", "output"], {
        "README.md": "# {name}\n",
        "notes.md": "# Notes\n\n## To do\n- \n",
    }),
}


@dataclass(frozen=True)
class Workspace:
    root: Path
    kind: str
    folders: list[str]
    files: dict[str, str]

    def outline(self) -> str:
        lines = [str(self.root)]
        lines += [f"  {folder}/" for folder in self.folders]
        lines += [f"  {name}" for name in self.files]
        return "\n".join(lines)


def detect(text: str) -> tuple[str, str] | None:
    """(name or '', kind) if this asks for a new project workspace."""
    if not _REQUEST.search(text) or re.match(r"\W*how\b", text, re.I):
        return None
    lowered = text.lower()
    kind = "web" if re.search(r"\b(web|website|html)\b", lowered) else (
        "general" if re.search(r"\b(general|study|assignment|writing)\b", lowered) else "python")
    match = _NAME.search(text)
    return (clean_name(match.group(1)) if match else "", kind)


def clean_name(name: str) -> str:
    """A safe single folder name, or '' if nothing usable remains."""
    name = re.sub(r"\b(?:please|for me|project)\b[ .!]*$", "", name.strip(" .!?\"'"), flags=re.I).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,40}", name) or name.lower() in _RESERVED:
        return ""
    return name.strip()


def propose(base: Path, name: str, kind: str) -> Workspace:
    if clean_name(name) != name or not name:
        raise ToolError("That is not a usable folder name. Use letters, numbers, spaces or dashes.")
    root = base / name
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise ToolError(f"{root} already exists and is not empty. I will not touch it; choose another name.")
    folders, files = KINDS[kind]
    return Workspace(root, kind, list(folders), {path: body.format(name=name) for path, body in files.items()})


def create(plan: Workspace, cancel: threading.Event | None = None) -> list[str]:
    """Create exactly what was proposed. Returns what was made; raises naming what was not."""
    made: list[str] = []
    try:
        if plan.root.exists() and any(plan.root.iterdir()):
            raise ToolError(f"{plan.root} is no longer empty. Nothing was changed.")
        plan.root.mkdir(parents=True, exist_ok=True)
        for folder in plan.folders:
            (plan.root / folder).mkdir(exist_ok=True)
            made.append(folder + "/")
        for name, body in plan.files.items():
            if cancel and cancel.is_set():
                raise ToolError(f"Stopped. Created so far: {', '.join(made) or 'nothing'}.")
            with (plan.root / name).open("x", encoding="utf-8", newline="\n") as handle:  # never overwrite
                handle.write(body)
            made.append(name)
    except OSError as exc:
        raise ToolError(
            f"Creation failed: {exc.strerror or exc}. Created so far: {', '.join(made) or 'nothing'}.") from exc
    missing = [n for n in [*plan.folders, *plan.files] if not (plan.root / n).exists()]
    if missing:
        raise ToolError(f"These are missing after creation: {', '.join(missing)}.")
    return made
