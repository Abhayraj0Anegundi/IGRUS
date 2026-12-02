"""Abilities that act on this laptop or on what was just shown: files, project workspaces,
system information and follow-up questions. Everything runs through the tool registry.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFileDialog

from .ai import intent
from .ai.ollama import AIError, Cancelled, CancelToken
from .core import confirm
from .core import followups
from .core.tools import Tool, ToolError, ToolResult
from .files import analysis, documents
from .files.access import Access
from .logs import log_path
from .online import market
from .system import info, workspace
from .ui.cards import Notice
from .voice.tts import SentenceBuffer

log = logging.getLogger(__name__)

FRESH_SECONDS = 30 * 60
_ACTION = re.compile(r"\b(?:find|read|search|summari[sz]e|open|show|list|explain|compare|check|where(?:'s| is)"
                     r"|look (?:at|in|through)|what(?:'s| is) in|what does)\b", re.I)
_FILE_NOUN = re.compile(r"\b(?:files?|documents?|reports?|resumes?|cv|readme|pdfs?|spreadsheets?|invoices?|notes"
                        r"|assignment file|presentations?|scans?|screenshots?)\b", re.I)
_MINE = re.compile(r"\b(?:my|our)\b", re.I)
_HOW_TO = re.compile(r"^\W*(?:how (?:do|can|should) (?:i|you)|how to)\b", re.I)
_OPEN_FOLDER = re.compile(r"\bopen\b.*\bfolder\b", re.I)
_ABOUT_DOCUMENT = re.compile(
    r"\b(?:it|its)\b|\b(?:the|that|this) (?:document|report|file|pdf|resume|spreadsheet)\b", re.I)
_GRANT = re.compile(r"^\W*(?:(?:please|igrus)[, ]+)?(?:allow|give you) access to (?:my |the )?"
                    r"(documents|downloads|desktop)(?: folder)?[ .!]*$", re.I)
_NUMBERS = {"first": 1, "one": 1, "1": 1, "second": 2, "two": 2, "2": 2, "third": 3, "three": 3, "3": 3,
            "fourth": 4, "four": 4, "4": 4, "fifth": 5, "five": 5, "5": 5}
_YES = re.compile(r"^\W*(?:yes|yeah|yep|create(?: it)?|confirm|go ahead|do it|approve)[ .!]*$", re.I)
_NO = re.compile(r"^\W*(?:no|nope|cancel|don'?t|stop|never ?mind)[ .!]*$", re.I)
_ANOTHER_REQUEST = re.compile(
    r"^\W*(?:open|what|how|who|when|where|why|is|can|could|play|set|show|close|remind|search|tell|delete|type)\b", re.I)
SAFE_TO_OPEN = {".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md", ".png", ".jpg", ".jpeg", ".bmp"}  # never .py and the like: opening runs them


def is_file_request(text: str) -> bool:
    return bool(_ACTION.search(text) and _FILE_NOUN.search(text) and _MINE.search(text)
                and not _HOW_TO.search(text) and not _OPEN_FOLDER.search(text))


def home_folder(name: str) -> Path:
    cloud = Path.home() / "OneDrive" / name
    return cloud if cloud.is_dir() else Path.home() / name


class Skills(QObject):
    searched = Signal(int, str, object)  # request id, question, ToolResult
    analysed = Signal(int, str, str, object)  # request id, kind, request, ToolResult

    def __init__(self, controller, store, opener: Callable[[str], None] | None = None,
                 workspace_base: Path | None = None) -> None:
        super().__init__()
        self.controller = controller
        self.store = store
        self.opener = opener or os.startfile
        self.workspace_base = workspace_base or home_folder("Documents") / "IGRUS Projects"
        self.access = Access(lambda: [t[5:] for t, _ in store.permissions() if t.startswith("read:")])
        self.shown_files: set[Path] = set()  # files named on a card, which the user may open from it
        self.registry = controller.registry
        for tool in (
            Tool("system.read", "Measure this laptop", {}, lambda cancel: info.measure(log_path()), timeout_seconds=15),
            Tool("files.search", "Find documents in allowed folders", {"query": str},
                 lambda query, cancel: documents.search(self.access, query, cancel), "folder", 20),
            Tool("files.read", "Extract the text of one allowed document", {"path": Path},
                 lambda path, cancel: documents.extract(self.access, path), "folder", 45),
            Tool("files.content", "Find words inside allowed files", {"term": str},
                 lambda term, cancel: analysis.find_in_files(self.access, term, cancel), "folder", 40),
            Tool("files.duplicates", "Find identical files in allowed folders", {},
                 lambda cancel: analysis.duplicates(self.access, cancel), "folder", 60),
            Tool("workspace.create", "Create an approved project folder", {"plan": workspace.Workspace},
                 lambda plan, cancel: workspace.create(plan, cancel), "approval", 30),
        ):
            self.registry.register(tool)
        self.document: documents.Document | None = None
        self.document_at = 0.0
        self.waiting_permission: str | None = None  # the request to run once a folder is allowed
        self.choices: tuple[str, list] | None = None
        self.waiting_name: str | None = None  # workspace kind
        self.waiting_approval: workspace.Workspace | None = None
        self.asked_at = 0.0  # when the open question was asked
        self.searched.connect(self._on_searched)
        self.analysed.connect(self._on_analysed)

    # ---- entry point ---------------------------------------------------------

    def handle(self, text: str) -> bool:
        return (
            self._answer_pending(text)
            or self._system(text)
            or self._workspace(text)
            or self._follow_up(text)
            or self._files(text)
        )

    def forget_context(self) -> None:
        self.document = None
        self.end_once()
        self.shown_files.clear()
        self.choices = self.waiting_name = self.waiting_approval = self.waiting_permission = None

    def end_once(self) -> None:
        """"Allow once" lasts for one request only."""
        self.access.once = set()

    def _say(self, text: str, reply: str) -> bool:
        self.controller._reply_directly(text, reply)
        return True

    def _announce(self, reply: str) -> None:
        """Something to say after a button press, with no new request."""
        self.controller.panel.add_message("assistant", reply)
        self.controller._say(reply)

    def answer_open(self, text: str) -> bool:
        """The reply to a question this part asked. Anything else, or a late reply, closes it."""
        if not (self.waiting_approval or self.waiting_name or self.choices or self.waiting_permission):
            return False
        if not confirm.expired(self.asked_at):
            if self.waiting_name and _ANOTHER_REQUEST.match(text):
                self.waiting_name = None  # a new request, not the project's name
            elif self._answer_pending(text):
                return True
        self.waiting_approval = self.waiting_name = self.choices = self.waiting_permission = None
        for key in ("folder", "workspace", "choose-file"):
            self.controller.cards.dismiss(key)
        return False

    def _answer_pending(self, text: str) -> bool:
        """Replies to a question IGRUS just asked. Anything else drops the question."""
        if self.waiting_approval is not None:
            plan, self.waiting_approval = self.waiting_approval, None
            if _YES.match(text):
                self._create(text, plan)
                return True
            if _NO.match(text):
                self.controller.cards.dismiss("workspace")
                return self._say(text, "Cancelled. Nothing was created.")
        if self.waiting_name is not None:
            kind, self.waiting_name = self.waiting_name, None
            if _NO.match(text):
                return self._say(text, "Very well, no project.")
            name = workspace.clean_name(re.sub(r"^\W*(?:call it|name it|it'?s)\s+", "", text, flags=re.I))
            if name and len(name.split()) <= 5:
                return self._propose(text, name, kind)
        if self.choices is not None:
            question, matches = self.choices
            self.choices = None
            picked = next((n for w, n in _NUMBERS.items() if re.search(rf"\b{w}\b", text, re.I)), None)
            if picked and picked <= len(matches):
                self.controller.cards.dismiss("choose-file")
                self._read(text, question, matches[picked - 1].path)
                return True
            self.end_once()
        if self.waiting_permission is not None:
            request, self.waiting_permission = self.waiting_permission, None
            if re.match(r"^\W*(?:always|yes[, ]+always)", text, re.I):
                self._grant(request, home_folder("Documents"), always=True)
                return True
            if _YES.match(text) or re.match(r"^\W*allow(?: it)?(?: once)?[ .!]*$", text, re.I):
                self._grant(request, home_folder("Documents"), always=False)
                return True
            if _NO.match(text):
                self.controller.cards.dismiss("folder")
                return self._say(text, "Understood. I will not look at your files.")
        return False

    # ---- system --------------------------------------------------------------

    def _system(self, text: str) -> bool:
        parts = info.parts_asked(text)
        if parts is None:
            return False
        def show(result: ToolResult) -> None:
            if not result.ok:
                self.controller.chain.miss()
            self._say(text, info.describe(result.data, parts) if result.ok else result.error)

        self.controller.background(text, lambda: self.registry.run("system.read", {}), show, timeout=20)
        return True

    # ---- follow-ups ----------------------------------------------------------

    def _follow_up(self, text: str) -> bool:
        c = self.controller
        if c._news_is_fresh():
            topic = followups.news_topic(text)
            if topic and c.settings.online_news:
                c._execute(text, intent.Plan("news", categories=[topic]), begun=False)
                return True
            if followups.wants_top_story(text):
                story = c.stories[0]
                c.last_story = 1
                c.cards.show(Notice(
                    f"1. {story.source}", story.title, details=story.summary, key="story-1",
                    actions=[("Open article", lambda: c._open_link(story.link))], timeout_ms=180000))
                return self._say(text, f"The publishers list this first: {story.title}, from {story.source}, "
                                       f"{story.when()}. {story.summary} Say open the first article to read it.")
        report = c.report if c.report and time.monotonic() - c.report_at < FRESH_SECONDS else None
        if report is None:
            return False
        period = followups.stock_period(text)
        if period:
            change = report.stats.get(period)
            label = {"week": "week", "month": "month", "half_year": "six months", "year": "year"}[period]
            if change is None:
                return self._say(text, f"I do not have a full {label} of data for {report.series.name}.")
            direction = "rose" if change >= 0 else "fell"
            return self._say(text, f"Over the last {label}, {report.series.name} {direction} {abs(change):.1f} percent. "
                                   "That is past performance, not a forecast.")
        other = followups.compare_with(text)
        if other:
            return self._compare(text, report, other)
        return False

    def _compare(self, text: str, first: market.Report, name: str) -> bool:
        c = self.controller
        c._begin(text)

        def work(request_id: int) -> None:
            try:
                second = c._use("online.market", company=name)
            except ToolError as exc:
                c.reply_failed.emit(request_id, str(exc))
                return
            reply = compare(first, second)
            c.token.emit(request_id, reply)
            c.reply_done.emit(request_id, reply)

        threading.Thread(target=work, args=(c.request_id,), name="chat", daemon=True).start()
        c.refresh_state()
        return True

    # ---- files ---------------------------------------------------------------

    def _files(self, text: str) -> bool:
        grant = _GRANT.match(text)
        if grant:
            folder = home_folder(grant.group(1).title())
            self.store.allow(f"read:{folder}", f"Read files in {folder}")
            self.controller.refresh_manager()
            return self._say(text, f"I may now read files in your {grant.group(1)} folder. "
                                   "You can revoke this under Memory and reminders.")
        fresh = self.document is not None and time.monotonic() - self.document_at < FRESH_SECONDS
        if is_file_request(text) or self._analysis_kind(text):
            self.end_once()  # nothing left over from an earlier request
            if not self.access.folders():
                self._ask_for_folder(text)
                return True
            self._file_work(text)
            return True
        if fresh and _ABOUT_DOCUMENT.search(text) and not _HOW_TO.search(text):
            if re.search(r"^\W*(?:open|show) (?:it|the (?:file|document|report))\b", text, re.I):
                return self._say(text, self._open_file(self.document.path))
            self._answer(text, text, self.document)
            return True
        return False

    def _ask_for_folder(self, request: str) -> None:
        documents_folder = home_folder("Documents")
        self.waiting_permission = request
        self.asked_at = time.monotonic()
        self.controller.cards.show(Notice(
            "Permission needed", "May I search your Documents folder?", kind="permission", key="folder",
            details=f"{documents_folder}\nI read file names to find matches, then only the document needed. "
                    "Nothing leaves this laptop. Password and key files are never opened.",
            actions=[
                ("Deny", lambda: self._deny()),
                ("Other folder", lambda: self._choose_folder(request)),
                ("Once", lambda: self._grant(request, documents_folder, always=False)),
                ("Always", lambda: self._grant(request, documents_folder, always=True)),
            ],
        ))
        self.controller._reply_directly(
            request, "May I search your Documents folder? Say allow once, always, or no. "
                     "Or choose another folder on the card.")

    def _deny(self) -> None:
        self.waiting_permission = None
        self.store.log("folder access", "Documents", "denied")
        self.controller.chain.fail()
        self._announce("Understood. I will not look at your files.")

    def _choose_folder(self, request: str) -> None:
        chosen = QFileDialog.getExistingDirectory(None, "Let IGRUS search this folder", str(Path.home()))
        if chosen:
            self._grant(request, Path(chosen), always=False)

    def _grant(self, request: str, folder: Path, always: bool) -> None:
        self.waiting_permission = None
        self.controller.cards.dismiss("folder")
        if always:
            self.store.allow(f"read:{folder}", f"Read files in {folder}")
            self.controller.refresh_manager()
        else:
            self.access.once = {str(folder)}
        self.store.log("folder access", str(folder), "always" if always else "once")
        self._file_work(request)

    @staticmethod
    def _analysis_kind(text: str) -> str:
        if _HOW_TO.search(text):
            return ""
        if analysis.content_term(text) and (_MINE.search(text) or re.search(r"\bfiles?\b", text, re.I)):
            return "content"
        if analysis.wants_duplicates(text):
            return "duplicates"
        return "compare" if analysis.wants_comparison(text) else ""

    def _file_work(self, request: str) -> None:
        kind = self._analysis_kind(request)
        if not kind:
            self._search(request)
            return
        c = self.controller
        c._begin(request)

        def work(request_id: int, cancel: CancelToken) -> None:
            event = threading.Event()
            if kind == "content":
                result = self.registry.run("files.content", {"term": analysis.content_term(request)}, event)
            elif kind == "duplicates":
                result = self.registry.run("files.duplicates", {}, event)
            else:
                result = self._load_pair(request, event)
            if not cancel.cancelled:
                self.analysed.emit(request_id, kind, request, result)

        threading.Thread(target=work, args=(c.request_id, c.cancel), name="chat", daemon=True).start()
        c.refresh_state()

    def _load_pair(self, request: str, event: threading.Event) -> ToolResult:
        """The two best matching documents, read."""
        found = self.registry.run("files.search", {"query": request}, event)
        if not found.ok:
            return found
        matches = found.data[0]
        if len(matches) < 2:
            return ToolResult(False, error="I need two matching documents to compare and found fewer than two.")
        pair = []
        for match in matches[:2]:
            read = self.registry.run("files.read", {"path": match.path}, event)
            if not read.ok:
                return read
            pair.append(read.data)
        return ToolResult(True, data=pair)

    def _on_analysed(self, request_id: int, kind: str, request: str, result: ToolResult) -> None:
        c = self.controller
        if request_id != c.request_id or c.cancel is None:
            return
        self.end_once()  # the reading is finished
        if not result.ok:
            c.reply_failed.emit(request_id, result.error)
            return
        if kind == "compare":
            first, second = result.data
            messages, complete = analysis.comparison_messages(first, second, request)
            self._source_card(first.path, first.note)
            note = "" if complete else "I could only use parts of them. "
            c._on_stopped(request_id)
            self._stream(request, messages, f"Comparing {first.path.name} and {second.path.name}. {note}",
                         f"[compared the files {first.path.name} and {second.path.name}]", show_user=False)
            return
        data, complete = result.data
        partial = "" if complete else " I could not look through everything."
        if kind == "content":
            term = analysis.content_term(request)
            if not data:
                self._finish(request_id, f"I found no file mentioning {term}.{partial}")
                return
            self.shown_files.update(p for p, _ in data)
            lines = "\n".join(f"{p.name}: {line}" for p, line in data)
            c.cards.show(Notice(
                f"Files mentioning “{term}”", "\n".join(p.name for p, _ in data), key="content",
                persistent=True, details=lines,
                actions=[("Open first", lambda: self._announce(self._open_file(data[0][0])))],
            ))
            c.history_stub = f"[listed {len(data)} files mentioning a term]"
            self._finish(request_id, f"I found {len(data)} file{'s' if len(data) > 1 else ''} mentioning {term}: "
                                     f"{', '.join(p.name for p, _ in data[:5])}.{partial}")
            return
        if not data:
            self._finish(request_id, f"I found no identical files.{partial}")
            return
        extra = sum(len(g) - 1 for g in data)
        c.cards.show(Notice(
            "Duplicate files", f"{len(data)} sets, {extra} extra copies", key="duplicates", persistent=True,
            details="\n\n".join("\n".join(str(p) for p in group) for group in data[:10]),
        ))
        c.history_stub = "[listed duplicate files]"
        self._finish(request_id, f"I found {len(data)} sets of identical files, {extra} extra copies. "
                                 f"They are listed on the card. I have not deleted anything.{partial}")

    def _search(self, question: str) -> None:
        c = self.controller
        c._begin(question)

        def work(request_id: int, cancel: CancelToken) -> None:
            event = threading.Event()
            result = self.registry.run("files.search", {"query": question}, event)
            if not cancel.cancelled:
                self.searched.emit(request_id, question, result)

        threading.Thread(target=work, args=(c.request_id, c.cancel), name="chat", daemon=True).start()
        c.refresh_state()

    def _finish(self, request_id: int, reply: str) -> None:
        c = self.controller
        c.token.emit(request_id, reply)
        c.reply_done.emit(request_id, reply)

    def _on_searched(self, request_id: int, question: str, result: ToolResult) -> None:
        c = self.controller
        if request_id != c.request_id or c.cancel is None:
            return
        if not result.ok:
            self.end_once()
            c.reply_failed.emit(request_id, result.error)
            return
        matches, complete = result.data
        if not matches:
            where = ", ".join(f.name for f in self.access.folders())
            extra = "" if complete else " I could not look through everything in the time allowed."
            self.end_once()
            self._finish(request_id, f"I found no matching document in {where}.{extra}")
            return
        wants_latest = bool(re.search(r"\b(latest|newest|recent|last)\b", question, re.I))
        if documents.is_ambiguous(matches, wants_latest):
            shown = matches[:4]
            self.choices = (question, shown)
            self.asked_at = time.monotonic()
            listed = "\n".join(f"{i}. {m.path.name}  ({m.modified:%d %b %Y})" for i, m in enumerate(shown, 1))
            c.cards.show(Notice(
                "Which file?", listed, kind="permission", key="choose-file",
                details="\n".join(str(m.path) for m in shown),
                actions=[(str(i), lambda m=m: self._read_chosen(question, m.path)) for i, m in enumerate(shown, 1)],
            ))
            self._finish(request_id, f"I found {len(shown)} likely files. Which one: say first, second, and so on.\n"
                                     + listed)
            return
        c._on_stopped(request_id)  # end the search turn quietly; reading starts a new one
        self._read(None, question, matches[0].path)

    def _read_chosen(self, question: str, path: Path) -> None:
        self.choices = None
        self._read(None, question, path)

    def _read(self, spoken_choice: str | None, question: str, path: Path) -> None:
        if re.match(r"\W*(?:please )?(?:can you )?(?:find|where)\b", question, re.I) and not re.search(
                r"\b(summari|explain|problem|what|read|point|list)", question, re.I):
            self._source_card(path, "")
            reply = f"I found {path.name}. Say what you would like to know about it, or open it from the card."
            self.document = None
            self.end_once()
            self._announce(reply)
            return
        result = self.registry.run("files.read", {"path": path})
        self.end_once()
        if not result.ok:
            self.controller.chain.miss()
            self._announce(result.error)
            return
        self.document, self.document_at = result.data, time.monotonic()
        self._source_card(path, self.document.note)
        self._answer(spoken_choice or question, question, self.document, show_user=bool(spoken_choice))

    def _answer(self, text: str, question: str, document: documents.Document, show_user: bool = True) -> None:
        """Stream the model's answer, grounded in one document."""
        excerpts, complete = documents.relevant(document.text, question)
        self.document_at = time.monotonic()
        messages = documents.answer_messages(
            document, excerpts, complete, question, self.controller.conversation.memory_note())
        opening = f"From {document.path.name}. "
        if document.note or not complete:
            opening += "I could only use part of it. "
        self._stream(text, messages, opening, f"[answered from the file {document.path.name}]", show_user)

    def _stream(self, text: str, messages: list[dict], opening: str, stub: str, show_user: bool) -> None:
        """Stream a model reply about private files; only `stub` is saved to history."""
        c = self.controller
        c.stop()
        c.request_id += 1
        c.cancel = CancelToken()
        c.pending_text, c.pending_sources, c.reply_so_far = text, False, ""
        c.sentences = SentenceBuffer()
        c.history_stub = stub
        if show_user:
            c.panel.add_message("user", text)
        c.panel.begin_reply()
        c.panel.set_busy(True)

        def work(request_id: int, cancel: CancelToken) -> None:
            try:
                c.token.emit(request_id, opening)
                reply = c.client.chat_stream(
                    c.settings.model, messages, lambda piece: c.token.emit(request_id, piece), cancel,
                    options={"num_ctx": c.settings.context_tokens, "num_predict": c.settings.max_reply_tokens,
                             "temperature": 0.2, **({"num_gpu": 0} if c.gpu_broken else {})},
                    keep_alive=c.settings.keep_alive,
                )
                c.reply_done.emit(request_id, opening + reply)
            except Cancelled:
                c.reply_stopped.emit(request_id)
            except AIError as exc:
                c.reply_failed.emit(request_id, str(exc))

        threading.Thread(target=work, args=(c.request_id, c.cancel), name="chat", daemon=True).start()
        c.refresh_state()

    def _source_card(self, path: Path, note: str) -> None:
        self.shown_files.add(path)
        self.controller.cards.show(Notice(
            "Source document", path.name, kind="info", key="source", persistent=True,
            details=f"{path}\n{note}".strip(),
            actions=[("Open", lambda: self._announce(self._open_file(path)))],
        ))

    def _open_file(self, path: Path) -> str:
        target = path if path.suffix.lower() in SAFE_TO_OPEN else path.parent
        try:
            if path not in self.shown_files:
                self.access.check(path)
            self.opener(str(target))
        except Exception as exc:
            return f"I could not open it: {exc}"
        self.store.log("open file", path.name, "requested")
        if target is path:
            return f"Opening {path.name}."
        return f"I opened the folder instead, because opening a {path.suffix} file could run it."

    # ---- project workspace ---------------------------------------------------

    def _workspace(self, text: str) -> bool:
        found = workspace.detect(text)
        if found is None:
            return False
        name, kind = found
        if not name:
            self.waiting_name = kind
            self.asked_at = time.monotonic()
            return self._say(text, "What shall I call the project?")
        return self._propose(text, name, kind)

    def _propose(self, text: str, name: str, kind: str) -> bool:
        try:
            plan = workspace.propose(self.workspace_base, name, kind)
        except Exception as exc:
            self.controller.chain.fail()
            return self._say(text, str(exc))
        self.waiting_approval = plan
        self.asked_at = time.monotonic()
        self.controller.cards.show(Notice(
            "Create this workspace?", f"{plan.kind.title()} project “{name}”", kind="permission", key="workspace",
            details=plan.outline(),
            actions=[("Cancel", lambda: self._cancel_workspace()), ("Create", lambda: self._create(None, plan))],
        ))
        return self._say(text, f"Plan: a {kind} project called {name} with {len(plan.folders)} folders and "
                               f"{len(plan.files)} files, in {self.workspace_base.name} inside Documents. "
                               "Say create, or cancel.")

    def _cancel_workspace(self) -> None:
        self.waiting_approval = None
        self.controller.chain.fail()
        self._announce("Cancelled. Nothing was created.")

    def _create(self, text: str | None, plan: workspace.Workspace) -> None:
        self.waiting_approval = None
        self.controller.cards.dismiss("workspace")
        if text:
            self.controller.panel.add_message("user", text)
        result = self.registry.run("workspace.create", {"plan": plan})
        self.store.log("create workspace", str(plan.root), "created" if result.ok else result.error[:120])
        if not result.ok:
            self.controller.chain.fail()
            self.controller.cards.show(Notice("Workspace not completed", result.error, kind="error", key="workspace-done"))
            self._announce(result.error)
            return
        self.controller.cards.show(Notice(
            "Workspace created", str(plan.root), kind="success", key="workspace-done", persistent=True,
            details="\n".join(result.data),
            actions=[("Open folder", lambda: self.opener(str(plan.root)))],
        ))
        self._announce(f"Done. I created {plan.root.name} with {len(result.data)} items and checked they exist.")


def compare(first: market.Report, second: market.Report) -> str:
    rows = []
    for key, label in (("day", "today"), ("month", "over a month"), ("year", "over a year")):
        a, b = first.stats.get(key), second.stats.get(key)
        if a is not None and b is not None:
            rows.append(f"{label}, {a:+.1f} against {b:+.1f} percent")
    swing = ""
    if first.stats.get("volatility") and second.stats.get("volatility"):
        swing = (f" Yearly volatility is {first.stats['volatility']:.0f} against "
                 f"{second.stats['volatility']:.0f} percent.")
    return (f"{first.series.name} compared with {second.series.name}: {'; '.join(rows) or 'no shared data'}."
            f"{swing} This describes the past, not what will happen.")
