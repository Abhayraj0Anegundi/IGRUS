"""Connects the interface to the AI, speech, history and health checks.

All widgets are touched only on the Qt main thread. Slow work runs on daemon
threads that report back through signals.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import datetime
from urllib.parse import urlencode

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtNetwork import QNetworkInformation
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from . import ACTIVATION_RESPONSE, diagnostics, platform_win
from .ai import actions, intent
from .ai.conversation import Conversation
from .assist import sites
from .assist.commands import Assistant
from .ai.ollama import AIError, Cancelled, CancelToken, GPUFailure, OllamaClient
from .config import Settings, save_settings
from .controller_health import HealthMixin
from .controller_menu import MenuMixin
from .controller_results import NEWS_CONTEXT_SECONDS, ResultsMixin
from .core.jobs import Jobs
from .core import confirm
from .core import chains, online_tools, plan_draft, planner
from .dev import skill as dev_skill
from .dev.skill import DevSkill
from .hands import Hands, for_history, without_dictation
from .core.tools import Registry, ToolError
from .memory.store import HistoryStore
from .redact import redact
from .online import article, market, news, research, videos, watching, web
from .skills import Skills
from .system import monitor, watch
from .ui import theme
from .ui.cards import NotificationCenter, Notice
from .ui.chart import ChartWindow
from .ui.diagnostics_window import DiagnosticsWindow
from .ui.manage import ManageWindow
from .ui.orb import Orb, State
from .ui.panel import Panel
from .voice.tts import SentenceBuffer

log = logging.getLogger(__name__)

_DOES_NOT_KNOW = re.compile(
    r"\bI (?:do not|don't) have (?:that|this|any|the|current|live|real[- ]time|information|details|data|up[- ]to[- ]date)\b|\bsuggest searching\b"
    r"|\bI (?:could not|couldn't|cannot|can't) (?:find|access|provide) (?:that |any |the )?(?:information|details|data|current|live)"
    r"|\bI (?:do not|don't) know\b|\bI(?:'m| am) not (?:sure|aware|familiar)\b"
    r"|\bsay(?:ing)? [\"']?search for\b|\b(?:headlines|information) (?:do|does) not (?:answer|mention|say|include)\b", re.I)
_NOT_FOUND = re.compile(r"\bI (?:could not|couldn't|cannot|can't|was unable to) find\b|\bI (?:do not|don't) have\b", re.I)
def _admits_not_knowing(reply: str) -> bool:
    """A short reply that opens that way; "I don't know" inside a joke or story is not one."""
    found = _DOES_NOT_KNOW.search(reply)
    return bool(found) and found.start() < 60 and len(reply) < 320


_PERSONAL = re.compile(r"\b(?:my|mine|our|i am|i'm|me and)\b", re.I)  # never sent to a search on its own
_CLAIMS_ACTION = re.compile(
    r"\bI(?:'ve| have|'ll| will| am going to)\s+(?:now\s+)?(?:close|closed|delete|deleted|remove|removed|click|clicked|moved|created|added|sent|set (?:a|an|the|your))\b"
    r"|^\W*(?:replaced|added|moved|created|deleted|removed|renamed|closed|copied|sent|typed|clicked)\b"
    r"|\bsay yes or no\b"
    r"|\b(?:page|tab|file|window)\b[^.?!]{0,30}\b(?:closed|deleted|removed) (?:in|from)\b", re.I)
_SEARCH_IT = re.compile(r"^\W*(?:yes[, ]+)?(?:please )?(?:search|look)(?: (?:it|that|for it|it up))?"
                        r"(?: please)?\W*$", re.I)
# Asked of the model, these got invented answers such as "just say open IGRUS" after quitting.
_REOPEN = re.compile(
    r"\bhow\b.*\b(?:open|start|access|run|launch|get back|bring back)\b.*\b(?:you|igrus)\b"
    r"|\b(?:quit|close|exit|shut ?down)\b.*\b(?:you|igrus)\b.*\b(?:again|back|access|open)\b", re.I)
_OPEN_SELF = re.compile(r"^\W*(?:(?:hey|ok|okay|please)[, ]+)*(?:open|show)(?: up)? (?:igrus|yourself)\W*$", re.I)
_QUIT_SELF = re.compile(
    r"^\W*(?:(?:hey|ok|okay|please|can you|could you)[, ]+)*(?:(?:quit|exit|close|shut ?down|turn off) "
    r"(?:igrus|yourself)|quit|igrus quit)(?: please| now)?\W*$", re.I)
_MUTE_SELF = re.compile(
    r"^\W*(?:(?:hey|ok|okay|please|can you|could you)[, ]+)*(?:mute (?:yourself|your (?:mic|microphone)|the "
    r"(?:mic|microphone))|(?:turn|switch) off (?:your |the )?(?:mic|microphone))(?: please| now)?\W*$", re.I)
_REOPEN_ANSWER = ("If you quit me, I am switched off and cannot hear you. Open me with the IGRUS icon on your "
                  "desktop, by pressing the Windows key, typing IGRUS and pressing Enter, or with Control Alt O. "
                  "If you only close my window, I keep running: say Rise, IGRUS, or click the orb.")
_GOODBYE = re.compile(
    r"^(?:ok(?:ay)?[, ]+)?(?:stop(?: listening)?|that'?s (?:all|it)|thank you|thanks|good ?bye|bye|"
    r"nothing(?: else)?|never ?mind|cancel|go to sleep)(?:[, ]+igrus)?[.! ]*$", re.I)



class Controller(HealthMixin, ResultsMixin, MenuMixin, QObject):
    # Emitted from worker threads; Qt delivers them on the main thread.
    token = Signal(int, str)
    reply_done = Signal(int, str)
    reply_failed = Signal(int, str)
    reply_stopped = Signal(int)
    cpu_fallback = Signal(str)
    health_ready = Signal(object, object)
    speech_state = Signal(bool)
    speech_error = Signal(str)
    voice_event = Signal(object)
    greeting_done = Signal(int)
    news_ready = Signal(int, object, object)
    routed = Signal(int, object)
    action_ready = Signal(int, str)
    video_ready = Signal(int, str, str, str)
    weather_shown = Signal(str)
    plan_ready = Signal(int, object)
    image_ready = Signal(str, str, object)
    videos_ready = Signal(str, object)
    market_ready = Signal(int, object)
    series_ready = Signal(str, str, object)

    def __init__(
        self,
        settings: Settings,
        store: HistoryStore | None,
        client: OllamaClient,
        speech,
        persist_settings: Callable[[Settings], None] = save_settings,
        listener=None,
        personal=None,
    ) -> None:
        super().__init__()
        self.listener = listener
        self.listening = False
        self.transcribing = False
        self.mic_open = False
        self.mic_device = ""
        self.voice_problem = ""
        self.wake_problem = ""
        self.recogniser_name = "faster-whisper"
        self._greeting = 0  # id of the speech being waited on before listening; 0 = none
        self.voice_turn = False  # the current request was spoken
        self.follow_up = False  # listening again without being asked
        self.last_city = ""
        self.fetch_search = web.search
        self.fetch_weather = web.weather
        self.stories: list[news.Story] = []
        self.stories_at = 0.0
        self.last_story = 0
        self.news_status = ""
        self.fetch_news = news.fetch
        self.open_url = lambda link: QDesktopServices.openUrl(QUrl(link))
        self.report: market.Report | None = None
        self.report_at = 0.0
        self.fetch_market = market.report
        self.fetch_series = market.history
        self.settings = settings
        self.store = store
        self.client = client
        self.speech = speech
        self.persist_settings = persist_settings
        self.conversation = Conversation(settings, self._load_history())

        self.request_id = 0
        self.cancel: CancelToken | None = None
        self.pending_text = ""
        self.pending_sources = False
        self.reply_so_far = ""
        self.sentences = SentenceBuffer()
        self.speaking = False
        self.awaiting = False
        self.gpu_broken = False
        self.ai_ok: bool | None = None
        self.models: list[str] = []
        self.statuses: list[diagnostics.Status] = []
        self.hotkey = None
        self._checking = False
        self._quitting = False

        self.orb = Orb()
        self.panel = Panel()
        self.diagnostics_window = DiagnosticsWindow()
        self.manage_window = ManageWindow()
        self.chart_window = ChartWindow()
        self.cards = NotificationCenter(self._occupied)
        self.assistant = Assistant(self, personal) if personal is not None else None
        if self.assistant is not None:
            self.manage_window.store = personal
            self.manage_window.changed = self.assistant.refresh_memory
        self.registry = Registry(record=personal.log if personal is not None else lambda *entry: None)
        online_tools.register(self.registry, self)
        self.skills = Skills(self, personal) if personal is not None else None
        self.error_until = 0.0
        self.dev = DevSkill(self, personal) if personal is not None else None
        self.chain = chains.ChainRunner(self)
        self.proposed_plan: list[str] = []  # every step's text; the steps below say which are required
        self.plan_steps: list[plan_draft.Step] = []
        self.plan_notes: list[str] = []
        self.plan_at = 0.0
        self.search_offer: tuple[str, float] | None = None  # (question, asked at)
        self.fetch_article = article.read
        self.fetch_image = article.download_image
        self.fetch_videos = videos.search
        self.fetch_top_video = watching.top_video
        self.read_research = research.read
        self.last_watch: tuple[str, str, float] = ("", "", 0.0)  # search words, video address, when
        self.fetch_thumbnail = lambda url: article.download(url, article.MAX_IMAGE, videos.THUMBNAIL_HOSTS)
        self.article_context = ""
        self.article_at = 0.0
        self.monitor = monitor.Monitor()
        self.jobs = Jobs()
        self.job = 0  # the one tied to the current request
        self.hands = Hands(self)
        self.private_turn = False  # nothing said in it may be saved
        self.said_instead: str | None = None  # the user's own words, while a rebuilt command runs
        self.watcher = watch.Watcher()
        self.last_direct: str | None = None  # last answer IGRUS composed itself
        self.watch_timer = QTimer(self)
        self.watch_timer.timeout.connect(self.check_watched)
        self.monitor_timer = QTimer(self)
        self.monitor_timer.timeout.connect(self.check_system)
        self.history_stub: str | None = None  # saved instead of a reply that quotes a private document
        self.quiet_turns = 0
        self.tray = QSystemTrayIcon(theme.app_icon(), self)
        self.menu = QMenu()
        self._build_menu()

        QNetworkInformation.loadDefaultBackend()
        self._connect()
        self.health_timer = QTimer(self)
        self.health_timer.timeout.connect(self.check_health)
        for message in self.conversation.history[-6:]:
            self.panel.add_message(message["role"], message["content"])
        self.refresh_state()

    # ---- setup ---------------------------------------------------------

    def _connect(self) -> None:
        self.token.connect(self._on_token)
        self.reply_done.connect(self._on_done)
        self.reply_failed.connect(self._on_failed)
        self.reply_stopped.connect(self._on_stopped)
        self.cpu_fallback.connect(self._on_cpu_fallback)
        self.health_ready.connect(self._on_health)
        self.speech_state.connect(self._on_speech_state)
        self.speech_error.connect(self._on_speech_error)
        self.voice_event.connect(self._on_voice_event)
        self.greeting_done.connect(self._on_greeting_done)
        self.news_ready.connect(self._on_news)
        self.routed.connect(self._on_routed)
        self.weather_shown.connect(self._weather_card)
        self.plan_ready.connect(self._on_plan)
        self.image_ready.connect(self._on_image)
        self.videos_ready.connect(self._on_videos)
        self.market_ready.connect(self._on_market)
        self.series_ready.connect(self._on_series)
        self.chart_window.range_requested.connect(self._load_series)
        self.chart_window.link_requested.connect(self._open_link)
        self.action_ready.connect(self._on_action)
        self.video_ready.connect(self._on_top_video)
        self.panel.talk_requested.connect(self.talk)
        self.panel.talk.setVisible(self.listener is not None)

        self.orb.clicked.connect(self.toggle_panel)
        self.orb.context_requested.connect(self.menu.popup)
        self.orb.moved.connect(self._follow_orb)
        self.panel.submitted.connect(self.send)
        self.panel.stop_requested.connect(self.user_stop)
        self.panel.new_conversation_requested.connect(self.new_conversation)
        self.panel.diagnostics_requested.connect(self.show_diagnostics)
        self.panel.visibility_changed.connect(self._panel_visibility)
        self.diagnostics_window.refresh_requested.connect(self.refresh_diagnostics)
        self.diagnostics_window.open_logs_requested.connect(self.open_logs)
        self.tray.activated.connect(self._tray_activated)

    def start(self, background: bool, hotkey_spec: str | None = None) -> None:
        self.tray.show()
        if hotkey_spec:
            self.hotkey = platform_win.GlobalHotkey(hotkey_spec)
            self.hotkey.pressed.connect(self._on_hotkey)
            self.hotkey.failed.connect(self._on_hotkey_failed)
            self.hotkey.start()
        if self.listener is not None:
            self.listener.muted = self.settings.mic_muted
            self.listener.wake_enabled = self.settings.wake_word_enabled
            self.listener.sensitivity = self.settings.wake_sensitivity
            self.listener.start()
        if self.assistant is not None:
            self.assistant.start()
        self.hands.start()
        if self.settings.system_warnings:
            self.monitor_timer.start(5 * 60 * 1000)
            QTimer.singleShot(20_000, self.check_system)
        self.check_health()
        self.health_timer.start(self.settings.health_interval_seconds * 1000)
        if background:
            self.cards.show(Notice(
                "IGRUS is running",
                f"Press {self.settings.hotkey.title()} to activate me.",
                details="The wake word is on; the microphone is listening for it."
                        if self.listener and self.settings.wake_word_enabled and not self.settings.mic_muted
                        else "The wake word is off. Switch it on from the tray menu.",
            ))
        else:
            self.orb.present()
            self.show_panel()

    # ---- activation and windows ----------------------------------------

    def activate(self, source: str) -> None:
        """Single entry point for every wake method, including a future wake-word engine."""
        busy = self.speaking or self.cancel is not None
        if busy and self.listener is not None and not self.settings.mic_muted:
            self.follow_up = False
            self.interrupt()
            return
        log.info("Activated by %s", source)
        self.stop()
        self.follow_up = False
        self.orb.present()
        self.show_panel()
        self.awaiting = True
        self.panel.add_message("assistant", ACTIVATION_RESPONSE)
        self._greet_then_listen()
        self.refresh_state()

    def _greet_then_listen(self) -> None:
        """Listen only after the greeting, so IGRUS does not hear itself."""
        if self.listener is None or self.settings.mic_muted:
            self._say(ACTIVATION_RESPONSE)
            return
        self.request_id += 1
        greeting = self._greeting = self.request_id
        queued = self.settings.voice_enabled and self.speech.say(
            ACTIVATION_RESPONSE, lambda: self.greeting_done.emit(greeting)
        )
        if not queued:
            self._on_greeting_done(greeting)

    def _continue_conversation(self) -> None:
        """After answering something spoken, listen for what comes next."""
        if not (self.voice_turn and self.settings.conversation_mode and self.listener is not None
                and not self.settings.mic_muted):
            return
        self.voice_turn = False
        self.follow_up = True
        self.request_id += 1
        waiting = self._greeting = self.request_id
        queued = self.settings.voice_enabled and self.speech.when_done(lambda: self.greeting_done.emit(waiting))
        if not queued:
            self._on_greeting_done(waiting)
        self.refresh_state()

    def _on_greeting_done(self, greeting: int) -> None:
        if greeting and greeting == self._greeting:
            self._greeting = 0
            self.listener.listen()
            self.refresh_state()

    # ---- voice input ---------------------------------------------------

    def talk(self) -> None:
        """Push-to-talk. A second press means "I am done" (or cancels before you speak)."""
        if self.listener is None:
            return
        self.follow_up = False
        if (self.speaking or self.cancel is not None) and not self.settings.mic_muted:
            self.interrupt()
            return
        if self.listening:
            self.listener.finish()
            return
        if self._greeting:
            self.cancel_listening()
            return
        if self.settings.mic_muted:
            self.cards.show(Notice(
                "Microphone muted", "Unmute it before speaking.", kind="warning",
                actions=[("Unmute", lambda: self.set_mic_muted(False))], key="mic",
            ))
            return
        self.stop()
        self.orb.present()
        self.show_panel()
        self.listener.listen()

    def interrupt(self) -> None:
        """Cut IGRUS off mid-sentence and listen straight away, without the greeting."""
        log.info("Interrupted by the user")
        self.stop()
        self.orb.present()
        self.show_panel()
        self.listener.listen()

    def cancel_listening(self) -> None:
        self._greeting = 0
        self.listening = False
        self.transcribing = False
        if self.listener is not None:
            self.listener.cancel()
        self.refresh_state()

    def _voice_failed(self, title: str, message: str) -> None:
        self.cards.show(Notice(
            title, message, kind="error", actions=[("Try again", self.talk)],
            details="You can always type your request instead.", key="mic",
        ))

    def _on_voice_event(self, event: dict) -> None:
        if self._quitting:
            return
        kind = event.get("event")
        if kind == "wake_checked":
            log.info("Wake check: %s (%ss of audio, %ss to check)",
                     "matched" if event.get("matched") else "no match", event.get("seconds"), event.get("took"))
            return
        if kind == "turn":
            log.info("Voice turn: %ss long, %ss of speech, peak %s, ended by %s",
                     event.get("seconds"), event.get("speech"), event.get("peak"), event.get("reason"))
            self._watch_level(float(event.get("peak") or 0), float(event.get("speech") or 0))
            return
        if kind == "warning":
            log.warning("%s", event.get("message"))
            return
        if kind == "meter":
            self._show_level(float(event.get("peak") or 0))
            return
        if kind == "level":
            self.orb.level = float(event.get("value", 0))
            return
        if kind == "ready":
            self.recogniser_name = str(event.get("recogniser") or self.recogniser_name)
            log.info("Speech recognition: %s", self.recogniser_name)
            self.voice_problem = ""
            self.wake_problem = "" if event.get("wake_available") else str(event.get("wake_problem"))
        elif kind == "wake":
            if not (self.listening or self.transcribing or self.speaking or self._greeting):
                self.activate("wake word")
        elif kind == "mic":
            self.mic_open = bool(event.get("open"))
            self.mic_device = str(event.get("device", ""))
        elif kind == "listening":
            self.listening = True
            self.cards.dismiss("mic")
        elif kind == "transcribing":
            if self.listening:
                self.listening, self.transcribing = False, True
        elif kind == "cancelled":
            self.listening = self.transcribing = False
        elif kind == "transcript":
            wanted = self.transcribing  # False if the user cancelled meanwhile
            self.listening = self.transcribing = False
            if wanted:
                self.send(str(event.get("text", "")), spoken=True)
        elif kind == "no_speech":
            wanted = self.listening or self.transcribing
            self.listening = self.transcribing = False
            if wanted and not self.follow_up:  # silence after an answer simply ends the chat
                self.cards.show(Notice(
                    "I did not catch that", "I heard no clear speech.",
                    actions=[("Try again", self.talk)], key="mic",
                ))
        elif kind == "error":
            self.listening = self.transcribing = False
            message = str(event.get("message", "Unknown problem"))
            if event.get("fatal"):
                self.voice_problem = message
            self._voice_failed("Voice input problem", message)
        elif kind == "stopped":
            self.listening = self.transcribing = self.mic_open = False
            if not event.get("restarting"):
                self.voice_problem = self.voice_problem or "The listening process stopped."
                self._voice_failed("Voice input stopped", self.voice_problem)
        self.refresh_state()

    def _on_hotkey(self) -> None:
        self.activate("hotkey")

    def show_panel(self) -> None:
        if not self.panel.isVisible():
            self.panel.place_near(self.orb.frameGeometry())
        self.panel.present()

    def toggle_panel(self) -> None:
        if self.panel.isVisible():
            self.panel.hide()
        else:
            self.show_panel()

    def toggle_orb(self) -> None:
        if self.orb.isVisible():
            self.orb.hide()
            self.panel.hide()
        else:
            self.orb.present()

    def _follow_orb(self) -> None:
        if self.panel.isVisible():
            self.panel.place_near(self.orb.frameGeometry())
            self.cards.arrange()

    def _panel_visibility(self) -> None:
        if not self.panel.isVisible():
            self.awaiting = False
            self.refresh_state()
        self.cards.arrange()

    def _occupied(self):
        return self.panel.frameGeometry() if self.panel.isVisible() else None

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.orb.present()
            self.show_panel()

    # ---- conversation --------------------------------------------------

    def send(self, text: str, spoken: bool = False, from_chain: bool = False) -> None:
        text = text.strip()
        if not text:
            return
        # An answer to a question a step asked must not cancel the task it belongs to.
        answering = self.chain.active and self._waiting_for_answer()
        if not from_chain and not answering:
            self.chain.cancel("You asked for something else.")
        self.stop()
        self.awaiting = False
        self.voice_turn = spoken
        if from_chain and self._blocked_offline(text):
            return
        if self._answer_open_question(text):
            return
        if spoken and _GOODBYE.match(text):
            self.voice_turn = False
            self._reply_directly(text, "Very well, master. I am here when you need me.")
            return
        if _QUIT_SELF.match(text):
            self._reply_directly(text, "Goodbye, master. Open me again with the IGRUS icon on your desktop.")
            QTimer.singleShot(3500, self.quit)
            return
        if _MUTE_SELF.match(text):
            if self.listener is None:
                self._reply_directly(text, "My microphone is not in use.")
                return
            self.set_mic_muted(True)
            self._reply_directly(text, "My microphone is off. Unmute me from my icon near the clock.")
            return
        # Typed "stop" or "never mind" with nothing waiting (spoken ones end the conversation above).
        if not spoken and _GOODBYE.match(text) and not self._waiting_for_answer():
            self._reply_directly(text, "Alright.")
            return
        if _OPEN_SELF.match(text):
            self._reply_directly(text, "I am already open, master.")
            self.show_panel()
            return
        if _REOPEN.search(text):
            self._reply_directly(text, _REOPEN_ANSWER)
            return
        if (self._watch_command(text) or self._quiet_command(text) or self._task_command(text)
                or self._acknowledgement(text)):
            return
        if not from_chain and planner.wants_plan(text):
            self._make_plan(text)
            return
        if chains.wants_summary(text) and self.chain.results:
            self._summarise_results(text)
            return
        steps = None if from_chain else chains.split(text)
        if steps:
            self.chain.start(steps, spoken)
            return
        # Acting on other programs and files: exact commands, confirmed when they change anything.
        if self.hands.handle(text):
            return
        if self.dev is not None and self.dev.claims(text):
            self.dev.handle(text)
            return
        # Memory, reminders and opening things are exact commands, never left to the model.
        if self.assistant is not None and self.assistant.handle(text):
            return
        # The current project: understanding, review, Git and GitHub.
        if self.dev is not None and self.dev.handle(text):
            return
        # Documents, project workspaces, system information and follow-ups.
        if self.skills is not None and self.skills.handle(text):
            return
        # Exact commands and safety answers never depend on the model's judgement.
        if self._home_city_command(text):
            return
        subject = research.asked_for(text) if self.settings.online_search else None
        if subject:
            if subject.lower() in ("it", "that", "this", "about it", "about that"):
                subject = next((m["content"] for m in reversed(self.conversation.history) if m["role"] == "user"), "")
            if subject and redact(subject) == subject:
                self._research(subject, said=text)
                return
        if self.settings.online_market and market.asks_overview(text):
            self._market_overview(text)
            return
        if self.settings.online_market and self._market_follow_up(text):
            return
        # A yes to nothing: the model must not answer as if it then did something.
        if self._yes_to_nothing(text):
            return
        # An action said another way. It never reaches the chat model, which cannot do anything.
        if not from_chain and actions.looks_like_action(text):
            self._understand_action(text)
            return
        new_topic = intent.wants_media(text) and not intent.refers_to_listed_story(text)
        if not new_topic and self._open_story_request(text):
            return
        about_story = self._news_is_fresh() and news.story_number(text)
        online = self.settings.online_news or self.settings.online_market or self.settings.online_search
        if self.settings.smart_intent and online and not about_story:
            self._begin(text)
            previous = next((m["content"] for m in reversed(self.conversation.history) if m["role"] == "user"), "")
            threading.Thread(
                target=self._route, args=(self.request_id, text, previous, self.cancel),
                name="chat", daemon=True,
            ).start()
            self.refresh_state()
            return
        self._execute(text, self._story_plan(text) if about_story else self._plan_by_rules(text), begun=False)

    def _blocked_offline(self, text: str) -> bool:
        """A plan step that needs the internet while that is switched off: say so, and do not count it as done."""
        needs_search = text.startswith(("search for ", "research ", "what is the weather in "))
        needs_news = text.startswith("latest ") and text.endswith(" news")
        if (needs_search and not self.settings.online_search) or (needs_news and not self.settings.online_news):
            self.chain.miss()
            self._reply_directly(text, "I could not run that: " + ("online_search" if needs_search else "online_news")
                                 + " is switched off in settings, so nothing was looked up.")
            return True
        return False

    def _yes_to_nothing(self, text: str) -> bool:
        last = next((m["content"] for m in reversed(self.conversation.history) if m["role"] == "assistant"), "")
        asked = "?" in last and re.search(
            r"\b(close|delete|remove|click|send|open|replace|add|move|copy|create|rename|type|paste)\b", last, re.I)
        if not ((confirm.YES.match(text) or confirm.CASUAL.match(text))
                and (asked or re.search(r"\bsay yes or no\b", last, re.I))):
            return False
        self._reply_directly(text, "I have not done anything. Please say the action again, for example "
                                   "\"close the Classroom tab in Brave\".")
        return True

    def _understand_action(self, text: str) -> None:
        recent = [m["content"] for m in self.conversation.history if m["role"] == "user"][-4:]
        self._begin(text)
        threading.Thread(target=self._translate, args=(self.request_id, text, recent, self.cancel),
                         name="action", daemon=True).start()
        self.refresh_state()

    def _translate(self, request_id: int, text: str, recent: list[str], cancel: CancelToken) -> None:
        """Worker thread: which of the fixed actions did the user mean?"""
        options = {"num_ctx": self.settings.context_tokens, "num_predict": 120, "temperature": 0.0}
        if self.settings.compute == "cpu" or self.gpu_broken:
            options["num_gpu"] = 0
        command = None
        try:
            reply = self.client.chat_stream(
                self.settings.model, actions.messages(text, recent), lambda piece: None, cancel,
                options=options, keep_alive=self.settings.keep_alive, response_format=actions.SCHEMA,
            )
            command = actions.command(reply, text, recent)
        except Cancelled:
            return
        except AIError as exc:
            log.warning("Understanding an action failed: %s", exc)
        except Exception:
            log.exception("Understanding an action failed")
        if not self._quitting:
            self.action_ready.emit(request_id, command or "")

    def _on_action(self, request_id: int, command: str) -> None:
        if request_id != self.request_id or self.cancel is None:
            return
        text = self.pending_text
        self._finish_request()
        self.said_instead = text
        self.private_turn = command.startswith("type ")
        try:
            done = bool(command) and (self.hands.handle(command)
                                      or (self.assistant is not None and self.assistant.handle(command)))
            if not done:
                self._reply_directly(text, "I did not do anything: I could not work out the action. Try naming it, "
                                           "like \"close the Classroom tab in Brave\".")
        finally:
            self.said_instead = None
            self.private_turn = False

    def play_video(self, said: str, text: str, program: str | None) -> None:
        """Open the video itself in the browser, not a list to click."""
        recent = [m["content"] for m in self.conversation.history if m["role"] == "user"][-4:]
        self._begin(said)
        threading.Thread(target=self._find_video, args=(self.request_id, text, recent, program, self.cancel),
                         name="video", daemon=True).start()
        self.refresh_state()

    def show_video(self, said: str, words: str, link: str, program: str | None) -> None:
        """Again, the video just looked for. Looks once more if none was picked last time."""
        self._begin(said)

        def work(request_id: int, cancel: CancelToken) -> None:
            found = link or self.fetch_top_video(words) or ""
            if not self._quitting and not cancel.cancelled:
                self.video_ready.emit(request_id, words, found, program or "")

        threading.Thread(target=work, args=(self.request_id, self.cancel), name="video", daemon=True).start()
        self.refresh_state()

    def _find_video(self, request_id: int, text: str, recent: list[str], program: str | None,
                    cancel: CancelToken) -> None:
        """Worker thread: decide the search words, then the top result."""
        words = watching.named_query(text)
        link = None
        try:
            if words is None:
                options = {"num_ctx": self.settings.context_tokens, "num_predict": 80, "temperature": 0.0}
                if self.settings.compute == "cpu" or self.gpu_broken:
                    options["num_gpu"] = 0
                words = watching.query(self.client.chat_stream(
                    self.settings.model, watching.messages(text, recent), lambda piece: None, cancel,
                    options=options, keep_alive=self.settings.keep_alive, response_format=watching.SCHEMA))
        except Cancelled:
            return
        except AIError as exc:
            log.warning("Choosing what to play failed: %s", exc)
        words = words or (recent[-1] if recent else text)
        try:
            link = self.fetch_top_video(words)
        except Exception:
            log.exception("Looking for the video failed")
        if not self._quitting and not cancel.cancelled:
            self.video_ready.emit(request_id, words, link or "", program or "")

    def _on_top_video(self, request_id: int, words: str, link: str, program: str) -> None:
        if request_id != self.request_id or self.cancel is None:
            return
        said = self.pending_text
        self._finish_request()
        self.last_watch = (words, link, time.monotonic())
        address = link or sites.web_youtube(words)
        try:
            if program:
                self.hands.web.open_in(program, address)
                opened = True
            else:
                opened = self.open_url(address)
        except (ToolError, OSError) as exc:
            log.warning("Opening the video failed: %s", exc)
            opened = False
        if not opened:
            reply = "I could not open your browser."
        elif link:
            reply = f"Opening the top YouTube video for {words}."
        else:
            reply = f"I could not pick a video, so I opened the YouTube results for {words}."
        self.said_instead = said
        try:
            self._reply_directly(said, reply)
        finally:
            self.said_instead = None

    def _story_plan(self, text: str) -> intent.Plan:
        """A question about a listed story: read the article if its publisher allows."""
        number = news.story_number(text) or 0
        wants_more = re.search(r"\b(explain|more|read|detail|full|about|summari)", text, re.I)
        if wants_more and 1 <= number <= len(self.stories) and article.allowed(self.stories[number - 1].link):
            return intent.Plan(article=number)
        return intent.Plan()

    def _market_overview(self, text: str) -> None:
        self._begin(text)
        self.pending_tool = "market"
        self.pending_sources = True

        def work(request_id: int, cancel: CancelToken) -> None:
            try:
                reply = market.overview(self.fetch_series)
                try:
                    stories, failed = self._use("online.search", query="stock market today Sensex Nifty")
                    stories = [s for s in stories if s.category == "search"]
                    if stories:
                        self.news_ready.emit(request_id, stories, failed)
                        reply += f" The top market headline, from {stories[0].source}: {stories[0].title}."
                except ToolError as exc:
                    log.info("No market headlines: %s", exc)
                if not cancel.cancelled:
                    self.token.emit(request_id, reply)
                    self.reply_done.emit(request_id, reply)
            except ToolError as exc:
                self.reply_failed.emit(request_id, str(exc))

        threading.Thread(target=work, args=(self.request_id, self.cancel), name="market", daemon=True).start()
        self.refresh_state()

    def _research(self, question: str, said: str | None = None) -> None:
        """Read what the web says in the user's browser, then answer from it."""
        if said is None:  # following an answer that did not know
            note = "Let me research that."
            self.panel.add_message("assistant", note)
            self._say(note)
            self._begin(question, show_user=False)
        elif not self.settings.research_in_browser:
            self._execute(said, intent.Plan("search", query=research.query_from(question)), begun=False)
            return
        else:
            self._begin(said)
        if not self.settings.research_in_browser:
            self._execute(question, intent.Plan("search", query=research.query_from(question)), begun=True)
            return
        self.pending_tool = "research"
        threading.Thread(target=self._read_and_answer, args=(self.request_id, question, self.cancel),
                         name="research", daemon=True).start()
        self.refresh_state()

    def _read_and_answer(self, request_id: int, question: str, cancel: CancelToken) -> None:
        """Worker thread."""
        try:
            text = self.read_research(research.query_from(question))
            if cancel.cancelled:
                raise Cancelled
            options = {"num_ctx": self.settings.context_tokens, "num_predict": self.settings.max_reply_tokens,
                       "temperature": 0.1}
            if self.settings.compute == "cpu" or self.gpu_broken:
                options["num_gpu"] = 0
            reply = self.client.chat_stream(
                self.settings.model, research.messages(question, text, f"{datetime.now():%d %B %Y}"),
                lambda piece: self.token.emit(request_id, piece), cancel,
                options=options, keep_alive=self.settings.keep_alive)
            if not reply.strip():
                raise AIError("The model returned an empty reply.")
            self.reply_done.emit(request_id, reply)
        except Cancelled:
            self.reply_stopped.emit(request_id)
        except (ToolError, AIError) as exc:
            self.reply_failed.emit(request_id, str(exc))
        except Exception:
            log.exception("Research failed")
            self.reply_failed.emit(request_id, "Something went wrong while researching that.")

    def background(self, said: str, work: Callable, then: Callable, timeout: float = 60.0) -> None:
        """Do `work` off the interface thread, then answer on it. A newer request or Stop drops it."""
        translated = self.said_instead is not None
        said = self.said_instead if translated else said
        self._begin(said, show_user=not translated)
        request = self.request_id

        def finish(step: Callable[[], None]) -> None:
            if request != self.request_id or self.cancel is None:
                return
            self._finish_request()
            self.said_instead = said  # already shown on screen
            try:
                step()
            except (ToolError, OSError) as exc:
                self.chain.fail()
                self._reply_directly(said, str(exc))
            finally:
                self.said_instead = None

        def failed(message: str) -> None:
            def step() -> None:
                raise ToolError(message)

            finish(step)

        self.job = self.jobs.start(work, lambda result: finish(lambda: then(result)), failed, timeout)
        self.refresh_state()

    def _begin(self, text: str, show_user: bool = True) -> None:
        """Show the request and mark IGRUS busy with it."""
        self.request_id += 1
        self.cancel = CancelToken()
        self.history_stub = None
        self.pending_text = text
        self.pending_sources = False
        self.pending_tool = ""
        self.reply_so_far = ""
        self.sentences = SentenceBuffer()
        if show_user:
            self.panel.add_message("user", text)
        self.panel.begin_reply()
        self.panel.set_busy(True)

    def _route(self, request_id: int, text: str, previous: str, cancel: CancelToken) -> None:
        """Worker thread: ask the model which tool fits."""
        options = {"num_ctx": self.settings.context_tokens, "num_predict": 120, "temperature": 0.0}
        if self.settings.compute == "cpu" or self.gpu_broken:
            options["num_gpu"] = 0
        plan = None
        try:
            reply = self.client.chat_stream(
                self.settings.model, intent.messages(text, previous), lambda piece: None, cancel,
                options=options, keep_alive=self.settings.keep_alive, response_format=intent.SCHEMA,
            )
            plan = intent.parse(reply, text, previous)
        except Cancelled:
            return
        except AIError as exc:
            log.warning("Choosing a tool failed, using keyword rules: %s", exc)
        except Exception:
            log.exception("Choosing a tool failed")
        if not self._quitting:
            self.routed.emit(request_id, plan)

    def _on_routed(self, request_id: int, plan: intent.Plan | None) -> None:
        if request_id != self.request_id or self.cancel is None:
            return
        if plan is None:
            plan = self._plan_by_rules(self.pending_text)
        log.info("Request %d handled by: %s", request_id, plan.tool)  # the tool only, never the words
        self._execute(self.pending_text, plan, begun=True)

    def _plan_by_rules(self, text: str) -> intent.Plan:
        """Keyword routing: used when the model cannot choose."""
        categories = news.detect_request(text) if self.settings.online_news else None
        lookup = web.detect_search(text) if self.settings.online_search else None
        if lookup and categories and web.asks_about_topic(text):
            categories = None  # "news about cricket" is a search
        city = web.detect_weather(text) if self.settings.online_search else None
        if city is not None:
            return intent.Plan("weather", city=city)
        if categories:
            return intent.Plan("news", categories=categories)
        explicit = re.match(r"\W*(?:please )?(?:search|google|look up)\b", text, re.I)  # not a share price
        symbol = market.detect_request(text) if self.settings.online_market and not explicit else None
        if symbol is not None:
            return intent.Plan("stock", company=symbol)
        if lookup:
            return intent.Plan("search", query=lookup)
        return intent.Plan()

    def _execute(self, text: str, plan: intent.Plan, begun: bool) -> None:
        enabled = {"weather": self.settings.online_search, "search": self.settings.online_search,
                   "news": self.settings.online_news, "stock": self.settings.online_market}
        if self.settings.online_search and not (self._news_is_fresh() and intent.refers_to_listed_story(text)):
            plan = intent.with_media(plan, text)
        if not enabled.get(plan.tool, True):
            plan = intent.Plan()
        question = ""
        if plan.tool == "weather":
            city = plan.city or self.last_city or self.settings.home_city
            if city:
                self.last_city = city
                plan = intent.Plan("weather", city=city)
            else:
                question = ("Which city? Say, for example, weather in Mumbai. "
                            "Or tell me: my city is, followed by the name.")
        elif plan.tool == "stock" and not plan.company:
            question = "Which company or index shall I show? For example, say: Reliance stock."
        if question:
            if begun:
                self._finish_request()
            self._reply_directly(text, question, show_user=not begun)
            return
        if not begun:
            self._begin(text)
        self.pending_sources = plan.tool in ("news", "search")
        self.pending_tool = plan.tool
        self.cards.dismiss("videos")
        for number in (1, 2, 3):
            self.cards.dismiss(f"video-{number}")
        if plan.videos:
            self._offer_videos(plan.query or " ".join(plan.categories) + " news")
        messages = self.conversation.build_messages()
        if self.watcher.watched:
            messages[0]["content"] += (f"\n\nYou are watching these programs right now and will tell the user when "
                                       f"they close: {', '.join(self.watcher.watched)}.")
        if self._news_is_fresh():
            messages[0]["content"] += "\n\n" + news.GROUNDING.format(digest=news.digest(self.stories))
            self.last_story = news.story_number(text) or self.last_story
        if self.report and time.monotonic() - self.report_at < NEWS_CONTEXT_SECONDS:
            messages[0]["content"] += "\n\n" + market.context(self.report)
        if not plan.article and self.article_context and time.monotonic() - self.article_at < NEWS_CONTEXT_SECONDS:
            messages[0]["content"] += "\n\n" + self.article_context
        # The new message goes into history only once it has been answered.
        messages.append({"role": "user", "content": text})
        threading.Thread(
            target=self._generate, args=(self.request_id, messages, self.cancel, plan),
            name="chat", daemon=True,
        ).start()
        self.refresh_state()

    def _use(self, tool: str, **arguments):
        """Run a registered tool from a worker thread; raise its message if it failed."""
        result = self.registry.run(tool, arguments)
        if not result.ok:
            raise ToolError(result.error)
        return result.data

    def _generate(self, request_id: int, messages: list[dict], cancel: CancelToken, plan: intent.Plan) -> None:
        """Worker thread."""
        options = {
            "num_ctx": self.settings.context_tokens,
            "num_predict": self.settings.max_reply_tokens,
            "temperature": self.settings.temperature,
        }
        use_cpu = self.settings.compute == "cpu" or self.gpu_broken
        received = False

        def on_token(piece: str) -> None:
            nonlocal received
            received = True
            self.token.emit(request_id, piece)

        def run(cpu: bool) -> str:
            return self.client.chat_stream(
                self.settings.model, messages, on_token, cancel,
                options={**options, "num_gpu": 0} if cpu else options,
                keep_alive=self.settings.keep_alive,
            )

        try:
            if plan.article:
                story = self.stories[plan.article - 1]
                try:
                    text = self._use("online.article", url=story.link)
                    self.article_context = article.context(story.title, story.source, text)
                    self.article_at = time.monotonic()
                    messages[0]["content"] += "\n\n" + self.article_context
                except ToolError as exc:  # fall back to the headline and summary
                    log.info("Article not read: %s", exc)
                    messages[0]["content"] += ("\n\nThe full article could not be read. Say that you only have "
                                               "the headline and short summary.")
            if plan.tool == "weather":
                reply = self._use("online.weather", city=plan.city)
                self.token.emit(request_id, reply)
                self.reply_done.emit(request_id, reply)
                self.weather_shown.emit(plan.city)
                return
            if plan.tool == "stock":  # figures are computed, never written by the model
                item = self._use("online.market", company=plan.company)
                if cancel.cancelled:
                    raise Cancelled
                reply = market.describe(item)
                self.market_ready.emit(request_id, item)
                self.token.emit(request_id, reply)
                self.reply_done.emit(request_id, reply)
                return
            if plan.tool == "search":
                stories, failed = self._use("online.search", query=plan.query)
                if cancel.cancelled:
                    raise Cancelled
                self.news_ready.emit(request_id, stories, failed)
                messages = web.answer_messages(messages[-1]["content"], stories)
                messages[0]["content"] += self.conversation.memory_note()
                options["temperature"] = min(options["temperature"], 0.2)
            if plan.tool == "news":
                stories, failed = self._use("online.news", categories=list(plan.categories))
                if cancel.cancelled:
                    raise Cancelled
                self.news_ready.emit(request_id, stories, failed)
                messages = news.summary_messages(messages[-1]["content"], stories)
                messages[0]["content"] += self.conversation.memory_note()
                options["temperature"] = min(options["temperature"], 0.2)  # stay close to the sources
            try:
                reply = run(use_cpu)
            except GPUFailure as exc:
                if use_cpu or received:
                    raise
                log.warning("GPU inference failed; retrying once on the CPU")
                self.gpu_broken = True
                self.cpu_fallback.emit(str(exc))
                reply = run(True)
            if not reply.strip():
                raise AIError("The model returned an empty reply.")
            self.reply_done.emit(request_id, reply)
        except Cancelled:
            self.reply_stopped.emit(request_id)
        except ToolError as exc:
            self.reply_failed.emit(request_id, str(exc))
        except AIError as exc:
            log.error("Reply failed: %s", exc)
            self.reply_failed.emit(request_id, str(exc))
        except Exception:
            log.exception("Unexpected failure while generating a reply")
            self.reply_failed.emit(request_id, "Something went wrong while generating the reply. See the log.")

    # ---- news ----------------------------------------------------------

    def _home_city_command(self, text: str) -> bool:
        home = re.match(r"^\s*(?:my (?:home )?city is|i live in)\s+([a-zA-Z .'-]+?)[.! ]*$", text, re.I)
        if not home:
            return False
        self.settings.home_city = home.group(1).strip()
        self._save_settings()
        self._reply_directly(text, f"Understood. I will use {self.settings.home_city} for the weather.")
        return True

    def _offer_videos(self, query: str) -> None:
        link = "https://www.youtube.com/results?" + urlencode({"search_query": query})
        self.cards.show(Notice(
            "Videos on YouTube", query, kind="info", persistent=True, key="videos",
            actions=[("Watch", lambda: self._open_link(link))],
        ))
        key = videos.api_key()
        if not key:
            return

        def work() -> None:
            try:
                found = self.fetch_videos(query, key)
                pictures = []
                for video in found:
                    try:
                        pictures.append(self.fetch_thumbnail(video.thumbnail))
                    except Exception:
                        pictures.append(b"")
                if not self._quitting:
                    self.videos_ready.emit(query, list(zip(found, pictures)))
            except ToolError as exc:
                log.warning("%s", exc)

        threading.Thread(target=work, name="videos", daemon=True).start()

    def _on_videos(self, query: str, found: list) -> None:
        self.cards.dismiss("videos")
        for number, (video, picture) in enumerate(found, 1):
            self.cards.show(Notice(
                f"Video · {video.channel}", video.title, key=f"video-{number}", persistent=True,
                details=video.description,
                actions=[("Watch", lambda link=video.link: self._open_link(link))],
            ))
            card = self.cards.get(f"video-{number}")
            if card is not None and picture:
                card.set_image(picture)

    def _summarise_results(self, text: str) -> None:
        messages = chains.summary_messages(self.chain.results, self.conversation.memory_note())
        self._begin(text)
        self.history_stub = "[summarised the results of a task]"
        threading.Thread(
            target=self._generate, args=(self.request_id, messages, self.cancel, intent.Plan()),
            name="chat", daemon=True,
        ).start()
        self.refresh_state()

    # ---- plans -----------------------------------------------------------

    def _make_plan(self, text: str) -> None:
        question = planner.question_for(text) or plan_draft.conflict(text)
        if question:
            self._reply_directly(text, question)
            return
        if planner.is_conditional(text):
            self._reply_directly(text, "I cannot make one step depend on what another finds. Ask me to look it "
                                       "up first, then tell me what to do.")
            return
        self._begin(text)

        def work(request_id: int, cancel: CancelToken) -> None:
            now = datetime.now()
            try:
                reply = self.client.chat_stream(
                    self.settings.model, planner.messages(text, now), lambda piece: None, cancel,
                    options={"num_ctx": self.settings.context_tokens, "num_predict": 300, "temperature": 0.2,
                             **({"num_gpu": 0} if self.gpu_broken else {})},
                    keep_alive=self.settings.keep_alive, response_format=planner.SCHEMA,
                )
                self.plan_ready.emit(request_id, plan_draft.draft(
                    reply, text, now, self.settings.home_city, self.settings.research_in_browser,
                    self.settings.online_search, self.settings.online_news))
            except Cancelled:
                return
            except AIError as exc:
                self.reply_failed.emit(request_id, str(exc))

        threading.Thread(target=work, args=(self.request_id, self.cancel), name="chat", daemon=True).start()
        self.refresh_state()

    def _on_plan(self, request_id: int, draft: plan_draft.Draft) -> None:
        if request_id != self.request_id or self.cancel is None:
            return
        if draft.question or not draft.steps:
            said = self.pending_text
            self._finish_request()
            self._reply_directly(said, draft.question or " ".join(draft.notes) or "I could not turn that into safe "
                                                                                "steps. Tell me the steps instead.",
                                 show_user=False)
            return
        notes = list(draft.notes)
        if draft.dropped:
            notes.append(f"I left out {draft.dropped} step{'s' if draft.dropped > 1 else ''} the model suggested "
                         "that did not match what you asked.")
        reply = self._show_plan(draft.steps, notes)
        self.token.emit(request_id, reply)
        self.reply_done.emit(request_id, reply)

    def _show_plan(self, steps: list[plan_draft.Step], notes: list[str], intro: str = "") -> str:
        """Remember the plan, put it on a card, and return what to say. Nothing runs until it is approved."""
        self.plan_steps, self.plan_notes = list(steps), list(notes)
        self.proposed_plan = [s.text for s in steps]
        self.plan_at = time.monotonic()
        required = sum(s.required for s in steps)
        optional = len(steps) - required
        suggestions = not required
        listed = plan_draft.render(steps, notes, suggestions)
        actions = [("Cancel", self._drop_plan), ("Start", self._start_plan)]
        if required and optional:
            actions.append(("Start all", lambda: self._start_plan(include_optional=True)))
        self.cards.show(Notice("Proposed plan", listed, kind="permission", key="plan", actions=actions))
        count = f"{len(steps)} step{'s' if len(steps) != 1 else ''}"
        if suggestions:
            how = "Say start to run all of it, remove step 2 to take one out, or cancel."
            head = f"Nothing you said was a fixed action, so this is my suggestion: {count}. {how}"
        else:
            more = f" and {optional} optional" if optional else ""
            how = ("Say start to run the required steps" + (", start all to include the optional ones" if optional
                                                            else "") + ", remove step 2 to take one out, or cancel.")
            head = f"Here is a plan: {required} required{more}. {how}"
        return f"{intro}{head}\n{listed}"

    def _yes_no_question_open(self) -> bool:
        assistant, skills = self.assistant, self.skills
        return bool(self.proposed_plan or self.hands.pending or self.search_offer
                    or (self.dev is not None and self.dev.waiting)
                    or (assistant is not None and (assistant.awaiting_permission or assistant.awaiting_delete))
                    or (skills is not None and (skills.waiting_permission or skills.waiting_approval)))

    def _needs_clear_yes(self) -> bool:
        """Something that deletes, sends, publishes or switches off is waiting."""
        return bool((self.hands.pending is not None and self.hands.pending[3])
                    or (self.dev is not None and self.dev.waiting and self.dev.waiting[0] in dev_skill.PUBLISHES)
                    or (self.assistant is not None and self.assistant.awaiting_delete))

    def _answer_open_question(self, text: str) -> bool:
        was_open = self._waiting_for_answer() or self.search_offer is not None
        handled = self._route_answer(text)
        if was_open and not handled:
            self.chain.fail()  # moved on without agreeing
        return handled

    def _route_answer(self, text: str) -> bool:
        """The only place a pending question can be answered. Anything else closes it, so a later
        "yes" can never approve something the user had moved on from."""
        if self._yes_no_question_open():
            strict = self._needs_clear_yes()
            if confirm.CASUAL.match(text) or (strict and confirm.YES.match(text) and not confirm.CLEAR_YES.match(text)):
                self._reply_directly(text, "Please say yes to confirm, or no.")
                return True
        if self.hands.pending and self.hands._answer(text):
            return True
        if self._answer_search_offer(text):
            return True
        if self.proposed_plan and self._answer_plan(text):
            return True
        if self.dev is not None and self.dev.answer(text):
            return True
        assistant = self.assistant
        if assistant is not None and (assistant._answer_delete(text) or assistant._answer_permission(text)
                                      or assistant._answer_time(text)):
            return True
        return self.skills is not None and self.skills.answer_open(text)

    _START_ALL = re.compile(
        r"^\W*(?:(?:start|run|do) (?:it )?(?:all|everything)|include (?:all|everything|the (?:optional|suggested)"
        r"(?: steps?)?|the suggestions?)|start with (?:the )?(?:optional|suggestions?|everything)"
        r"|yes,? (?:to )?(?:all|everything))[ .!]*$", re.I)
    _REMOVE = re.compile(
        r"^\W*(?:remove|drop|delete|skip|leave out|take out)(?: (?:step|number))? ?(\d)\b[ .!]*$"
        r"|^\W*(?:without|skip|drop|remove) the (search|research|reminder|weather|project|laptop|news)(?: step)?[ .!]*$",
        re.I)
    _KINDS = {"search": ("search for ", "research "), "research": ("search for ", "research "),
              "reminder": ("remind me",), "weather": ("what is the weather",), "project": ("create a new project",),
              "laptop": ("how is my laptop",), "news": ("latest ",)}

    def _answer_plan(self, text: str) -> bool:
        if confirm.expired(self.plan_at):
            self._forget_plan()
            return False
        if self._START_ALL.match(text):
            self.panel.add_message("user", text)
            self._start_plan(include_optional=True)
            return True
        if confirm.YES.match(text) or re.match(r"^\W*(?:start|run it)[ .!]*$", text, re.I):
            self.panel.add_message("user", text)
            self._start_plan()
            return True
        if re.match(r"^\W*(?:cancel|no|stop|never ?mind)[ .!]*$", text, re.I):
            self.panel.add_message("user", text)
            self._drop_plan()
            return True
        removal = self._REMOVE.match(text)
        if removal:
            self._remove_from_plan(text, removal)
            return True
        self._forget_plan()  # they moved on; nothing runs
        return False

    def _remove_from_plan(self, text: str, removal) -> None:
        """A changed plan is shown again and needs a fresh approval."""
        steps = self._current_plan_steps()
        if removal.group(1):
            number = int(removal.group(1))
            # numbers follow the order shown: required steps first
            ordered = [*(s for s in steps if s.required), *(s for s in steps if not s.required)]
            kept = [s for i, s in enumerate(ordered, 1) if i != number] if 1 <= number <= len(steps) else steps
        else:
            prefixes = self._KINDS[removal.group(2).lower()]
            kept = [s for s in steps if not s.text.startswith(prefixes)]
        if len(kept) == len(steps):
            self._reply_directly(text, "There is no such step. The plan is unchanged: say start, remove a step "
                                       "by its number, or cancel.")
            return
        if not kept:
            self._forget_plan()
            self._reply_directly(text, "That was the last step, so there is no plan. Nothing was run.")
            return
        reply = self._show_plan(kept, self.plan_notes, intro="Updated. ")
        self._reply_directly(text, reply)

    def _current_plan_steps(self) -> list[plan_draft.Step]:
        """The steps with their labels; steps set another way count as required."""
        if [s.text for s in self.plan_steps] == self.proposed_plan:
            return self.plan_steps
        return [plan_draft.Step(text) for text in self.proposed_plan]

    def _forget_plan(self) -> None:
        self.proposed_plan, self.plan_steps, self.plan_notes = [], [], []
        self.cards.dismiss("plan")

    def _start_plan(self, include_optional: bool = False) -> None:
        planned = self._current_plan_steps()
        self._forget_plan()
        everything = include_optional or not any(s.required for s in planned)  # a suggested plan is all optional
        steps = [s.text for s in planned if everything or s.required]
        lookups = {i for i, step in enumerate(steps) if planner.is_lookup(step)}
        if len(lookups) >= 2:
            steps = [*steps, "summarise what you found"]
        if steps:
            self.chain.start(steps, spoken=False, lookups=lookups)

    def _drop_plan(self) -> None:
        self._forget_plan()
        self.panel.add_message("assistant", "Cancelled. Nothing was run.")
        self._say("Cancelled. Nothing was run.")
        self.refresh_state()

    # ---- watching programs, quiet hours, what is going on -----------------

    def _acknowledgement(self, text: str) -> bool:
        """"Okay" or "thanks" after IGRUS did something itself. The model did not do it and may deny it."""
        match = re.match(r"^\W*(okay|ok|alright|all right|cool|great|good|nice|perfect|thanks|thank you)"
                         r"(?:[, ]+igrus)?\W*$", text, re.I)
        history = self.conversation.history
        if not (match and self.last_direct and history and history[-1]["content"] == self.last_direct
                and "?" not in self.last_direct):
            return False
        self._reply_directly(text, "You're welcome." if match.group(1).lower().startswith("thank") else "Alright.")
        return True

    def quiet(self) -> bool:
        return watch.is_quiet(self.settings.quiet_start, self.settings.quiet_end)

    def _watch_command(self, text: str) -> bool:
        stop = watch.stop_request(text)
        if stop is not None:
            done = self.watcher.remove(stop)
            self._reply_directly(text, f"I have stopped watching {stop}." if done else f"I was not watching {stop}.")
            return True
        name = watch.watch_request(text)
        if name is None:
            return False
        if self.watcher.add(name):
            self.watch_timer.start(10_000)
            self._reply_directly(text, f"I will tell you when {name} closes. IGRUS must stay running.")
        else:
            self._reply_directly(text, f"I do not see a program called {name} running.")
        return True

    def check_watched(self) -> None:
        for name in self.watcher.check():
            self.cards.show(Notice(f"{name.title()} has closed", "The program you asked me to watch is no longer "
                                   "running.", kind="reminder", key=f"watch-{name}"))
            if not (self.quiet() or self.listening):
                self._say(f"{name} has closed.")
        if not self.watcher.watched:
            self.watch_timer.stop()

    def _quiet_command(self, text: str) -> bool:
        request = watch.quiet_request(text)
        if request is None:
            return False
        if request == "off":
            self.settings.quiet_start = self.settings.quiet_end = ""
            reply = "Quiet hours are off."
        else:
            self.settings.quiet_start, self.settings.quiet_end = request
            reply = (f"Quiet from {request[0]} to {request[1]}. Reminders and warnings will appear as cards "
                     "without being spoken.")
        self._save_settings()
        self._reply_directly(text, reply)
        return True

    def _task_command(self, text: str) -> bool:
        if not re.match(r"^\W*(?:show (?:me )?(?:my |the )?(?:active |running )?tasks|what are you (?:doing|working on)"
                        r"|any (?:active|running) tasks)\W*$", text, re.I):
            return False
        items = []
        if self.chain.active:
            items.append(f"a task at step {self.chain.next} of {len(self.chain.steps)}")
        if self.watcher.watched:
            items.append(f"watching {', '.join(self.watcher.watched)}")
        if self.assistant is not None:
            count = len(self.assistant.store.reminders())
            if count:
                items.append(f"{count} reminder{'s' if count > 1 else ''} waiting")
        if self.proposed_plan:
            items.append("a plan waiting for your answer")
        self._reply_directly(text, "Right now: " + "; ".join(items) + "." if items else "Nothing is running.")
        return True

    # ---- system warnings -------------------------------------------------

    # ---- pictures --------------------------------------------------------

    def _reply_directly(self, text: str, reply: str, show_user: bool = True) -> None:
        """An answer IGRUS composes itself, without the model."""
        if self.said_instead is not None:
            text, show_user = self.said_instead, False
        if show_user:
            self.panel.add_message("user", text)
        self.panel.add_message("assistant", reply)
        self._say(reply)
        self.last_direct = reply
        self.chain.record(reply)
        self._remember_turn(text, reply)
        self._continue_conversation()
        self.refresh_state()

    # ---- market --------------------------------------------------------

    def user_stop(self) -> None:
        """The Stop button or menu: also ends a task with several steps."""
        self.chain.cancel("You stopped it.")
        self.stop()

    def stop(self) -> None:
        """Stop listening and speaking, and abandon any reply in progress."""
        if self.listening or self.transcribing or self._greeting:
            self.cancel_listening()
        self.speech.stop()
        self._on_speech_state(False)
        if self.cancel is not None:
            log.info("Reply %d cancelled before it finished", self.request_id)
            self.cancel.cancel()
            self.jobs.cancel(self.job)
            self._on_stopped(self.request_id)

    def _on_token(self, request_id: int, piece: str) -> None:
        if request_id != self.request_id or self.cancel is None:
            return
        self.reply_so_far += piece
        self.panel.append_reply(piece)
        for sentence in self.sentences.feed(piece):
            self._say(sentence)

    def _finish_request(self) -> None:
        self.cancel = None
        self.panel.end_reply()
        self.panel.set_busy(False)
        self.refresh_state()

    def _on_done(self, request_id: int, reply: str) -> None:
        if request_id != self.request_id or self.cancel is None:
            return
        for sentence in self.sentences.flush():
            self._say(sentence)
        self.chain.record(reply)
        self._remember_turn(self.pending_text, reply)
        used_news = self.pending_sources
        tool, question = self.pending_tool, self.pending_text
        self._finish_request()
        if not used_news and _CLAIMS_ACTION.search(reply):  # the chat model cannot act
            self.panel.add_message("error", "Correction: nothing was actually done on your laptop just now.")
        if used_news:
            self._show_sources()
        unknown = (_admits_not_knowing(reply) if tool in ("chat", "news")
                   else _NOT_FOUND.search(reply) if tool == "search" else None)
        if (unknown and self.settings.online_search and not self.chain.active and not _PERSONAL.search(question)
                and redact(question) == question):
            self._offer_search(question)
        self._continue_conversation()
        if not self.panel.isVisible():
            self.cards.show(Notice(
                "Reply ready", "I have finished answering your request.", kind="success",
                actions=[("Show", self.show_panel)], key="reply",
            ))

    def _offer_search(self, question: str) -> None:
        """Nothing goes to the web until the user says so."""
        self.search_offer = (question, time.monotonic())
        offer = "Would you like me to search the web for it?"
        self.panel.add_message("assistant", offer)
        self._say(offer)
        self.conversation.add("assistant", offer)

    def _answer_search_offer(self, text: str) -> bool:
        if self.search_offer is None:
            return False
        question, asked = self.search_offer
        self.search_offer = None
        if confirm.expired(asked):
            return False
        if confirm.YES.match(text) or _SEARCH_IT.match(text):
            self._research(question, said=text)
            return True
        if re.match(r"^\W*(?:no|nope|no thanks|cancel|don'?t|never ?mind)\W*$", text, re.I):
            self._reply_directly(text, "Alright, I will not search.")
            return True
        return False

    def _on_stopped(self, request_id: int) -> None:
        if request_id != self.request_id or self.cancel is None:
            return
        if self.reply_so_far:
            self._remember_turn(self.pending_text, self.reply_so_far + " [stopped by user]")
        self._finish_request()

    def _on_failed(self, request_id: int, message: str) -> None:
        if request_id != self.request_id or self.cancel is None:
            return
        text = self.pending_text
        self.chain.error()
        self.error_until = time.monotonic() + 6
        QTimer.singleShot(6200, self.refresh_state)
        self._finish_request()
        self.panel.add_message("error", f"I could not complete that. {message}")
        self.cards.show(Notice(
            "Request failed", message, kind="error",
            actions=[("Retry", lambda: self.send(text))], key="request",
        ))
        self.check_health()

    def new_conversation(self) -> None:
        self.stop()
        self.stories = []
        self.report = None
        self.article_context = ""
        self.last_watch = ("", "", 0.0)
        self._forget_plan()
        self.search_offer = None
        self.last_direct = None
        self.hands.last_tab = ""
        self.chain.results = []
        if self.dev is not None:
            self.dev.forget_context()
        if self.skills is not None:
            self.skills.forget_context()
        self.chart_window.hide()
        self.conversation.clear()
        self.panel.clear_messages()

    # ---- history -------------------------------------------------------

    def _load_history(self) -> list[dict]:
        if self.store is None or not self.settings.save_history:
            return []
        try:
            return self.store.recent(20)
        except sqlite3.Error:
            log.exception("Could not load history")
            return []

    def _remember_turn(self, user: str, reply: str) -> None:
        stub, self.history_stub = self.history_stub, None
        saved_user, saved_reply = for_history(user, stub or reply)
        if self.private_turn:
            user = saved_user = "[a typing request; not saved]"
            saved_reply = "[asked before typing]"
        self.conversation.add("user", without_dictation(user))
        self.conversation.add("assistant", reply)
        if self.store is None or not self.settings.save_history:
            return
        try:
            self.store.add("user", saved_user)
            self.store.add("assistant", saved_reply)
        except sqlite3.Error as exc:
            log.error("Could not save history: %s", exc)
            self.cards.show(Notice("History not saved", str(exc), kind="error", key="history"))

    # ---- speech --------------------------------------------------------

    def _say(self, text: str) -> None:
        if self.settings.voice_enabled:
            self.speech.say(text)

    def _on_speech_state(self, speaking: bool) -> None:
        self.speaking = speaking
        if self.listener is not None:
            self.listener.set_paused(speaking)  # no self-triggering
        self.refresh_state()

    def _on_speech_error(self, message: str) -> None:
        self.cards.show(Notice(
            "Speech problem", message, kind="error",
            details=getattr(self.speech, "last_error", "") or "", key="speech",
        ))

    # ---- settings ------------------------------------------------------

    def _save_settings(self) -> None:
        try:
            self.persist_settings(self.settings)
        except OSError as exc:
            self.cards.show(Notice("Setting not saved", str(exc), kind="error", key="settings"))

    # ---- health and recovery -------------------------------------------

    def show_manager(self) -> None:
        if self.assistant is None:
            return
        self.manage_window.refresh()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.manage_window.move(area.left() + 24, area.top() + 24)
        self.manage_window.show()
        self.manage_window.raise_()

    def refresh_manager(self) -> None:
        if self.manage_window.isVisible():
            self.manage_window.refresh()

    def _on_hotkey_failed(self, message: str) -> None:
        self.cards.show(Notice(
            "Hotkey unavailable", message, kind="warning",
            details="Change 'hotkey' in settings.json, or activate me from the tray icon.", key="hotkey",
        ))

    # ---- state ---------------------------------------------------------

    def current_state(self) -> State:
        if self.speaking:
            return State.SPEAKING
        if self.listening:
            return State.LISTENING
        if self.transcribing:
            return State.TRANSCRIBING
        if self.cancel is not None:
            return State.THINKING
        if self.chain.active:
            return State.EXECUTING
        if self._waiting_for_permission():
            return State.PERMISSION
        if time.monotonic() < self.error_until:
            return State.ERROR
        if self.ai_ok is False:
            return State.OFFLINE
        return State.AWAITING if self.awaiting else State.IDLE

    def _waiting_for_permission(self) -> bool:
        assistant, skills = self.assistant, self.skills
        return bool(
            self.proposed_plan
            or self.hands.pending
            or (self.dev is not None and self.dev.waiting)
            or (assistant is not None and assistant.awaiting_permission)
            or (skills is not None and (skills.waiting_permission or skills.waiting_approval or skills.choices))
        )

    def _waiting_for_answer(self) -> bool:
        """Any question still open, so a typed "cancel" or "never mind" is its answer."""
        assistant, skills = self.assistant, self.skills
        return bool(self._waiting_for_permission()
                    or (assistant is not None and (assistant.awaiting_time or assistant.awaiting_delete))
                    or (skills is not None and skills.waiting_name))

    def refresh_state(self) -> None:
        state = self.current_state()
        self.orb.set_state(state)
        voice = "voice on" if self.settings.voice_enabled else "voice off"
        mode = " · CPU mode" if self.gpu_broken or self.settings.compute == "cpu" else ""
        if self.settings.mic_muted:
            mic = "mic muted"
        elif self.listening:
            mic = "● mic listening"
        elif self.mic_open:
            mic = "● mic on for wake word"
        else:
            mic = "mic off"
        self.panel.set_status(f"{state.value} · {self.settings.model}{mode} · {voice} · {mic}", self.orb.colour())
        if self.speaking or self.cancel is not None:
            label = "Interrupt"
        elif self.listening:
            label = "Done"
        else:
            label = "Cancel" if self._greeting else "Talk"
        self.panel.talk.setText(label)
        self.tray.setToolTip(f"IGRUS: {state.value} · {mic}")

    # ---- shutdown ------------------------------------------------------

    def shutdown(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        log.info("Shutting down")
        self.health_timer.stop()
        self.monitor_timer.stop()
        self.watch_timer.stop()
        self.chain.cancel()
        if self.assistant is not None:
            self.assistant.stop()
        self.hands.stop()
        self.jobs.cancel_all()
        if self.cancel is not None:
            self.cancel.cancel()
            self.cancel = None
        if self.hotkey:
            self.hotkey.stop()
        self.speech.shutdown()
        if self.listener is not None:
            self.listener.shutdown()
        self.cards.clear()
        for window in (self.panel, self.orb, self.diagnostics_window, self.chart_window, self.manage_window):
            window.hide()
        self.tray.hide()
        if self.store:
            self.store.close()
        if self.assistant is not None:
            self.assistant.store.close()

    def quit(self) -> None:
        self.shutdown()
        QGuiApplication.quit()
