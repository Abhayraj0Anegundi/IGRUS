"""Text from images and scanned PDFs, using Windows' offline recognition. Nothing leaves the laptop."""

from __future__ import annotations

import subprocess
from pathlib import Path

from ..core.tools import ToolError

IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}
SCRIPT = Path(__file__).with_name("ocr.ps1")
MAX_PAGES = 15


def recognise(path: Path, timeout: float = 90) -> str:
    try:
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
             "-Path", str(path.resolve()), "-MaxPages", str(MAX_PAGES)],
            capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError(f"Text recognition did not finish for {path.name}.") from exc
    if done.returncode != 0:
        raise ToolError(f"Windows could not recognise text in {path.name}.")
    return done.stdout.decode("utf-8", errors="replace").strip()
