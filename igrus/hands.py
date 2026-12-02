"""Spoken or typed commands that act on other programs and files.

Only exact commands from the user reach this module; the language model cannot call it. Anything that
types, clicks, sends, closes, renames or deletes is described first and waits for "yes".
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from . import everyday
from .core import confirm
from .core.tools import ToolError
from .online import watching
from .files import changes
from .files.access import inside, is_secret, skip_folder
from .assist import sites
from .system import browsers, desktop, watch
from .ui.cards import Notice

_LEAD = r"^\W*(?:(?:hey|ok|okay|so|and|yeah|um|please|now|igrus|can you|could you|will you|would you)[, ]+)*"
_TAIL = r"(?: for me| please| now)*[.?! ]*$"


def _command(pattern: str) -> re.Pattern:
    return re.compile(_LEAD + "(?:" + pattern + ")" + _TAIL, re.I)


_VIDEO = r"(?: (?:the |that |this )?(?:video|music|song|it))?"
_IMMEDIATE = [(_command(pattern), key, reply) for pattern, key, reply in (
    (rf"(?:press )?(?:play|pause|resume){_VIDEO}", "play", "Done."),
    (r"(?:play )?(?:the )?next (?:song|video|track)", "next track", "Next one."),
    (r"(?:play )?(?:the )?previous (?:song|video|track)", "previous track", "Going back one."),
    (r"(?:turn (?:the )?)?volume up|turn up the volume|louder", "volume up", "Louder."),
    (r"(?:turn (?:the )?)?volume down|turn down the volume|quieter", "volume down", "Quieter."),
    (r"(?:un)?mute(?: the (?:sound|volume|laptop|computer))?", "mute", "Done."),
    (r"scroll down", "scroll down", "Scrolled down."),
    (r"scroll up", "scroll up", "Scrolled up."),
    (r"go back", "back", "Going back."),
    (r"go forward", "forward", "Going forward."),
    (r"(?:open )?(?:a )?new tab", "new tab", "New tab."),
)]
_MEDIA = {"play", "next track", "previous track", "volume up", "volume down", "mute"}  # need no window
_ENTER = _command(r"(?:press|hit) (?:the )?enter(?: key)?")
_CLOSE_TAB = _command(r"close (?:the |this )?tab")
_TYPE = re.compile(_LEAD + r"type(?: out| in)?[:,]? (?!of\b)(.+)$", re.I | re.S)
_CLICK = _command(r"(?:click|tap)(?: on)? (?:the )?(.+?)(?: button| link)?")
_CLOSE = _command(r"(?:close|quit) (?:the |my )?(.+?)(?: app| application| program| window)?")
_FILE = r"([^\\/:*?\"<>|]+?\.[A-Za-z0-9]{1,8})"
_DELETE = _command(rf"delete (?:the |my )?(?:file )?(?:called |named )?{_FILE}")
_RENAME = _command(rf"rename (?:the |my )?(?:file )?(?:called |named )?{_FILE} (?:to|as) ([^\\/:*?\"<>|]+?)")
_NAMED_FILE = (r"(?:the |my )?(?:text )?(?:file )?(?:called |named )?"
               r"([^\\/:*?\"<>|]+?(?:\.| dot )[A-Za-z0-9]{1,8})")
_MOVE = _command(rf"(move|copy) {_NAMED_FILE} (?:in)?to (?:the |my )?(.+?)(?: folder| directory)?")
_APPEND = _command(r"(?:add|append|write) (?:a (?:new )?line (?:saying |that says )?|the (?:line|words?) )?"
                   rf"(.+) (?:to|into|in) {_NAMED_FILE}")
_REPLACE = _command(rf"(?:replace (.+?) with|change (.+?) to) (.+) in {_NAMED_FILE}")
_REMOVE = _command(rf"(?:remove|delete|erase) (?:the (?:line|words?) )?(.+) from {_NAMED_FILE}")
_FILE_REQUEST = _command(r"(?:add|append|write|replace|change|remove|delete|erase|move|copy|rename) .*"
                         r"[\w)](?:\.| dot )(?:txt|md|csv|log|json|yaml|yml|docx?|pdf|xlsx?|pptx?|[a-z]xt|tx[a-z])\b.*")
# Asking to change one of these is answered honestly instead of being passed to the chat model.
_NOT_EDITABLE = (".doc", ".docx", ".pdf", ".xls", ".xlsx", ".ppt", ".pptx", ".py", ".js", ".html", ".css", ".bat",
                 ".cmd", ".ps1", ".ini", ".xml")
_MAKE = _command(r"(?:create|make) (?:a |an )?(?:new )?(?:empty )?(?:(text) )?(file|folder) "
                 r"(?:called |named )?([^\\/:*?\"<>|]+?)(?: (?:in|inside) (?:the |my )?(.+?)(?: folder)?)?")
_BROWSER = r"(google chrome|chrome|brave|microsoft edge|edge|opera gx|opera|firefox|vivaldi)(?: browser)?"
_IN_BROWSER = re.compile(
    r",?(?: (?:even|also|too))? (?:in|on|from) (?:my |the )?" + _BROWSER + r"(?: page| website| too)?(?=[.?! ]*$)",
    re.I)
_CLOSE_CURRENT = _command(r"close (?:this|the current) (?:page|website)")
_TAB = _command(r"(?:close|delete|remove|exit|shut) (?:the |my |that )?(.+?) (?:tabs?|page|website|site|web ?page)")
_TAB_IN = _command(r"(?:close|delete|remove|exit|shut) (?:the |my |that )?(.+?)")  # only with "in <browser>"
_SWITCH = _command(r"(?:switch to|go to|show(?: me)?) (?:the |my )?(.+?) tab")
_OPEN_IN = _command(r"(?:open|go to|launch|visit|search(?: for)?) (?:up )?(?:the |my )?(.+?)")
_RISKY_CONTROL = re.compile(
    r"\b(?:delete|remove|send|pay|buy|order|submit|post|publish|discard|reset|format|uninstall|sign out|log ?out)\b", re.I)
_NO = re.compile(r"^\W*(?:no|nope|cancel|don'?t|stop|never ?mind)[.! ]*$", re.I)


# Requests to dictate, however politely or wherever in the sentence, for deciding what NOT to save.
# Deliberately wider than what IGRUS acts on: losing a line of history is better than keeping a secret.
_FILLERS = r"(?:(?:just|quickly|also|kindly|then|simply|please)[, ]+)*"
_DICTATION = re.compile(
    r"((?:"
    + _LEAD + _FILLERS
    + r"(?:(?:i(?:'d| would)? (?:want|need|like)(?: you)? to|go ahead and)\s+)?" + _FILLERS
    + r"(?:(?:in|into|inside) (?:the |my )?\w+(?: \w+)?[, ]+)?"  # "in notepad type ..."
    + r"|(?:\b(?:and|then)\b|[,;:])\s*" + _FILLERS
    # "open notepad please type ...": an instruction about a program, then dictation
    + r"|" + _LEAD + r"(?:open|launch|start|click|go to|switch to)\b[^.?!]{0,80}?\b" + _FILLERS
    + r")(?:type|dictate|key in|enter the text)(?: out| in)?\b[:,]?)(?!\s+of\b)\s*\S.*", re.I | re.S)
NOT_SAVED = "[not saved]"


def for_history(user: str, reply: str) -> tuple[str, str]:
    """What may be written to disk for one exchange. Dictated words and file edits are left out,
    along with the reply, which can quote them or the title of the window."""
    said = user.strip()
    if _DICTATION.search(said):
        return _DICTATION.sub(lambda m: f"{m.group(1)} {NOT_SAVED}", said), f"[a typing request; {NOT_SAVED[1:-1]}]"
    if any(pattern.match(said) for pattern in (_APPEND, _REPLACE, _REMOVE)):
        return f"edit a text file {NOT_SAVED}", f"[a file edit; {NOT_SAVED[1:-1]}]"
    return user, reply


def without_dictation(user: str) -> str:
    """For the conversation kept in memory, which later requests may send to a search."""
    return _DICTATION.sub(lambda m: f"{m.group(1)} {NOT_SAVED}", user)


def claims_whole_sentence(text: str) -> bool:
    """Dictation may contain "and then"; it must not be split into steps."""
    return any(pattern.match(text.strip()) for pattern in (_TYPE, _APPEND, _REPLACE, _REMOVE))


def _dotted(name: str) -> str:
    """Speech writes "notes dot txt"."""
    return re.sub(r" dot (?=[A-Za-z0-9]{1,8}$)", ".", name.strip(), flags=re.I)


class Hands(QObject):
    finished = Signal(str)

    def __init__(self, controller, system=desktop, find_files: Callable | None = None, web=browsers) -> None:
        super().__init__()
        self.controller = controller
        self.system = system
        self.web = web
        self.last_tab = ""  # what "it" refers to
        self.find_files = find_files or self._find_files
        self.last_window: desktop.Window | None = None
        self.pending: tuple[str, Callable[[], str], float] | None = None
        self.finished.connect(self._report)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.remember_window)

    def start(self) -> None:
        self.timer.start(400)

    def stop(self) -> None:
        self.timer.stop()

    def remember_window(self) -> None:
        """Which program the user was last in, since asking IGRUS may bring IGRUS to the front."""
        try:
            window = self.system.foreground()
        except OSError:
            return
        if window:
            self.last_window = window

    # ---- routing --------------------------------------------------------

    def handle(self, text: str) -> bool:
        text = text.strip()
        if self._answer(text):
            return True
        try:
            return self._act(text)
        except ToolError as exc:
            self.controller.chain.fail()
            return self._say(text, str(exc))
        except OSError as exc:
            self.controller.chain.fail()
            return self._say(text, f"Windows would not do that: {exc}")

    def _say(self, text: str, reply: str) -> bool:
        self.controller._reply_directly(text, reply)
        return True

    def _window(self) -> desktop.Window:
        self.remember_window()
        if self.last_window is None:
            raise ToolError("I do not know which window you mean. Click on it once and ask again.")
        return self.last_window

    def _typing_window(self) -> desktop.Window:
        window = self._window()
        if window.is_terminal:
            raise ToolError("That window is a terminal or system tool. I will not type or click in it.")
        return window

    def _not_into_a_terminal_panel(self, window: desktop.Window) -> None:
        if window.has_terminal_panel:
            raise ToolError(f"{window.program.removesuffix('.exe')} has a built-in terminal, so I will not press "
                            "Enter or paste in it.")

    def _send_key(self, key: str, window: desktop.Window | None) -> None:
        if window:
            self.system.focus(window)
        self.system.press(key)

    def _browser_window(self, program: str) -> desktop.Window:
        found = self.web.windows(program)
        if not found:
            raise ToolError(f"{browsers.LABELS[program]} is not open.")
        return found[0]

    def _act(self, text: str) -> bool:
        if not _TYPE.match(text) and self._change_file(text):
            return True
        said, program = text, None
        suffix = _IN_BROWSER.search(text)
        if suffix and not _TYPE.match(text):  # dictation keeps every word
            program = browsers.NAMES[suffix.group(1).lower()]
            text = (text[:suffix.start()] + text[suffix.end():]).strip()
        words, link, when = self.controller.last_watch
        if words and time.monotonic() - when < 300 and watching.asks_again(text):
            self.controller.show_video(said, words, link, program)
            return True
        # "show me that on YouTube": play it, rather than listing links.
        if not any(pattern.match(text) for pattern, _, _ in _IMMEDIATE) and watching.wants_to_watch(text):
            self.controller.play_video(said, text, program)
            return True
        if program and self._open_in(said, text, program):
            return True
        if _CLOSE_CURRENT.match(text):
            text = "close tab"
        match = _SWITCH.match(text)
        if match:
            return self._switch(said, match.group(1), program)
        if not _CLOSE_TAB.match(text):
            match = _TAB.match(text) or (program and _TAB_IN.match(text))
            if match and match.group(1).lower() not in ("a", "the", "new"):
                return self._close_tabs(said, match.group(1), program)
        for pattern, key, reply in _IMMEDIATE:
            if pattern.match(text):
                window = None
                if key not in _MEDIA:
                    window = self._browser_window(program) if program else self._typing_window()
                self._send_key(key, window)
                return self._say(said, reply)
        if everyday.handle(self, said, text, program):
            return True
        if _ENTER.match(text):
            window = self._browser_window(program) if program else self._typing_window()
            self._not_into_a_terminal_panel(window)
            return self._ask(text, f"Press Enter in {window.label}?", "This can send a message or submit a form.",
                             lambda: self._send_key("enter", window) or "Pressed Enter.", strict=True)
        if _CLOSE_TAB.match(text):
            window = self._browser_window(program) if program else self._typing_window()
            return self._ask(text, f"Close the current tab in {window.label}?", window.title,
                             lambda: self._send_key("close tab", window) or "Tab closed.")
        match = _TYPE.match(text)
        if match:
            words = self.system.printable(match.group(1).strip())
            window = self._typing_window()
            return self._ask(text, f"Type this into {window.label}?", words, lambda: self._type(window, words))
        match = _CLICK.match(text)
        if match:
            name = match.group(1).strip()
            window = self._browser_window(program) if program else self._typing_window()
            self.controller.background(text, lambda: self.system.find_controls(window, name),
                                       lambda found: self._ask_to_click(text, window, name, found))
            return True
        match = _RENAME.match(text.replace(" dot ", "."))
        if match:
            return self._rename(text, match.group(1).strip(), match.group(2).strip())
        match = _DELETE.match(text.replace(" dot ", "."))
        if match:
            return self._delete(text, match.group(1).strip())
        match = _CLOSE.match(text)
        if match:
            return self._close(text, match.group(1).strip().lower())
        if _FILE_REQUEST.match(text):
            return self._say(said, "I did not change anything: I could not make out that request. Say it like: "
                                   "add milk to groceries dot txt.")
        return False

    def _ask_to_click(self, said: str, window: desktop.Window, name: str, found: list) -> None:
        """One match is confirmed by its real name; several are never guessed between."""
        if not found:
            raise ToolError(f"I could not find a button or link called {name} in {window.label}.")
        if len(found) > 1:
            listed = "; ".join(f"{c.name} ({c.kind.lower()}{' in ' + c.context if c.context else ''})"
                               for c in found[:4])
            raise ToolError(f"{len(found)} controls match {name}, so I clicked nothing: {listed}. "
                            "Say a fuller name, or click it yourself.")
        control = found[0]
        self._ask(said, f"Click the {control.kind.lower()} \"{control.name}\" in {window.label}?",
                  f"{window.title}\n{control.context}".strip(),
                  lambda: f"Clicked {self.system.click(window, name, control)}.",
                  strict=bool(_RISKY_CONTROL.search(control.name)))

    def _type(self, window: desktop.Window, words: str) -> str:
        self.system.focus(window)
        self.system.type_text(words)
        return "Typed it. Say \"press enter\" if you want to send it."

    def _close(self, text: str, name: str) -> bool:
        if name in ("this", "it", "this window", "window"):
            targets = [self._window()]
        else:
            wanted = watch._NAMES.get(name, name).replace(" ", "")
            targets = [w for w in self.system.windows() if w.program.lower().removesuffix(".exe") == wanted]
        if not targets:
            if name not in watch._NAMES and not any(a.name.lower() == name for a in self._apps()):
                if self._matching(name, None):
                    return self._close_tabs(text, name, None)
                return False  # "close the chart" and the like are not programs
            return self._say(text, f"I do not see {name} open.")
        if any(w.program.lower() in ("explorer.exe", "python.exe", "pythonw.exe") for w in targets) and name not in (
                "this", "it", "this window", "window"):
            return self._say(text, "I will not close that by name. Click its window and say \"close this window\".")
        what = targets[0].label if len(targets) == 1 else f"all {len(targets)} {name} windows"

        def run() -> str:
            for window in targets:
                self.system.close(window)
            return f"I asked {name if len(targets) > 1 else targets[0].program.removesuffix('.exe')} to close."

        return self._ask(text, f"Close {what}?", "The program can still ask you to save your work.", run)

    def _apps(self) -> list:
        assistant = self.controller.assistant
        return (assistant.apps or []) if assistant else []

    # ---- browsers -------------------------------------------------------

    def _open_in(self, said: str, text: str, program: str) -> bool:
        video = sites.youtube_request(text)
        match = _OPEN_IN.match(text)
        if video:
            title, address = f"{video[0]} on YouTube", video[1]
        elif match and not re.fullmatch(r"(?:a )?new tab", match.group(1), re.I) and not re.search(
                r"\b(?:type|dictate)\b", match.group(1), re.I):
            name = match.group(1).strip()
            site = sites.find(name)
            title, address = site or (name, sites.web_search(name))
        else:
            return False
        self.web.open_in(program, address)
        self.last_tab = title
        return self._say(said, f"Opening {title} in {browsers.LABELS[program]}.")

    def _matching(self, name: str, program: str | None) -> list:
        """Open tabs whose title has every word of the name."""
        if name.lower() in ("chart", "panel", "this", "current", "it", "that"):
            return []
        found = self.web.tabs(self.web.windows(program))
        for words in (name.lower().split(), [w for w in name.lower().split() if w != "google"]):
            matches = [t for t in found if words and all(w in t.name.lower() for w in words)]
            if matches:
                return matches
        return []

    def _tabs_named(self, name: str, program: str | None) -> tuple[str, list]:
        name = name.strip(" .?!,\"'")
        if name.lower() in ("it", "that", "that page") and self.last_tab:
            name = self.last_tab
        where = browsers.LABELS[program] if program else "your browsers"
        if not self.web.windows(program):
            raise ToolError(f"{where if program else 'No browser'} is not open. Nothing was changed.")
        found = self._matching(name, program)
        if not found:
            raise ToolError(f"I cannot see a tab called {name} in {where}. Nothing was changed.")
        self.last_tab = name
        return name, found

    def _switch(self, said: str, name: str, program: str | None) -> bool:
        def work():
            tab = self._tabs_named(name, program)[1][0]
            self.system.focus(tab.window)
            if not self.web.select(tab):
                raise ToolError("The browser would not switch to that tab.")
            return tab

        self.controller.background(said, work, lambda tab: self._say(said, f"Here is {tab.name[:60]}."))
        return True

    def _close_tabs(self, said: str, name: str, program: str | None) -> bool:
        self.controller.background(said, lambda: self._tabs_named(name, program),
                                   lambda found: self._ask_to_close(said, program, *found))
        return True

    def _ask_to_close(self, said: str, program: str | None, name: str, found: list) -> None:
        titles = "\n".join(f"{browsers.LABELS.get(t.window.program.lower(), t.window.program)}: {t.name[:70]}"
                           for t in found)
        what = f"the tab \"{found[0].name[:50]}\"" if len(found) == 1 else f"{len(found)} tabs matching {name}"

        def run() -> str:
            done = 0
            # From the last tab backwards, so the positions of the others do not move.
            for tab in sorted(found, key=lambda t: (t.window.handle, -t.index)):
                if self.web.close(tab):
                    time.sleep(0.4)
                    done += 1
            # Look again: only say what really happened.
            left = len(self._matching(name, program))
            if left:
                raise ToolError(f"I could not close all of them: {left} matching {name} still open.")
            if not done:
                raise ToolError(f"I did not close anything. The tab {name} had already changed.")
            return f"Closed. No tab matching {name} is open now."

        self._ask(said, f"Close {what}?", titles, run)

    # ---- files ----------------------------------------------------------

    def _allowed(self) -> list[Path]:
        skills = self.controller.skills
        return skills.access.folders() if skills else []

    def _find_files(self, name: str) -> list[Path]:
        """Files with exactly this name inside the folders the user has allowed."""
        wanted, found, seen = name.lower(), [], 0
        allowed = self._allowed()
        for folder in allowed:
            for root, directories, files in os.walk(folder):
                directories[:] = [d for d in directories if not skip_folder(d)]
                found += [path for path in (Path(root) / f for f in files if f.lower() == wanted)
                          if any(inside(path, a) for a in allowed)]  # not through a shortcut leading out
                seen += len(files)
                if seen > 50_000:
                    return found
        return found

    def _sounds_like(self, name: str) -> Path | None:
        """The one text file with this name when speech got the ending wrong."""
        stem = Path(name).stem
        found = [path for ending in changes.EDITABLE for path in self.find_files(stem + ending)]
        return found[0] if len(found) == 1 else None

    def _one_file(self, name: str) -> Path:
        found = self.find_files(name)
        if not found and Path(name).suffix.lower() not in (*changes.EDITABLE, *_NOT_EDITABLE):
            close = self._sounds_like(name)
            found = [close] if close else []
        if not found:
            hint = "" if self._allowed() else (" You have not allowed any yet: ask me to search your documents "
                                               "and choose Always.")
            raise ToolError(f"I found no file called {name} in the folders you have allowed.{hint}")
        if len(found) > 1:
            raise ToolError(f"There are {len(found)} files called {name}, so I did nothing.")
        if not any(inside(found[0], root) for root in self._allowed()):
            raise ToolError(f"{name} is really somewhere you have not allowed, so I will leave it alone.")
        if is_secret(found[0]):
            raise ToolError(f"{name} looks like it holds passwords or keys, so I will leave it alone.")
        return found[0]

    def _delete(self, text: str, name: str) -> bool:
        self.controller.background(text, lambda: self._one_file(name), lambda path: self._ask_to_delete(text, path))
        return True

    def _ask_to_delete(self, text: str, path: Path) -> None:
        def run() -> str:
            self.system.recycle(path)
            return f"Moved {path.name} to the Recycle Bin."

        self._ask(text, f"Delete {path.name}? It goes to the Recycle Bin.", str(path), run, strict=True)

    def _rename(self, text: str, old: str, new: str) -> bool:
        self.controller.background(text, lambda: self._one_file(old), lambda path: self._ask_to_rename(text, path, new))
        return True

    def _ask_to_rename(self, text: str, path: Path, new: str) -> None:
        if not Path(new).suffix:
            new += path.suffix
        target = path.with_name(new)
        if new in (".", "..") or is_secret(target):
            raise ToolError("I will not use that name.")
        if target.exists():
            raise ToolError(f"A file called {new} already exists, so I did nothing.")

        def run() -> str:
            path.rename(target)  # Windows refuses to overwrite
            return f"Renamed it to {new}."

        self._ask(text, f"Rename {path.name} to {new}?", str(path), run)

    def _change_file(self, text: str) -> bool:
        """Create, move, copy or edit. Each one is described and waits for "yes"."""
        match = _MAKE.match(text)
        if match:
            return self._make(text, match.group(2).lower(), _dotted(match.group(3).strip(" \"'")),
                              match.group(4))
        match = _MOVE.match(text)
        if match:
            return self._transfer(text, match.group(1).lower() == "copy", _dotted(match.group(2)),
                                  match.group(3).strip(" \"'"))
        match = _APPEND.match(text)
        if match:
            return self._edit(text, _dotted(match.group(2)), "add", match.group(1).strip(" \""))
        match = _REPLACE.match(text)
        if match:
            old = (match.group(1) or match.group(2)).strip(" \"")
            return self._edit(text, _dotted(match.group(4)), "replace", old, match.group(3).strip(" \""))
        match = _REMOVE.match(text)
        if match:
            return self._edit(text, _dotted(match.group(2)), "remove", match.group(1).strip(" \""))
        return False

    def _make(self, said: str, kind: str, name: str, where: str | None) -> bool:
        if kind == "file":
            suffix = Path(name).suffix.lower()
            if not suffix:
                name += ".txt"
            elif suffix not in changes.EDITABLE:
                raise ToolError("I only create plain text files, such as .txt, .md or .csv.")
        if name.strip(". ") == "" or is_secret(Path(name)):
            raise ToolError("I will not use that name.")
        roots = self._allowed()
        if not roots:
            raise ToolError("You have not allowed any folder yet: ask me to search your documents and choose Always.")
        def work() -> Path:
            if not where:
                return next((r for r in roots if r.name.lower() == "documents"), roots[0])
            found = changes.find_folders(where.strip(" \"'"), roots)
            if len(found) != 1:
                raise ToolError(f"I {'found no' if not found else 'found more than one'} folder called {where}.")
            return found[0]

        self.controller.background(said, work, lambda parent: self._ask_to_make(said, kind, name, parent))
        return True

    def _ask_to_make(self, said: str, kind: str, name: str, parent: Path) -> None:
        target = parent / name
        if target.exists():
            raise ToolError(f"{name} already exists in {parent.name}, so I did nothing.")

        def run() -> str:
            if kind == "folder":
                target.mkdir()
            else:
                target.touch(exist_ok=False)
            return f"Created the {kind} {name} in {parent.name}."

        self._ask(said, f"Create the {kind} {name} in {parent.name}?", str(target), run)

    def _transfer(self, said: str, copy: bool, name: str, folder: str) -> bool:
        def work():
            return self._one_file(name), changes.find_folders(folder, self._allowed())

        self.controller.background(said, work,
                                   lambda r: self._ask_to_transfer(said, copy, folder, *r))
        return True

    def _ask_to_transfer(self, said: str, copy: bool, folder: str, source: Path, found: list) -> None:
        if not found:
            raise ToolError(f"I found no folder called {folder} in the folders you have allowed, so I did nothing.")
        if len(found) > 1:
            raise ToolError(f"There are {len(found)} folders called {folder}, so I did nothing.")
        target = found[0] / source.name
        if target.exists():
            raise ToolError(f"{found[0].name} already has a file called {source.name}, so I did nothing.")
        verb, done = ("Copy", "Copied") if copy else ("Move", "Moved")

        def run() -> str:
            changes.transfer(source, target, copy)
            return f"{done} {source.name} to {found[0].name}."

        self._ask(said, f"{verb} {source.name} to {found[0].name}?", f"From {source}\nTo {target}", run)

    def _edit(self, said: str, name: str, kind: str, words: str, new: str = "") -> bool:
        suffix = Path(name).suffix.lower()
        if suffix in (".com", ".in", ".org", ".net"):
            return False  # "add me to google.com" is not about a file

        def work():
            wanted, ending = name, suffix
            if ending not in changes.EDITABLE and ending not in _NOT_EDITABLE:
                close = self._sounds_like(wanted)
                if close:
                    wanted, ending = close.name, close.suffix.lower()
            if ending not in changes.EDITABLE:
                raise ToolError(f"I can only edit plain text files such as .txt, .md or .csv, not {ending} files. "
                                "Nothing was changed.")
            path = self._one_file(wanted)
            return (path, *changes.read(path))

        self.controller.background(said, work, lambda r: self._ask_to_edit(said, kind, words, new, *r))
        return True

    def _ask_to_edit(self, said: str, kind: str, words: str, new: str, path: Path, before: bytes, content: str,
                     encoding: str) -> None:
        if kind == "add":
            result = changes.appended(content, words)
            question, details, done = f"Add a line to {path.name}?", words, f"Added it to {path.name}."
        else:
            result, count = changes.replaced(content, words, new)
            if not count:
                raise ToolError(f"I did not find \"{words}\" in {path.name}, so nothing was changed.")
            times = "1 place" if count == 1 else f"{count} places"
            if kind == "replace":
                question = f"Replace \"{words}\" with \"{new}\" in {path.name}, in {times}?"
                done = f"Replaced it in {times}."
            else:
                question = f"Remove \"{words}\" from {path.name}, in {times}?"
                done = f"Removed it from {times}."
            details = str(path)

        def run() -> str:
            changes.save(path, before, result, encoding)
            return f"{done} A copy of the old file is in IGRUS's backups folder."

        self._ask(said, question, details, run)

    # ---- confirmation ---------------------------------------------------

    def _ask(self, text: str, question: str, details: str, run: Callable[[], str], strict: bool = False) -> bool:
        """strict: only "yes" or "confirm" will do, for anything that deletes, sends or powers off."""
        token = (question, run, time.monotonic(), strict)
        self.pending = token
        self.controller.cards.show(Notice(
            "Please confirm", question, kind="permission", key="hands", details=details,
            actions=[("Cancel", lambda: self._decide(token, False)), ("Confirm", lambda: self._decide(token, True))],
        ))
        return self._say(text, f"{question} Say yes or no.")

    def _answer(self, text: str) -> bool:
        if not self.pending:
            return False
        pending = self.pending
        yes = (confirm.CLEAR_YES if pending[3] else confirm.YES).match(text)
        no = _NO.match(text)
        self.pending = None
        self.controller.cards.dismiss("hands")
        if confirm.expired(pending[2]) or not (yes or no):
            return False  # they moved on: nothing happens
        self.controller.panel.add_message("user", text)
        self._run(pending, bool(yes))
        return True

    def _decide(self, token, yes: bool) -> None:
        if self.pending is not token:
            return  # an old card
        self.pending = None
        self.controller.cards.dismiss("hands")
        self._run(token, yes)

    def _run(self, token, yes: bool) -> None:
        if not yes:
            self.controller.chain.fail()
            self.finished.emit("Cancelled. Nothing was done.")
            return
        question, run = token[0], token[1]

        def work() -> tuple[str, bool]:
            outcome = "failed"
            try:
                reply = run()
                outcome = "done"
            except ToolError as exc:
                reply = str(exc)
            except OSError as exc:
                reply = f"Windows would not do that: {exc}"
            if self.controller.assistant:
                self.controller.assistant.store.log("action", question.split()[0].lower(), outcome)
            return reply, outcome == "done"

        def done(result: tuple[str, bool]) -> None:
            reply, succeeded = result
            if not succeeded:
                self.controller.chain.fail()
            self._report(reply)

        if question.startswith(("Click", "Move", "Copy", "Close")):  # a large page or file takes seconds
            self.controller.jobs.start(work, done, self._failed)
        else:
            done(work())

    def _failed(self, reply: str) -> None:
        self.controller.chain.fail()
        self._report(reply)

    def _report(self, reply: str) -> None:
        self.controller.panel.add_message("assistant", reply)
        self.controller._say(reply)
        self.controller.conversation.add("assistant", reply)
        self.controller.chain.record(reply)
        self.controller.refresh_state()
