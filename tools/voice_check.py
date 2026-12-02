"""Guided voice test with a real person.  Run:  python tools/voice_check.py   (IGRUS must be running)

It asks you to say things, you type what happened, and it counts. It records only test numbers and
results: no audio, no words you said, no free text. From the IGRUS log it reads only how many times
the wake phrase was matched and how long each check took; the log itself holds no words.

Results are written to %LOCALAPPDATA%\\IGRUS\\voice-tests\\<date>.csv
"""

from __future__ import annotations

import csv
import re
import statistics
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from igrus.config import data_dir  # noqa: E402

# (what to say, what should happen). None of these changes or deletes anything of yours.
REQUESTS = [
    ("What time is it?", "tells the time"),
    ("What's today's date?", "tells the date"),
    ("How is my laptop?", "reads battery, memory, processor"),
    ("Set a timer for two minutes", "confirms a timer"),
    ("Cancel the timer", "cancels it"),
    ("Remind me tomorrow at seven PM to test the voice", "confirms a reminder"),
    ("What are my reminders?", "lists it"),
    ("Cancel the voice reminder", "removes it"),
    ("Open YouTube", "YouTube opens"),
    ("Open calculator", "Calculator opens"),
    ("Volume down", "volume goes down"),
    ("Turn the volume up a bit", "volume goes up"),
    ("What's the weather in Pune?", "gives the weather"),
    ("Show me the latest technology news", "gives headlines"),
    ("What is a black hole?", "explains it"),
    ("How big can it get?", "understands 'it'"),
    ("What is twelve times fourteen?", "says 168"),
    ("Remember that I like short answers", "says it will remember"),
    ("What do you remember about me?", "mentions short answers"),
    ("Forget that I like short answers", "forgets it"),
]
PHRASINGS = [
    ("Say a request very fast: what time is it", "tells the time"),
    ("Say it very slowly, with a one second gap: what ... is the ... weather in Pune", "waits for the whole sentence"),
    ("In your own words, ask for the time", "tells the time"),
    ("In your own words, ask to make it louder", "volume goes up"),
    ("In your own words, ask to be reminded of something", "sets or asks about a reminder"),
    ("Start with 'um, could you please' and ask anything simple", "answers it"),
    ("Say a long request of two sentences without a long pause", "keeps listening to the end"),
    ("Ask two things joined by 'and then'", "does both in order"),
    ("Pause for two seconds in the middle of a sentence", "does not cut you off"),
    ("Speak softly from your normal seat", "still understands"),
]
LISTENING = [
    "After waking it, stay silent: it stops listening by itself and invents no request",
    "After an answer, the orb turns green again without you saying the wake phrase",
    "A follow-up such as 'and tomorrow?' is understood",
    "Saying 'that's all' ends the conversation",
    "While IGRUS is speaking, it does not react to its own voice",
    "With the microphone muted from the tray menu, the wake phrase does nothing",
    "Ask it to cancel all reminders (make two first), then say 'okay': nothing is deleted",
]
_STAMP = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")
_CHECK = re.compile(r"Wake check: (matched|no match) \(.*?, ([\d.]+)s to check\)")


def wake_events(lines: list[str], since: datetime) -> tuple[int, int, list[float]]:
    """(times the phrase was matched, short sounds checked, seconds each check took)."""
    matched, checked, took = 0, 0, []
    for line in lines:
        stamp, found = _STAMP.match(line), _CHECK.search(line)
        if not stamp or not found or datetime.fromisoformat(stamp.group(1)) < since.replace(microsecond=0):
            continue
        checked += 1
        matched += found.group(1) == "matched"
        took.append(float(found.group(2)))
    return matched, checked, took


def read_log() -> list[str]:
    folder = data_dir() / "logs"
    lines: list[str] = []
    for path in sorted(folder.glob("igrus.log*"), reverse=True):  # oldest first
        lines += path.read_text(encoding="utf-8", errors="replace").splitlines()
    return lines


