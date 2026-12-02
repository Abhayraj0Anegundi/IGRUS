"""Read "tomorrow at 7 pm", "in 20 minutes" or "every Monday at 9" from a sentence."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
          "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty five": 45}
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_PARTS = {"morning": 9, "afternoon": 14, "evening": 18, "night": 21}
_UNITS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600, "day": 86400, "week": 604800}


def _normalise(text: str) -> str:
    text = re.sub(r"\b([ap])\.\s?m\.?", r"\1m", text, flags=re.I)
    for word, number in sorted(_WORDS.items(), key=lambda kv: -len(kv[0])):
        text = re.sub(rf"\b{word}\b(?=\s*(?:o'?clock|am|pm|seconds?|minutes?|mins?|hours?|days?|weeks?)\b)",
                      str(number), text, flags=re.I)
        text = re.sub(rf"(?<=\bat ){word}\b", str(number), text, flags=re.I)
    return text


class _Finder:
    """Search, remembering which parts of the sentence described the time."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.spans: list[tuple[int, int]] = []

    def __call__(self, pattern: str):
        for match in re.finditer(pattern, self.text, re.I):
            if not any(a < match.end() and match.start() < b for a, b in self.spans):
                self.spans.append(match.span())
                return match
        return None

    def rest(self) -> str:
        out, last = [], 0
        for a, b in sorted(self.spans):
            out.append(self.text[last:a])
            last = b
        out.append(self.text[last:])
        return " ".join(" ".join(out).split())


def duration(text: str) -> timedelta | None:
    """"1 hour and 30 minutes" as a length of time, or None if it names no length."""
    text = re.sub(r"\bhalf an hour\b", "30 minutes", _normalise(text), flags=re.I)
    found = re.findall(r"\b(\d+|a|an) ?(second|sec|minute|min|hour|hr)s?\b", text, re.I)
    seconds = sum((1 if n.lower() in ("a", "an") else int(n)) * _UNITS[unit.lower()] for n, unit in found)
    return timedelta(seconds=min(seconds, 366 * 86400)) if seconds else None


def parse(text: str, now: datetime) -> tuple[datetime | None, str, str]:
    """Return (when or None, repeat, the sentence without the time words)."""
    find = _Finder(_normalise(text))
    repeat, weekday = "", None

    if find(r"\bevery\s?day\b|\bdaily\b"):
        repeat = "daily"
    elif find(r"\bevery week\b|\bweekly\b"):
        repeat = "weekly"
    match = find(rf"\b(every|on|next|this)?\s*\b({'|'.join(_DAYS)})s?\b")
    if match:
        weekday = _DAYS.index(match.group(2).lower())
        if (match.group(1) or "").lower() == "every":
            repeat = "weekly"

    half = find(r"\b(?:in|after) half an hour\b")
    relative = None if half else find(r"\b(?:in|after) (\d+|a|an) ?(second|sec|minute|min|hour|hr|day|week)s?\b")
    delta = None
    if half:
        delta = timedelta(minutes=30)
    elif relative:
        count = 1 if relative.group(1).lower() in ("a", "an") else int(relative.group(1))
        delta = timedelta(seconds=min(count * _UNITS[relative.group(2).lower()], 366 * 86400))

    offset, tonight = None, False
    if find(r"\bday after tomorrow\b"):
        offset = 2
    elif find(r"\btomorrow\b"):
        offset = 1
    elif find(r"\btonight\b"):
        offset, tonight = 0, True
    elif find(r"\btoday\b"):
        offset = 0

    hour = minute = meridiem = None
    if find(r"\b(?:at )?noon\b"):
        hour, minute, meridiem = 12, 0, "pm"
    elif find(r"\b(?:at )?midnight\b"):
        hour, minute, meridiem = 0, 0, "am"
    else:
        clock = (find(r"\b(?:at |by )?(\d{1,2})(?:[:.](\d{2}))? ?(am|pm)\b")
                 or find(r"\b(?:at|by) (\d{1,2})(?:[:.](\d{2}))?(?: ?o'?clock)?\b"))
        if clock:
            hour, minute = int(clock.group(1)), int(clock.group(2) or 0)
            meridiem = clock.group(3).lower() if clock.lastindex and clock.lastindex >= 3 else None
            if hour > 23 or minute > 59 or (meridiem and not 1 <= hour <= 12):
                hour = None
    part_match = find(r"\b(?:in the |this |at )?(morning|afternoon|evening|night)\b")
    part = part_match.group(1).lower() if part_match else ("night" if tonight else None)

    rest = find.rest()
    if delta is not None:
        return now + delta, repeat, rest
    if offset is None and weekday is None and hour is None and part is None:
        return (None, repeat, rest)

    day = now + timedelta(days=offset or 0)
    if weekday is not None:
        day = now + timedelta(days=(weekday - now.weekday()) % 7)
    explicit_day = offset is not None and offset > 0

    if hour is None:
        hour, minute = (20 if tonight else _PARTS.get(part, 9)), 0
        candidates = [hour]
    elif meridiem:
        candidates = [hour % 12 + (12 if meridiem == "pm" else 0)]
    elif part in ("afternoon", "evening", "night") and hour < 12:
        candidates = [hour + 12]
    elif part == "morning" or hour > 12 or hour == 0:
        candidates = [hour]
    elif explicit_day or (weekday is not None and day.date() != now.date()):
        candidates = [hour + 12 if hour < 7 else hour]  # "tomorrow at 5" means the afternoon
    else:
        candidates = [hour % 12, hour % 12 + 12]  # whichever comes next

    times = [day.replace(hour=h, minute=minute or 0, second=0, microsecond=0) for h in candidates]
    future = [t for t in times if t > now]
    if future:
        return min(future), repeat, rest
    step = 7 if weekday is not None else 1
    return min(times) + timedelta(days=step), repeat, rest


_PART_WORDS = r"(?:morning|afternoon|evening|night|tonight)"
_EXACT = re.compile(
    r"\b\d{1,2}(?:[:.]\d{2})? ?(?:am|pm)\b|\b(?:noon|midnight)\b|\b(?:0?0|1[3-9]|2[0-3])[:.][0-5]\d\b"
    r"|\b(?:in|after) (?:\d+|an?|half an) ?(?:second|sec|minute|min|hour|hr)s?\b|\bin half an hour\b", re.I)
_BARE_HOUR = re.compile(r"\b(?:(?:at|by) (\d{1,2})(?:[:.](\d{2}))?(?! ?(?:am|pm)\b)|(\d{1,2}) ?o'?clock)", re.I)


def unclear(text: str) -> tuple[str, str]:
    """Whether the words leave the clock time open, however parse() would fill it in.

    ("vague", words): a part of the day with no hour, such as "tomorrow morning" or "tonight".
    ("meridiem", hour): an hour with no am or pm, such as "at 6", that no part of the day settles.
    ("", ""): the time is exact, or there is none to judge. parse() is unchanged: it still guesses, and the
    plan code uses this to ask instead."""
    text = _normalise(text)
    if _EXACT.search(text):
        return "", ""
    part = re.search(rf"\b(?:(?:tomorrow|today|this|in the|at|every) )?{_PART_WORDS}\b", text, re.I)
    hour = _BARE_HOUR.search(text)
    if hour and not part:
        number = hour.group(1) or hour.group(3)
        return "meridiem", f"{number}:{hour.group(2)}" if hour.group(2) else number
    if part and not hour:
        return "vague", part.group(0)
    return "", ""
