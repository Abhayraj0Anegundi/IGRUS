"""Everyday requests that must not reach the chat model, which cannot do anything.

Each one is either done with a fixed key or system call, or answered honestly. Anything that could
change or lose something waits for "yes", through Hands.
"""

from __future__ import annotations

import re

from .assist import sites
from .core.tools import ToolError

_LEAD = r"^\W*(?:(?:hey|ok|okay|so|and|yeah|um|please|now|igrus|can you|could you|will you|would you)[, ]+)*"
_TAIL = r"(?: for me| please| now| a bit| a little)*[.?! ]*$"
_THIS = r"(?:(?:the|this|my) )?"
_MACHINE = r"(?:the |my |this )?(?:laptop|computer|pc|system)"


def _command(pattern: str) -> re.Pattern:
    return re.compile(_LEAD + "(?:" + pattern + ")" + _TAIL, re.I)


# pattern, key, reply, does it work without a window, does it wait for "yes"
_KEYS = [(_command(pattern), key, reply, anywhere, ask) for pattern, key, reply, anywhere, ask in (
    (r"(?:increase|raise) (?:the )?volume|turn (?:the )?(?:volume|sound) up|turn up the (?:volume|sound)",
     "volume up", "Louder.", True, False),
    (r"(?:decrease|lower|reduce) (?:the )?volume|turn (?:the )?(?:volume|sound) down|turn down the (?:volume|sound)",
     "volume down", "Quieter.", True, False),
    (rf"skip(?: {_THIS}(?:song|video|track))?(?: one)?", "next track", "Next one.", True, False),
    (r"show (?:me )?(?:the |my )?desktop|minimi[sz]e (?:everything|all(?: windows)?)", "show desktop",
     "Here is your desktop.", True, False),
    (r"switch (?:the )?windows?", "switch window", "Switched.", True, False),
    (r"take a screen ?shot|screen ?shot(?: this)?", "screenshot",
     "Screenshot saved in your Pictures, Screenshots folder.", True, False),
    (r"scroll (?:(?:all the way )?to the )?bottom|go to the bottom(?: of the page)?", "bottom", "At the bottom.",
     False, False),
    (r"scroll (?:(?:all the way )?to the )?top|go to the top(?: of the page)?", "top", "At the top.", False, False),
    (rf"(?:refresh|reload)(?: {_THIS}page)?", "refresh", "Refreshed.", False, False),
    (r"zoom in", "zoom in", "Zoomed in.", False, False),
    (r"zoom out", "zoom out", "Zoomed out.", False, False),
    (r"reset (?:the )?zoom", "zoom reset", "Normal size.", False, False),
    (r"(?:(?:go|make it|exit|leave) )?full ?screen(?: mode)?", "full screen", "Done.", False, False),
    (r"copy(?: (?:that|this|it|the selection))?", "copy", "Copied.", False, False),
    (r"select (?:all|everything)", "select all", "Selected everything.", False, False),
    (rf"print(?: {_THIS}(?:page|document))?", "print", "I opened the print window.", False, False),
    (rf"bookmark(?: {_THIS}page)?", "bookmark", "Bookmark window opened.", False, False),
    (r"open (?:an? )?(?:new )?(?:incognito|private)(?: window| tab)?", "incognito", "Private window opened.",
     False, False),
    (r"paste(?: (?:that|it|this|here))?", "paste", "Pasted.", False, True),
    (r"undo(?: (?:that|it))?", "undo", "Undone.", False, True),
    (rf"save(?: {_THIS}(?:file|document)| it| this)?", "save", "Saved.", False, True),
)]
_MINIMISE = _command(r"minimi[sz]e(?: (?:this|the|current))?(?: window| it)?")
_MAXIMISE = _command(r"maximi[sz]e(?: (?:this|the|current))?(?: window| it)?")
_SET_VOLUME = _command(r"(?:set|change|put|turn) (?:the )?volume (?:to |at )(\d{1,3})(?: ?percent| ?%)?")
_PLAY = _command(r"play (?:me )?(?!(?:a |the )?(?:game|quiz|chess|role)\b|as\b|with\b|it\b|that\b|this\b|them\b)(.+?)")
_LOCK = _command(rf"lock (?:{_MACHINE}|the screen|my screen)")
_POWER = _command(rf"(shut ?down|turn off|power off|switch off|restart|reboot) {_MACHINE}")
_SLEEP = _command(rf"(?:put {_MACHINE} to sleep|sleep {_MACHINE})")
_KEEP_ON = _command(r"(?:cancel|stop|abort) (?:the )?(?:shut ?down|restart|reboot)")
_SETTINGS = (
    (re.compile(r"\bbrightness\b", re.I), "ms-settings:display", "display"),
    (re.compile(r"\bwi-?fi\b", re.I), "ms-settings:network-wifi", "Wi-Fi"),
    (re.compile(r"\bblue ?tooth\b", re.I), "ms-settings:bluetooth", "Bluetooth"),
)
_CHANGE_SETTING = re.compile(
    _LEAD + r"(?:turn|switch|increase|decrease|raise|lower|reduce|set|change|enable|disable|connect)\b"
    r".*\b(?:brightness|wi-?fi|blue ?tooth)\b", re.I)