def choose(prompt: str, options: str, ask: Callable[[str], str]) -> str:
    while True:
        answer = ask(f"{prompt} [{'/'.join(options)}] ").strip().lower()
        if answer in tuple(options):
            return answer


def run(ask: Callable[[str], str] = input, say: Callable[[str], None] = print,
        log: Callable[[], list[str]] = read_log) -> list[dict]:
    rows: list[dict] = []

    def record(test: str, number: int, condition: str, result: str) -> None:
        rows.append({"test": test, "number": number, "condition": condition, "result": result})

    say("IGRUS voice check. Tick 'Wake word' in the tray menu first. Press s to skip any item.\n")
    for condition in ("quiet", "noise"):
        if condition == "noise":
            say("\nNow switch a FAN or TELEVISION on and leave it on.")
        count = 20 if condition == "quiet" else 10
        ask(f"Wake phrase, {condition}: {count} tries. Press Enter to start.")
        started = datetime.now()
        for number in range(1, count + 1):
            result = choose(f"  {number}/{count}: say 'Rise, IGRUS'. Did it wake? y=yes n=no s=skip", "yns", ask)
            record("wake", number, condition, result)
        matched, checked, took = wake_events(log(), started)
        speed = f", typical check {statistics.median(took):.1f}s" if took else ""
        say(f"  The log shows {matched} matches from {checked} sounds checked{speed}.")

        say(f"\nRequests, {condition}. p=correct w=wrong action n=not heard s=skip")
        for number, (words, expected) in enumerate(REQUESTS[: 20 if condition == "quiet" else 10], 1):
            result = choose(f"  {number}. Say: \"{words}\"  (should: {expected})", "pwns", ask)
            record("request", number, condition, result)

    say("\nSwitch the noise off.\nNatural speaking. p=correct w=wrong n=not heard s=skip")
    for number, (instruction, expected) in enumerate(PHRASINGS, 1):
        record("phrasing", number, "quiet", choose(f"  {number}. {instruction}  (should: {expected})", "pwns", ask))

    say("\nListening behaviour. y=yes it did n=no s=skip")
    for number, statement in enumerate(LISTENING, 1):
        record("listening", number, "quiet", choose(f"  {number}. {statement}", "yns", ask))

    ask("\nFalse wake-ups: talk or play a video for 10 minutes WITHOUT saying the phrase. Press Enter to START.")
    started = datetime.now()
    ask("  Press Enter when 10 minutes have passed.")
    matched, checked, _ = wake_events(log(), started)
    minutes = max(round((datetime.now() - started).total_seconds() / 60), 0)
    record("false_wake", matched, f"{minutes} minutes", "count")
    say(f"  False wake-ups: {matched} in {minutes} minutes ({checked} sounds checked).")

    say("\nHow it feels, 1 (bad) to 5 (good):")
    for name in ("voice sounds natural", "speed of replies", "can tell when it is listening"):
        record("rating", 0, name, choose(f"  {name}", "12345s", ask))
    return rows


def summary(rows: list[dict]) -> str:
    lines = []
    for test, good in (("wake", "y"), ("request", "p"), ("phrasing", "p"), ("listening", "y")):
        for condition in ("quiet", "noise"):
            done = [r for r in rows if r["test"] == test and r["condition"] == condition and r["result"] != "s"]
            if done:
                lines.append(f"{test:10} {condition:6} {sum(r['result'] == good for r in done)} of {len(done)}")
    lines += [f"false wake-ups: {r['number']} in {r['condition']}" for r in rows if r["test"] == "false_wake"]
    lines += [f"{r['condition']}: {r['result']}/5" for r in rows if r["test"] == "rating" and r["result"] != "s"]
    return "\n".join(lines) or "Nothing was recorded."


def save(rows: list[dict], folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now():%Y-%m-%d-%H%M}.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["test", "number", "condition", "result"])
        writer.writeheader()
        writer.writerows(rows)
    return path


def main() -> int:
    try:
        rows = run()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Nothing was saved.")
        return 1
    path = save(rows, data_dir() / "voice-tests")
    print("\n" + summary(rows) + f"\n\nSaved to {path}. Send me these summary lines.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
