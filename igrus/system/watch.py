"""Watch a running program and report when it closes. Quiet hours. Nothing is changed or ended."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, time

import psutil

_LEAD = r"^\W*(?:(?:hey|ok|okay|so|please|now|igrus|can you|could you|will you)[, ]+)*"
_WATCH = re.compile(_LEAD + r"(?:watch|monitor|keep an eye on|(?:tell|notify|warn) me (?:when|if)) (?:the )?(.+?)"
                    r"(?: (?:closes|stops|crashes|finishes|exits|quits|is closed|is done))?"
                    r"(?: (?:program|process|app))?[ .?!]*$", re.I)
_STOP_WATCH = re.compile(_LEAD + r"stop (?:watching|monitoring) (.+?)[ .?!]*$", re.I)
_NAMES = {"vs code": "code", "visual studio code": "code", "vscode": "code", "google chrome": "chrome",
          "microsoft edge": "msedge", "edge": "msedge", "word": "winword", "powerpoint": "powerpnt"}


def watch_request(text: str) -> str | None:
    match = _WATCH.match(text)
    if not match:
        return None
    name = match.group(1).strip().lower()
    # "tell me when ..." is only a watch if it talks about a program ending.
    if re.match(_LEAD + r"(?:tell|notify|warn) me", text, re.I) and not re.search(
            r"\b(closes|stops|crashes|finishes|exits|quits|closed|done)\b", text, re.I):
        return None
    return name if 1 <= len(name.split()) <= 3 else None


def stop_request(text: str) -> str | None:
    match = _STOP_WATCH.match(text)
    return match.group(1).strip().lower() if match else None


def running(name: str, processes: Callable = psutil.process_iter) -> set[int]:
    """Process ids whose program name is `name` (without .exe)."""
    wanted = _NAMES.get(name, name).replace(" ", "")
    found = set()
    for process in processes(["name"]):
        title = (process.info.get("name") or "").lower().removesuffix(".exe")
        if title == wanted:
            found.add(process.pid)
    return found


class Watcher:
    def __init__(self, find: Callable[[str], set[int]] = running) -> None:
        self.find = find
        self.watched: dict[str, set[int]] = {}

    def add(self, name: str) -> bool:
        ids = self.find(name)
        if ids:
            self.watched[name] = ids
        return bool(ids)

    def remove(self, name: str) -> bool:
        if name in ("everything", "all"):
            had, self.watched = bool(self.watched), {}
            return had
        return self.watched.pop(name, None) is not None

    def check(self) -> list[str]:
        """Programs that have closed since the last check."""
        closed = [name for name in self.watched if not self.find(name)]
        for name in closed:
            del self.watched[name]
        return closed


# ---- quiet hours -------------------------------------------------------------

_TIME = r"(\d{1,2})(?::(\d{2}))? ?(a\.?m\.?|p\.?m\.?)?"
_QUIET = re.compile(_LEAD + rf"(?:set )?quiet hours (?:from )?{_TIME} (?:to|until|till) {_TIME}[ .?!]*$", re.I)
_QUIET_OFF = re.compile(_LEAD + r"(?:turn off|disable|clear|stop) (?:the )?quiet hours[ .?!]*$", re.I)


def _clock(hour: str, minute: str | None, half: str | None, default_pm: bool) -> str | None:
    value, minutes = int(hour), int(minute or 0)
    if half:
        if not 1 <= value <= 12:
            return None
        value = value % 12 + (12 if half.lower().startswith("p") else 0)
    elif default_pm and 7 <= value <= 11:
        value += 12  # "quiet hours 10 to 7" starts at night
    return f"{value:02d}:{minutes:02d}" if value <= 23 and minutes <= 59 else None


def quiet_request(text: str) -> tuple[str, str] | str | None:
    """(start, end), 'off', or None."""
    if _QUIET_OFF.match(text):
        return "off"
    match = _QUIET.match(text)
    if not match:
        return None
    start = _clock(match.group(1), match.group(2), match.group(3), default_pm=True)
    end = _clock(match.group(4), match.group(5), match.group(6), default_pm=False)
    return (start, end) if start and end and start != end else None


def is_quiet(start: str, end: str, now: datetime | None = None) -> bool:
    try:
        first, last = time.fromisoformat(start), time.fromisoformat(end)
    except ValueError:
        return False
    current = (now or datetime.now()).time()
    return first <= current < last if first < last else current >= first or current < last