# Things IGRUS cannot do. Said plainly, so the chat model never pretends otherwise.
_CANNOT = (
    (_command(r"empty (?:the )?(?:recycle bin|trash)"),
     "I will not empty the Recycle Bin, because that deletes for good. Right-click it and choose Empty."),
    (re.compile(_LEAD + r"send (?:an? )?(?:e-?mail|mail|message|text|whats ?app)\b", re.I),
     "I cannot send messages on my own. Open the chat or mail, click in the box, then say: type, followed by your "
     "words. I will ask before pressing Enter."),
    (re.compile(_LEAD + r"(?:call|phone|ring|dial) (?!(?:it|me|this|that|him|her|them)\b)(?:my )?\w+[.?! ]*$", re.I), "I cannot make phone calls."),
    (re.compile(_LEAD + r"(?:start|stop|use) (?:a |the )?stop ?watch\b", re.I),
     "I have no stopwatch. I can set a timer, for example: set a timer for 5 minutes."),
    (re.compile(_LEAD + r"(?:what(?:'s| is) on my screen|look at my screen|read (?:my |the )?(?:screen|notifications))",
                re.I), "I cannot see your screen or your notifications."),
    (_command(r"format (?:the |my )?(?:[a-z] )?(?:drive|disk)"), "I will not format a drive."),
    (_command(r"(?:create|make) (?:a |an )?(?:new )?(?:empty )?(?:text )?(?:file|folder)"),
     "What should I call it? Say, for example: create a file called ideas, or create a folder called work."),
    (_command(r"download (?:this|that|it)(?: (?:file|page|video))?"),
     "I cannot download things by myself. Say click, followed by the name of the download button."),
    (_command(r"(?:set|start) (?:an? )?(?:timer|alarm)"),
     "For when? Say, for example: set a timer for 5 minutes, or set an alarm for 7 am."),
    (_command(r"turn off (?:the |my )?(?:screen|monitor|display)"),
     "I cannot switch only the screen off. Say lock my laptop, or put my laptop to sleep."),
)


def handle(hands, said: str, text: str, program: str | None) -> bool:
    """True if this was one of these requests. `said` is what the user said; `text` has no "in <browser>"."""
    for pattern, key, reply, anywhere, ask in _KEYS:
        if not pattern.match(text):
            continue
        window = None
        if not anywhere:
            window = hands._browser_window(program) if program else hands._typing_window()
        if key == "paste":
            hands._not_into_a_terminal_panel(window)
        if not ask:
            hands._send_key(key, window)
            return hands._say(said, reply)
        return hands._ask(said, f"{key.capitalize()} in {window.label}?", window.title,
                          lambda: hands._send_key(key, window) or reply)
    if _MINIMISE.match(text) or _MAXIMISE.match(text):
        window = hands._window()
        small = bool(_MINIMISE.match(text))
        hands.system.show(window, "minimise" if small else "maximise")
        return hands._say(said, f"{'Minimised' if small else 'Maximised'} {window.program.removesuffix('.exe')}.")
    match = _SET_VOLUME.match(text)
    if match:
        percent = min(int(match.group(1)), 100)
        hands.system.set_volume(percent)
        return hands._say(said, f"Volume set to about {percent - percent % 2} percent.")
    match = _PLAY.match(text)
    if match and not sites.youtube_request(text):
        wanted = re.sub(r"^(?:some|a|any) ", "", match.group(1).strip(), flags=re.I)
        hands.controller.play_video(said, f"play {wanted} on youtube", program)
        return True
    if _LOCK.match(text):
        hands.system.lock()
        return hands._say(said, "Locked.")
    match = _POWER.match(text)
    if match:
        restart = match.group(1).lower() in ("restart", "reboot")
        verb = "Restart" if restart else "Shut down"
        return hands._ask(
            said, f"{verb} the laptop?", "It happens 30 seconds after you confirm. Unsaved work may be lost.",
            lambda: hands.system.power("restart" if restart else "shutdown")
            or f"{verb} in 30 seconds. Say \"cancel the {'restart' if restart else 'shutdown'}\" to stop it.",
            strict=True)
    if _KEEP_ON.match(text):
        hands.system.power("cancel")
        return hands._say(said, "Cancelled. The laptop stays on.")
    if _SLEEP.match(text):
        return hands._ask(said, "Put the laptop to sleep?", "I stop hearing you until it wakes.",
                          lambda: hands.system.power("sleep") or "Going to sleep.", strict=True)
    if _CHANGE_SETTING.match(text):
        for pattern, page, label in _SETTINGS:
            if pattern.search(text):
                hands.system.settings_page(page)
                return hands._say(said, f"I cannot change {label} myself, so I opened its settings page.")
    for pattern, reply in _CANNOT:
        if pattern.match(text):
            raise ToolError(reply)
    return False
