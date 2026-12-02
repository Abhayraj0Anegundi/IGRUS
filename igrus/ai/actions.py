"""Understanding an action said in the user's own words.

The model only picks from a fixed list. The result is rebuilt here as an ordinary IGRUS command, so
it goes through the same checks and the same "yes" as if the user had said that command. Names the
model returns must come from the conversation: it cannot invent a file, tab or text.
"""

from __future__ import annotations

import json
import re

_VERBS = r"(?:close|delete|remove|shut|exit|quit|switch|click|tap|press|pause|resume|scroll|mute|unmute|rename|minimi[sz]e|maximi[sz]e)"
_LEAD = r"^\W*(?:(?:hey|ok|okay|so|and|yeah|um|please|now|also|even|igrus|can you|could you|will you|would you)[, ]+)*"
_START = re.compile(_LEAD + r"(?:go ahead and )?" + _VERBS + r"\b", re.I)
_WANT = re.compile(r"\bi (?:want|wanted|need|needed)(?: you)? to " + _VERBS + r"\b", re.I)
_BROWSING = re.compile(r"\b(?:close|delete|remove)\b.*\b(?:tabs?|page|website|browser|chrome|brave|opera|edge|firefox)\b",
                       re.I)
_NOT = re.compile(r"^\W*(?:how|why|what|should|is|are|does|did|when (?:do|does|did|is|are|will|should|can))\b"
                  r"|\b(?:do not|don'?t|never)\b", re.I)

ACTIONS = ["none", "close_tab", "switch_tab", "close_program", "open", "click", "type", "press_enter",
           "scroll_down", "scroll_up", "play_pause", "volume_up", "volume_down", "mute", "back", "forward",
           "new_tab", "delete_file", "rename_file"]
BROWSERS = ["", "chrome", "brave", "edge", "opera gx", "firefox"]
SCHEMA = {
    "type": "object",
    "properties": {"action": {"type": "string", "enum": ACTIONS}, "target": {"type": "string"},
                   "browser": {"type": "string", "enum": BROWSERS}, "new_name": {"type": "string"}},
    "required": ["action", "target", "browser", "new_name"],
}
PROMPT = """Turn the user's latest request into one action on their Windows laptop. Reply with JSON only.
- close_tab / switch_tab: a web page or tab; target is its name as the user said it. Wanting to "close", "delete" or "remove" a website or page means close_tab.
- close_program: a whole program, app or window, not a web page. open: an app or website. click: a button or link; target is its label.
- type: target is the exact words to type. delete_file / rename_file: target is the file name with its ending.
- browser: only if one is named, otherwise "".
- none: anything else, including questions, or if you are unsure.
Use the earlier messages only to work out what "it" or "that" means."""

_FIXED = {"press_enter": "press enter", "scroll_down": "scroll down", "scroll_up": "scroll up",
          "play_pause": "pause", "volume_up": "volume up", "volume_down": "volume down", "mute": "mute",
          "back": "go back", "forward": "go forward", "new_tab": "new tab"}


def looks_like_action(text: str) -> bool:
    return not _NOT.search(text) and bool(_START.match(text) or _WANT.search(text) or _BROWSING.search(text))


def messages(text: str, recent: list[str]) -> list[dict]:
    earlier = "\n".join(f"- {line[:200]}" for line in recent[-4:])
    return [{"role": "system", "content": PROMPT},
            {"role": "user", "content": f"Earlier messages from the user:\n{earlier or '- none'}\n\nLatest: {text[:600]}"}]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def command(reply: str, text: str, recent: list[str]) -> str | None:
    """The ordinary command for the model's choice, or None if it cannot be trusted."""
    try:
        data = json.loads(reply)
        action, target = data["action"], " ".join(str(data.get("target", "")).split()).strip(" .\"'")
        browser = str(data.get("browser", ""))
        new_name = " ".join(str(data.get("new_name", "")).split())
    except (ValueError, KeyError, TypeError):
        return None
    if action not in ACTIONS or browser not in BROWSERS:
        return None
    suffix = f" in {browser}" if browser and browser in text.lower() else ""
    if action in _FIXED:
        return _FIXED[action] + (suffix if action not in ("play_pause", "volume_up", "volume_down", "mute") else "")
    # The name must have been said: now for typing and files, or earlier for "close it".
    said_now, said = _words(text), _words(" ".join([text, *recent[-4:]]))
    allowed = said_now if action in ("type", "delete_file", "rename_file") else said
    if not target or not _words(target) <= allowed:
        return None
    if action == "type":
        return f"type {target}" if target.lower() in text.lower() else None
    if action == "delete_file":
        return f"delete {target}"
    if action == "rename_file":
        return f"rename {target} to {new_name}" if new_name and _words(new_name) <= said_now else None
    return {"close_tab": f"close the {target} tab", "switch_tab": f"switch to the {target} tab",
            "close_program": f"close {target}", "open": f"open {target}", "click": f"click {target}"}[action] + suffix
