"""Memory, reminders and opening apps, as spoken or typed commands.

These are matched by rule rather than chosen by the model: saving, deleting and opening
things should be predictable.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from PySide6.QtCore import QObject, QTimer, Signal

from ..core import confirm
from ..redact import redact
from ..ui.cards import Notice
from . import apps, sites, timeparse
from .store import PersonalStore, Reminder

log = logging.getLogger(__name__)

_LEAD = r"^(?:(?:hey|ok|okay|so|and|yeah|um|please|now|igrus|can you|could you|will you|would you)[, ]+)*"
_LEAD_FOR_CANCEL = (
    r"^\W*(?:(?:hey|ok|okay|so|and|yeah|um|please|now|igrus|can you|could you|will you|would you)[, ]+)*")
_HOW_QUESTION = re.compile(r"^\W*(?:how|why|what happens|can you tell me how|tell me how)\b", re.I)
_REMIND = re.compile(r"\b(?:remind me|set (?:a |an )?reminder|remember to)\b", re.I)
_TIMER = re.compile(_LEAD + r"(?:set|start) (?:an? |the )?(timer|alarm) (?:for |of |at |in )?(.+?)[.?! ]*$", re.I)
_WAKE_ME = re.compile(_LEAD + r"wake me(?: up)? (.+?)[.?! ]*$", re.I)
_TODO = re.compile(_LEAD + r"(?:add|put) (?:(?:a )?(?:new )?task (?:to )?(.+?)|(.+?) (?:to|on|in) (?:my |the )?"
                   r"(?:to[- ]?do|task)s?(?: list)?)[.?! ]*$", re.I)
_CLOCK = re.compile(_LEAD + r"(?:(?:tell me )?(?:what(?:'s| is)? (?:the )?(?:current )?(time|date|day)"
                    r"(?: is it)?|what is (?:today)(?:'s (date))?|what(?:'s| is)? today'?s (date|day))"
                    r"|tell me the (time|date))(?: (?:today|now|right now|please))*[.?! ]*$", re.I)
_NOT_A_REMINDER = re.compile(r"\bremind me (?:what|how|who|why|which|where|of)\b", re.I)
_LIST_REMINDERS = re.compile(r"\b(?:what|show|list|any|tell me)\b.*\breminders\b|\bmy reminders\b", re.I)
# A command only: anchored to the start, so questions and "don't delete" never match.
_CANCEL_REMINDERS = re.compile(
    _LEAD_FOR_CANCEL + r"(?:cancel|delete|remove|clear)\b(.*?)\breminders?\b(.*)", re.I)
_SAVE = re.compile(_LEAD + r"(?:remember|keep in mind|make a note)(?: that| this[:,]?)?[ ,]+(.+)", re.I)
_QUESTION_START = re.compile(r"^(?:what|when|where|who|why|how|if|whether|the time|me\b|to\b|it\b)", re.I)
_SHOW_MEMORY = re.compile(
    r"\bwhat (?:do|did) you (?:remember|know) about me\b|\bwhat do you remember\b"
    r"|\b(?:show|open|view)(?: me)?(?: my| your| the)?(?: saved)? (?:memories|memory (?:window|and reminders))\b",
    re.I)
_RECALL_TOPIC = re.compile(
    _LEAD + r"what (?:do|did) you remember about (?:my |the )?(.+?)[ .?!]*$", re.I)
_FORGET = re.compile(_LEAD + r"forget (?:that |about |the |my )?(.+?)[.! ]*$", re.I)
_OPEN = re.compile(
    _LEAD + r"(?P<verb>open|launch|start|run|go to|visit)(?: up)? (?:the |my |a )?(?P<name>.+?)"
    r"(?: app| application| program)?(?: for me| please| now| right now)*[.?! ]*$", re.I)
# Words that point at something IGRUS showed, so they must not become a web search.
_POINTER = re.compile(
    r"\b(first|second|third|fourth|fifth|last|next|previous|one|number|result|it|this|that|file|folder|link|\d+)\b",
    re.I)
_NOT_AN_APP = re.compile(
    r"\b(article|story|source|link|conversation|video|chart|graph|stock|news|quiz|report|document|pdf|resume|spreadsheet"
    r"|workspace|project folder)s?\b|\bnew project\b|^(?:it|this|that)$", re.I)
_MOVE_REMINDER = re.compile(
    r"^\W*(?:(?:please|can you|could you)[, ]+)?(?:move|change|reschedule|push)\s+(?:the |my )?(.*?)\s*reminder\s+"
    r"(?:to|for)\s+(.+)$", re.I)
_SENSITIVE = re.compile(r"\b(password|passcode|pin|otp|cvv|card number|aadhaar|pan number|bank account)\b", re.I)
_YES = re.compile(r"^(?:yes|yeah|yep|allow|allow it|go ahead|do it|confirm)(?: once)?[.! ]*$", re.I)
_ALWAYS = re.compile(r"^(?:yes[, ]+)?always(?: allow)?(?: it)?[.! ]*$", re.I)
_NO = re.compile(r"^(?:no|nope|deny|don'?t|cancel)[.! ]*$", re.I)
_STOPWORDS = set("a an the i my me is are am to of in on at for that this it and about you your".split())


def describe_time(due: datetime, now: datetime) -> str:
    days = (due.date() - now.date()).days
    day = {0: "today", 1: "tomorrow"}.get(days, f"on {due:%A %d %B}")
    return f"{day} at {due:%I:%M %p}".replace(" at 0", " at ")


def _task(rest: str) -> str:
    text = _REMIND.sub(" ", rest)
    text = re.sub(_LEAD, "", " ".join(text.split()), flags=re.I)
    text = re.sub(r"^(?:(?:for|to|about|that|me)\b[ ,]*)+", "", text, flags=re.I)
    text = re.sub(r"(?:\b(?:please|for me|at|by)\b[ ,.!?]*)+$", "", text, flags=re.I)  # "on" may belong: "the rice is on"
    return text.strip(" ,.!?")


class Assistant(QObject):
    apps_listed = Signal(object)

    def __init__(
        self,
        controller,
        store: PersonalStore,
        list_apps: Callable[[], list] = apps.list_apps,
        launch: Callable = apps.launch,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        super().__init__()
        self.controller = controller
        self.store = store
        self.list_apps = list_apps
        self.launch = launch
        self.now = now
        self.apps: list | None = None
        self.awaiting_time: tuple[str, str, float] | None = None  # task, repeat, asked at
        self.awaiting_permission: tuple[apps.Target, float] | None = None
        self.awaiting_delete: tuple[list[int], float] | None = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check_reminders)
        self.apps_listed.connect(self._on_apps)
        self.refresh_memory()

    def start(self) -> None:
        self.timer.start(5000)
        threading.Thread(target=lambda: self.apps_listed.emit(self.list_apps()), name="apps", daemon=True).start()
        QTimer.singleShot(3000, self.check_reminders)  # anything missed while closed

    def stop(self) -> None:
        self.timer.stop()

    def _on_apps(self, found: list) -> None:
        self.apps = found

    def refresh_memory(self) -> None:
        """The model sees what the user asked to have remembered."""
        self.controller.conversation.memories = [text for _, text in self.store.memories()]

    def _say(self, text: str, reply: str) -> bool:
        self.controller._reply_directly(text, reply)
        return True

    def handle(self, text: str) -> bool:
        """True if this was a command and has been answered."""
        if self._answer_delete(text):
            return True
        return (
            self._answer_permission(text)
            or self._answer_time(text)
            or self._clock(text)
            or self._reminders(text)
            or self._memory(text)
            or self._open(text)
        )

    def _clock(self, text: str) -> bool:
        match = _CLOCK.match(text)
        if not match:
            return False
        now = self.now()
        if "time" in (g.lower() for g in match.groups() if g):
            return self._say(text, f"It is {now:%I:%M %p}.".replace(" 0", " "))
        return self._say(text, f"Today is {now:%A}, {now.day} {now:%B %Y}.")

    # ---- reminders ----------------------------------------------------------

    def _reminders(self, text: str) -> bool:
        timer, wake, todo = _TIMER.match(text), _WAKE_ME.match(text), _TODO.match(text)
        if timer or wake:
            kind = timer.group(1).lower() if timer else "alarm"
            when = timer.group(2) if timer else wake.group(1)
            when = re.sub(r"^(?:for|at|in)\s+", "", when, flags=re.I)
            length = timeparse.duration(when)
            if length:
                due, repeat = self.now() + length, ""
            else:
                if wake and not re.search(r"[ap]\.?m\b|noon|night|evening|afternoon", when, re.I):
                    when += " in the morning"
                due, repeat, _ = timeparse.parse(f"at {when}", self.now())
            if due is None:
                return self._say(text, f"I did not understand the time. Try: set a {kind} for "
                                       f"{'5 minutes' if kind == 'timer' else '7 am'}.")
            return self._create(text, f"your {kind}", due, repeat)
        if todo:
            task = (todo.group(1) or todo.group(2)).strip()
            due, repeat, rest = timeparse.parse(task, self.now())
            if due is not None:
                return self._create(text, _task(rest) or task, due, repeat)
            self.awaiting_time = (task, repeat, time.monotonic())
            return self._say(text, f"I keep to-dos as reminders. When should I remind you to {task}?")
        if re.match(_LEAD_FOR_CANCEL + r"(?:cancel|stop|delete|remove) (?:the |my )?(timer|alarm)\b", text, re.I):
            return self._cancel_reminders(text, "timer" if "timer" in text.lower() else "alarm")
        cancel = _CANCEL_REMINDERS.search(text)
        if _HOW_QUESTION.search(text):
            return False
        move = _MOVE_REMINDER.match(text)
        if move:
            return self._move_reminder(text, move.group(1), move.group(2))
        if cancel:
            return self._cancel_reminders(text, f"{cancel.group(1)} {cancel.group(2)}")
        if _LIST_REMINDERS.search(text):
            items = self.store.reminders()
            if not items:
                return self._say(text, "You have no reminders.")
            listed = "; ".join(f"{r.text}, {describe_time(r.due, self.now())}" for r in items[:5])
            self.controller.show_manager()
            return self._say(text, f"You have {len(items)}: {listed}.")
        if not _REMIND.search(text) or _NOT_A_REMINDER.search(text) or _HOW_QUESTION.search(text):
            return False
        due, repeat, rest = timeparse.parse(text, self.now())
        task = _task(rest) or "your reminder"
        if redact(task) != task or _SENSITIVE.search(task):
            return self._say(text, "I will not store passwords or similar details, even in a reminder.")
        if due is None:
            self.awaiting_time = (task, repeat, time.monotonic())
            return self._say(text, f"When should I remind you about {task}?")
        return self._create(text, task, due, repeat)

    def _answer_time(self, text: str) -> bool:
        if not self.awaiting_time:
            return False
        task, repeat, asked = self.awaiting_time
        self.awaiting_time = None
        if time.monotonic() - asked > 120:
            return False
        if _NO.match(text):
            return self._say(text, "Very well, no reminder.")
        sentence = text if re.search(r"\b(at|in|on|tomorrow|today|tonight)\b", text, re.I) else f"at {text}"
        due, again, _ = timeparse.parse(sentence, self.now())
        if due is None:
            return False
        return self._create(text, task, due, again or repeat)

    def _create(self, text: str, task: str, due: datetime, repeat: str) -> bool:
        self.store.add_reminder(task, due, repeat)
        self.store.log("reminder added", task, due.isoformat(timespec="minutes"))
        every = {"daily": ", and every day after", "weekly": ", and every week after"}.get(repeat, "")
        self.controller.refresh_manager()
        return self._say(text, f"Reminder set {describe_time(due, self.now())}{every}: {task}. "
                               "IGRUS needs to be running.")

    def _move_reminder(self, text: str, words: str, when: str) -> bool:
        items = self.store.reminders()
        wanted = set(re.findall(r"[a-z0-9]+", words.lower())) - _STOPWORDS
        if wanted:
            items = [r for r in items if wanted & set(re.findall(r"[a-z0-9]+", r.text.lower()))]
        if len(items) != 1:
            self.controller.show_manager()
            return self._say(text, "I have no matching reminder." if not items else
                             "More than one matches. Say which one, for example: move the rent reminder to 6 pm.")
        sentence = when if re.search(r"\b(at|in|on|tomorrow|today|tonight|every)\b", when, re.I) else f"at {when}"
        due, _, _ = timeparse.parse(sentence, self.now())
        if due is None:
            return self._say(text, "I did not understand the new time.")
        self.store.reschedule(items[0].id, due)
        self.controller.refresh_manager()
        return self._say(text, f"Moved {items[0].text} to {describe_time(due, self.now())}.")

    def _cancel_reminders(self, text: str, words: str) -> bool:
        items = self.store.reminders()
        wanted = set(re.findall(r"[a-z0-9]+", words.lower())) - _STOPWORDS - {"all", "every"}
        if wanted:
            items = [r for r in items if wanted & set(re.findall(r"[a-z0-9]+", r.text.lower()))]
        elif not re.search(r"\b(all|every)\b", words, re.I) and len(items) > 1:
            self.controller.show_manager()
            return self._say(text, "Which one? I have opened your reminders so you can delete it.")
        if not items:
            return self._say(text, "I found no matching reminder.")
        if len(items) > 1:  # never remove several without being sure
            self.awaiting_delete = ([item.id for item in items], time.monotonic())
            return self._say(text, f"That would delete {len(items)} reminders. Say yes to delete them, or no.")
        return self._delete(text, [items[0].id])

    def _answer_delete(self, text: str) -> bool:
        if not self.awaiting_delete:
            return False
        ids, asked = self.awaiting_delete
        self.awaiting_delete = None  # only the very next reply can confirm
        if time.monotonic() - asked > 60:
            return False
        if confirm.CLEAR_YES.match(text):
            return self._delete(text, ids)
        if _NO.match(text):
            return self._say(text, "Kept. Nothing was deleted.")
        return False

    def _delete(self, text: str, ids: list[int]) -> bool:
        for reminder_id in ids:
            self.store.delete_reminder(reminder_id)
        self.store.log("reminders deleted", str(len(ids)), "done")
        self.controller.refresh_manager()
        return self._say(text, f"Cancelled {len(ids)} reminder{'s' if len(ids) > 1 else ''}.")

    def check_reminders(self) -> None:
        now = self.now()
        for item in self.store.reminders():
            if item.due > now:
                continue
            self._fire(item, now)

    def _fire(self, item: Reminder, now: datetime) -> None:
        if item.repeat:
            step = timedelta(days=1 if item.repeat == "daily" else 7)
            due = item.due
            while due <= now:
                due += step
            self.store.reschedule(item.id, due)
        else:
            self.store.delete_reminder(item.id)
        late = now - item.due > timedelta(minutes=2)
        self.controller.cards.show(Notice(
            "Reminder", item.text, kind="reminder", key=f"reminder-{item.id}",
            details=f"Was due {item.due:%d %b, %I:%M %p}" if late else "",
            actions=[("Snooze 10 min", lambda: self.snooze(item.text)), ("Done", lambda: None)],
        ))
        if not (self.controller.listening or self.controller.transcribing or self.controller.quiet()):
            self.controller._say(f"A reminder, master: {item.text}.")
        self.controller.refresh_manager()

    def snooze(self, text: str) -> None:
        self.store.add_reminder(text, self.now() + timedelta(minutes=10))

    # ---- memory -------------------------------------------------------------

    def _memory(self, text: str) -> bool:
        topic = _RECALL_TOPIC.match(text)
        if topic and topic.group(1).lower() not in ("me", "myself"):
            wanted = set(re.findall(r"[a-z0-9]+", topic.group(1).lower())) - _STOPWORDS
            hits = [t for _, t in self.store.memories() if wanted & set(re.findall(r"[a-z0-9]+", t.lower()))]
            if hits:
                return self._say(text, "About that, you told me: " + "; ".join(hits[:6]) + ".")
            return self._say(text, "You have not asked me to remember anything about that.")
        if _SHOW_MEMORY.search(text):
            self.controller.show_manager()
            items = [t for _, t in self.store.memories()]
            if not items:
                return self._say(text, "You have not asked me to remember anything yet.")
            return self._say(text, "You asked me to remember: " + "; ".join(items[:6]) + ".")
        forget = _FORGET.match(text)
        if forget:
            return self._forget(text, forget.group(1))
        save = _SAVE.match(text.strip())
        if not save or text.rstrip().endswith("?") and _QUESTION_START.match(save.group(1)):
            return False
        item = save.group(1).strip(" .!")
        if _QUESTION_START.match(item) or len(item) < 3:
            return False
        if redact(item) != item or _SENSITIVE.search(item):
            return self._say(text, "I will not store passwords, card details or similar. Keep those in a "
                                   "password manager.")
        self.store.remember(item[:300])
        self.refresh_memory()
        self.controller.refresh_manager()
        return self._say(text, "I will remember that.")

    def _forget(self, text: str, target: str) -> bool:
        if target.lower() in ("it", "that", "this"):
            return False
        items = self.store.memories()
        if re.fullmatch(r"(?:everything|all(?: of it)?|all (?:my )?memor(?:y|ies))(?: about me)?", target, re.I):
            self.controller.show_manager()
            return self._say(text, "To erase every memory, press Delete all memories in the window I opened.")
        wanted = set(re.findall(r"[a-z0-9]+", target.lower())) - _STOPWORDS
        scored = [(len(wanted & set(re.findall(r"[a-z0-9]+", t.lower()))), i, t) for i, t in items]
        best = max((s for s, _, _ in scored), default=0)
        matches = [(i, t) for s, i, t in scored if s == best and s]
        if not matches:
            return self._say(text, "I have no memory matching that.")
        if len(matches) > 1:
            self.controller.show_manager()
            return self._say(text, "More than one memory matches. Delete the right one in the window I opened.")
        self.store.forget(matches[0][0])
        self.refresh_memory()
        self.controller.refresh_manager()
        return self._say(text, f"Forgotten: {matches[0][1]}.")

    # ---- opening apps and folders -------------------------------------------

    def _browse(self, text: str, title: str, address: str, reply: str) -> bool:
        if not self.controller.open_url(address):
            self.store.log("open", title, "failed")
            return self._say(text, "I could not open your browser.")
        self.store.log("open", title, "requested")
        return self._say(text, reply)

    def _open(self, text: str) -> bool:
        video = sites.youtube_request(text)
        if video:
            return self._browse(text, "YouTube search", video[1], f"Here is {video[0]} on YouTube.")
        match = _OPEN.match(text.strip())
        if not match:
            return False
        name = match.group("name").strip()
        if re.search(r"\b(?:type|dictate)\b", name, re.I):
            return False  # words to be typed are never an app name or a web search
        known = apps.find(name, [])  # one of the main folders, such as "documents folder"
        site = sites.find(name) if known is None else None
        if known is None and site is None and _NOT_AN_APP.search(name):
            return False
        if len(name.split()) > 5:
            return False
        target = apps.find(name, self.apps or [])
        # An installed app with exactly that name wins over the website.
        if site and not (target and target.name.lower() == name.lower()):
            return self._browse(text, site[0], site[1], f"Opening {site[0]}.")
        if target is None:
            if match.group("verb").lower() not in ("open", "launch"):
                return False
            if self.apps is None:
                return self._say(text, "I am still reading your list of apps. Try again in a moment.")
            if _POINTER.search(name) or "." in name:
                return False
            if re.search(r"\b(?:open|launch)(?: up)? my\b", text, re.I):  # something private: keep it here
                return self._say(text, f"I could not find an app or folder called {name}.")
            return self._browse(text, name, sites.web_search(name),
                                f"I found no app called {name}, so I searched the web for it.")
        if not self.controller.settings.ask_before_opening or self.store.allowed(target.key):
            return self._say(text, self._launch(target))
        self.awaiting_permission = (target, time.monotonic())
        what = "folder" if target.kind == "folder" else "app"
        self.controller.cards.show(Notice(
            "Permission needed", f"Open the {what}: {target.name}?", kind="permission", key="permission",
            details="Asked because you requested it. IGRUS only opens it; it does not read its contents.\n"
                    + target.value,
            actions=[("Deny", lambda: self.decide(target, "deny")), ("Allow once", lambda: self.decide(target, "once")),
                     ("Always allow", lambda: self.decide(target, "always"))],
        ))
        return self._say(text, f"May I open {target.name}? Say yes, always, or no.")

    def _answer_permission(self, text: str) -> bool:
        if not self.awaiting_permission:
            return False
        target, asked = self.awaiting_permission
        if time.monotonic() - asked > 60:
            self.awaiting_permission = None
            return False
        choice = "always" if _ALWAYS.match(text) else "once" if _YES.match(text) else "deny" if _NO.match(text) else None
        if choice is None:
            self.awaiting_permission = None  # they moved on; the card remains
            return False
        self.controller.cards.dismiss("permission")
        self.awaiting_permission = None
        return self._say(text, self._apply(target, choice))

    def decide(self, target: apps.Target, choice: str) -> None:
        """A button on the permission card."""
        self.awaiting_permission = None
        reply = self._apply(target, choice)
        self.controller.panel.add_message("assistant", reply)
        self.controller._say(reply)

    def _apply(self, target: apps.Target, choice: str) -> str:
        if choice == "deny":
            self.controller.chain.fail()
            self.store.log("open", target.name, "denied")
            return f"I will not open {target.name}."
        if choice == "always":
            self.store.allow(target.key, target.name)
            self.controller.refresh_manager()
        return self._launch(target)

    def _launch(self, target: apps.Target) -> str:
        try:
            self.launch(target)
        except OSError as exc:
            self.controller.chain.fail()
            self.store.log("open", target.name, f"failed: {exc}")
            return f"I could not open {target.name}: {exc}"
        self.store.log("open", target.name, "requested")
        return f"Opening {target.name}."
