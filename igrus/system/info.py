"""Measure the laptop when asked. No background polling; unavailable readings are said so."""

from __future__ import annotations

import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import psutil

_PARTS = {
    "cpu": r"\b(cpu|processor)\b",
    "memory": r"\b(ram|memory)\b",
    "gpu": r"\b(gpu|graphics|vram|video card)\b",
    "disk": r"\b(storage|disk|drive|space)\b",
    "battery": r"\b(battery|charge|charged|charging|juice)\b",
    "errors": r"\b(errors?|crash(?:ed|ing)?|problems?)\b",
}
_ASKS = [
    re.compile(r"\bhow (?:is|'s) (?:my|the|this) (?:laptop|computer|pc|system|cpu|gpu|ram|memory|battery)\b", re.I),
    re.compile(r"\bhow much (?:ram|memory|storage|space|battery|disk)\b", re.I),
    re.compile(r"\b(?:is|are) (?:my|the|this) (?:laptop|computer|pc|system|cpu|gpu|ram|memory|storage|disk|drive"
               r"|battery|application|app)\b.*\b(?:load|low|full|hot|slow|usage|running|errors?|ok|okay|busy)\b", re.I),
    re.compile(r"\b(?:show|check|tell me|what(?:'s| is))\b.*\b(?:my|the)\b.*\b(?:cpu|gpu|ram|memory|battery|storage|disk)\b"
               r".*\b(?:usage|percentage|level|temperature|status|space|load)\b", re.I),
    re.compile(r"\bwhat(?:'s| is) my battery\b|\bsystem (?:status|health|performance)\b|\blaptop performance\b", re.I),
    re.compile(r"\bhow (?:charged|full) (?:am i|is (?:my|the) (?:laptop|battery|disk|drive))\b"
               r"|\b(?:do i|does my laptop) have (?:enough )?(?:space|storage|memory|battery|charge)\b"
               r"|\bhow much (?:charge|juice) (?:do i have|is left)\b|\bbattery (?:level|left|percentage)\b", re.I),
]


def parts_asked(text: str) -> list[str] | None:
    """Which measurements the sentence asks for; ['all'] for a general question; None if neither."""
    if not any(p.search(text) for p in _ASKS):
        return None
    found = [name for name, pattern in _PARTS.items() if re.search(pattern, text, re.I)]
    return found or ["all"]


def _gpu() -> dict | None:
    try:
        done = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        load, used, total, temperature = [float(x) for x in done.stdout.splitlines()[0].split(",")]
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None
    return {"load": load, "used_gb": used / 1024, "total_gb": total / 1024, "temperature": temperature}


def recent_errors(log_file: Path, now: datetime | None = None) -> int | None:
    cutoff = (now or datetime.now()) - timedelta(hours=24)
    try:
        lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    count = 0
    for line in lines:
        if " ERROR " in line:
            try:
                count += datetime.fromisoformat(line[:19]) >= cutoff
            except ValueError:
                continue
    return count


def measure(log_file: Path) -> dict:
    disks = {}
    for partition in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(partition.mountpoint)
        except OSError:
            continue
        disks[partition.device.rstrip("\\")] = (usage.free / 1024**3, usage.total / 1024**3)
    memory = psutil.virtual_memory()
    battery = psutil.sensors_battery()
    return {
        "cpu": psutil.cpu_percent(interval=0.5),
        "memory": ((memory.total - memory.available) / 1024**3, memory.total / 1024**3, memory.percent),
        "disks": disks,
        "battery": None if battery is None else (battery.percent, bool(battery.power_plugged)),
        "gpu": _gpu(),
        "errors": recent_errors(log_file),
    }


def describe(data: dict, parts: list[str]) -> str:
    wanted = set(_PARTS) if "all" in parts else set(parts)
    lines = []
    if "cpu" in wanted:
        lines.append(f"The processor is {data['cpu']:.0f} percent busy. I cannot read its temperature.")
    if "memory" in wanted:
        used, total, percent = data["memory"]
        lines.append(f"Memory: {used:.1f} of {total:.1f} gigabytes in use, {percent:.0f} percent.")
    if "gpu" in wanted:
        gpu = data["gpu"]
        lines.append("I could not read the graphics card." if gpu is None else
                     f"The graphics card is {gpu['load']:.0f} percent busy at {gpu['temperature']:.0f} degrees, "
                     f"using {gpu['used_gb']:.1f} of {gpu['total_gb']:.1f} gigabytes of its memory.")
    if "disk" in wanted:
        for name, (free, total) in data["disks"].items():
            low = " That is running low." if free < 10 or free / total < 0.08 else ""
            lines.append(f"Drive {name} has {free:.0f} of {total:.0f} gigabytes free.{low}")
    if "battery" in wanted:
        if data["battery"] is None:
            lines.append("I could not read the battery.")
        else:
            percent, plugged = data["battery"]
            lines.append(f"Battery {percent:.0f} percent, {'on charger' if plugged else 'not charging'}.")
    if "errors" in wanted and data["errors"] is not None:
        count = data["errors"]
        lines.append("IGRUS has logged no errors in the last day." if not count else
                     f"IGRUS has logged {count} error{'s' if count > 1 else ''} in the last day.")
    return " ".join(lines)
