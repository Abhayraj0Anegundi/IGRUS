"""Occasional, cheap checks that warn before something breaks. Nothing is changed."""

from __future__ import annotations

from collections.abc import Callable

import psutil


def readings() -> dict:
    battery = psutil.sensors_battery()
    return {
        "disk_free_gb": psutil.disk_usage("C:\\").free / 1024**3,
        "memory_percent": psutil.virtual_memory().percent,
        "battery": None if battery is None else (battery.percent, bool(battery.power_plugged)),
    }


def problems(data: dict) -> dict[str, tuple[str, str]]:
    """{key: (title, message)} for what needs attention now."""
    found = {}
    if data["disk_free_gb"] < 5:
        found["disk"] = ("Drive C: is nearly full", f"Only {data['disk_free_gb']:.1f} GB free. Windows may misbehave.")
    if data["memory_percent"] >= 93:
        found["memory"] = ("Memory is nearly full", f"{data['memory_percent']:.0f} percent in use.")
    battery = data.get("battery")
    if battery and battery[0] <= 15 and not battery[1]:
        found["battery"] = ("Battery low", f"{battery[0]:.0f} percent. Plug in the charger.")
    return found


class Monitor:
    """Reports a problem once; reports it again only after it has gone away and returned."""

    def __init__(self, read: Callable[[], dict] = readings) -> None:
        self.read = read
        self.active: set[str] = set()

    def check(self) -> tuple[dict[str, tuple[str, str]], set[str]]:
        """Returns (newly appeared, no longer present)."""
        current = problems(self.read())
        new = {k: v for k, v in current.items() if k not in self.active}
        gone = self.active - set(current)
        self.active = set(current)
        return new, gone
