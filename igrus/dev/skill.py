"""Spoken and typed commands for the current project: understanding, review, Git and GitHub.

Reading needs the folder to be allowed. Every change is shown first and runs only after "yes".
"""

from __future__ import annotations

import time
import logging
import re
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFileDialog

from ..core import confirm
from ..core.tools import Tool, ToolResult
from ..ui.cards import Notice
from . import git, project

log = logging.getLogger(__name__)

_LEAD = r"^\W*(?:(?:hey|ok|okay|so|please|now|igrus|can you|could you|will you)[, ]+)*"
_USE = re.compile(_LEAD + r"(?:(?:use|select|choose|open up|switch to) (?:a |my |the )?(?:project|code) folder|"
                  r"(?:choose|select|change) (?:my |the )?project)[ .?!]*$", re.I)
_USE_THIS = re.compile(_LEAD + r"(?:use|select) (?:the )?igrus (?:project|code)[ .?!]*$", re.I)
_ANALYSE = re.compile(_LEAD + r"(?:analy[sz]e|inspect|check|review) (?:my|this|the) (?:project|code ?base|repository)"
                      r"(?: for (?:bugs|problems|errors))?[ .?!]*$|" + _LEAD +
                      r"(?:find|any) (?:bugs|problems) in (?:my|this|the) (?:project|code)[ .?!]*$", re.I)
_EXPLAIN = re.compile(_LEAD + r"(?:explain|describe) (?:my|this|the) (?:project(?:'s)?|code ?base|repository)"
                      r"(?: architecture| structure)?[ .?!]*$", re.I)
_REVIEW = re.compile(_LEAD + r"(?:review|explain|debug) (?:the )?(?:file |code in )?([\w .-]+?\.(?:py|js|ts|java|c|"
                     r"cpp|cs|go|rs|html|css|sql|ino|ps1))(?: file)?(?: for bugs)?[ .?!]*$", re.I)
_STATUS = re.compile(_LEAD + r"(?:show |what(?:'s| is) )?(?:the |my )?(?:git status|uncommitted changes|what have i changed)"
                     r"[ .?!]*$", re.I)
_LOG = re.compile(_LEAD + r"(?:show|list)(?: me)?(?: the| my)? (?:recent |last )?commits[ .?!]*$", re.I)
_BRANCHES = re.compile(_LEAD + r"(?:show|list)(?: me)?(?: the| my)? branches[ .?!]*$", re.I)
_BRANCH = re.compile(_LEAD + r"(?:create|make) (?:a )?(?:new )?branch (?:called |named )?([\w./-]+)[ .?!]*$", re.I)
_INIT = re.compile(_LEAD + r"(?:initiali[sz]e|init) (?:a )?git(?: repository)?[ .?!]*$", re.I)
_COMMIT = re.compile(_LEAD + r"commit (?:my |these |the |all )?(?:changes|files|work)?"
                     r"(?:,? (?:with (?:the )?message|saying)[: ]+(.+?))?[ .?!]*$", re.I)
_PUSH = re.compile(_LEAD + r"push (?:this|it|my changes|my commits|the changes)?(?: to github)?[ .?!]*$", re.I)
_PULL = re.compile(_LEAD + r"pull (?:the )?(?:latest|updates|changes)(?: from github)?[ .?!]*$", re.I)
_REPOS = re.compile(_LEAD + r"(?:show|list)(?: me)? my (?:github )?repositories[ .?!]*$", re.I)
_ISSUES = re.compile(_LEAD + r"(?:show|list)(?: me)?(?: the| my)?(?: open)? (?:github )?issues[ .?!]*$", re.I)
_PRS = re.compile(_LEAD + r"(?:show|list)(?: me)?(?: the| my)?(?: open)? pull requests[ .?!]*$", re.I)
_NEW_REPO = re.compile(_LEAD + r"create (?:a )?(?:private )?github repository (?:called |named )?([\w.-]+)[ .?!]*$", re.I)
_NEW_PR = re.compile(_LEAD + r"(?:create|open) (?:a )?pull request (?:titled|called) (.+?)[ .?!]*$", re.I)
_PROJECT_NOTE = re.compile(_LEAD + r"(?:remember|note) (?:for|about) this project(?: that)?[:, ]+(.+)", re.I)
_PROJECT_RECALL = re.compile(_LEAD + r"what do you (?:remember|know) about this project[ .?!]*$", re.I)
_YES = re.compile(r"^\W*(?:yes|confirm|go ahead|do it|approve)[ .!]*$", re.I)
# Actions that send something off this computer.
PUBLISHES = ("Push", "Create repository", "Open pull request")
_NO = re.compile(r"^\W*(?:no|cancel|stop|don'?t|never ?mind)[ .!]*$", re.I)


class DevSkill(QObject):
    finished = Signal(int, object, object)  # request id, handler, ToolResult

    def __init__(self, controller, store, choose_folder: Callable[[], str] | None = None) -> None:
        super().__init__()
        self.controller = controller
        self.store = store
        self.choose_folder = choose_folder or (
            lambda: QFileDialog.getExistingDirectory(None, "Choose a project folder for IGRUS", str(Path.home())))
        self.waiting: tuple[str, Callable[[], str]] | None = None  # (what, action) awaiting "yes"
        self.pending_request: str | None = None
        self.asked_at = 0.0
        self.finished.connect(self._on_finished)
        controller.registry.register(Tool(
            "project.analyse", "Read an allowed project folder", {"root": Path},
            lambda root, cancel: project.analyse(controller.skills.access, root, cancel), "folder", 60))

    # ---- project folder -----------------------------------------------------

    @property
    def root(self) -> Path | None:
        value = self.controller.settings.project_folder
        return Path(value) if value and Path(value).is_dir() else None

    def set_root(self, path: Path) -> None:
        self.controller.settings.project_folder = str(path)
        self.controller._save_settings()
        self.store.allow(f"read:{path}", f"Read files in {path}")
        self.store.log("project folder", str(path), "chosen")
        self.controller.refresh_manager()

    def pick(self, then: str | None = None) -> None:
        """The folder dialog is itself the permission: the user chooses."""
        chosen = self.choose_folder()
        self.controller.cards.dismiss("project")
        if not chosen:
            self._announce("No folder chosen.")
            return
        self.set_root(Path(chosen))
        self._announce(f"I will work with {Path(chosen).name}.")
        if then:
            self.controller.send(then)

    def _need_project(self, text: str) -> Path | None:
        root = self.root
        if root is not None and self.controller.skills.access.folders() and any(
                root.resolve() == f or f in root.resolve().parents for f in self.controller.skills.access.folders()):
            return root
        self.controller.cards.show(Notice(
            "Which project?", "Choose the project folder I should work with.", kind="permission", key="project",
            details="Choosing a folder lets IGRUS read it. Revoke this under Memory and reminders.",
            actions=[("Choose folder", lambda: self.pick(text))],
        ))
        self.controller._reply_directly(text, "Choose your project folder on the card, then I will carry on.")
        return None

    def _say(self, text: str, reply: str) -> bool:
        self.controller._reply_directly(text, reply)
        return True

    def _announce(self, reply: str) -> None:
        self.controller.panel.add_message("assistant", reply)
        self.controller._say(reply)

    def forget_context(self) -> None:
        self.waiting = None

    def answer(self, text: str) -> bool:
        """The reply to a pending Git question. Anything else, or a late reply, closes it."""
        if self.waiting is None:
            return False
        if not confirm.expired(self.asked_at):
            if (confirm.CLEAR_YES if self.waiting[0] in PUBLISHES else _YES).match(text):
                self.controller.panel.add_message("user", text)
                self._carry_out()
                return True
            if _NO.match(text):
                self.controller.panel.add_message("user", text)
                self._cancel()
                return True
        self.waiting = None
        self.controller.cards.dismiss("git")
        return False

    @staticmethod
    def claims(text: str) -> bool:
        """Sentences that general memory would otherwise take."""
        return bool(_PROJECT_NOTE.match(text) or _PROJECT_RECALL.match(text))

    # ---- confirmation -------------------------------------------------------

    def _confirm(self, text: str, title: str, detail: str, spoken: str, action: Callable[[], str]) -> bool:
        self.waiting = (title, action)
        self.asked_at = time.monotonic()
        self.controller.cards.show(Notice(
            title, spoken, kind="permission", key="git", details=detail,
            actions=[("Cancel", self._cancel), ("Confirm", self._carry_out)],
        ))
        return self._say(text, f"{spoken} Say yes to confirm, or cancel.")

    def _cancel(self) -> None:
        self.waiting = None
        self.controller.cards.dismiss("git")
        self.controller.chain.fail()
        self._announce("Cancelled. Nothing was changed.")

    def _carry_out(self) -> None:
        if self.waiting is None:
            return
        (title, action), self.waiting = self.waiting, None
        self.controller.cards.dismiss("git")
        root = str(self.root)

        def work() -> tuple[str, str]:
            try:
                return action(), "done"
            except Exception as exc:  # report what git or GitHub said; never claim success
                return str(exc), "failed"

        def done(result: tuple[str, str]) -> None:
            reply, outcome = result
            if outcome != "done":
                self.controller.chain.fail()
                self.controller.cards.show(Notice(f"{title} failed", reply, kind="error", key="git"))
            self.store.log(title.lower(), root, outcome)
            self._announce(reply)

        self.controller.jobs.start(work, done, lambda message: done((message, "failed")), timeout=90)

    # ---- commands -----------------------------------------------------------

    def handle(self, text: str) -> bool:
        if self.answer(text):
            return True
        if _USE_THIS.match(text):
            self.set_root(Path(__file__).resolve().parents[2])
            return self._say(text, "I will work with the IGRUS project.")
        if _USE.match(text):
            self.controller._reply_directly(text, "Choose the folder.")
            self.pick()
            return True
        if _REPOS.match(text):
            return self._background(text, lambda: git.repositories(), self._show_repositories)
        for pattern, method in (
            (_PROJECT_NOTE, self._note), (_PROJECT_RECALL, self._recall), (_ANALYSE, self._analyse),
            (_EXPLAIN, self._explain), (_REVIEW, self._review), (_STATUS, self._status), (_LOG, self._log),
            (_BRANCHES, self._branches), (_BRANCH, self._new_branch), (_INIT, self._init), (_COMMIT, self._commit),
            (_PUSH, self._push), (_PULL, self._pull), (_ISSUES, self._issues), (_PRS, self._prs),
            (_NEW_REPO, self._new_repo), (_NEW_PR, self._new_pr),
        ):
            match = pattern.match(text)
            if match:
                root = self._need_project(text)
                if root is None:
                    return True
                try:
                    return method(text, root, match)
                except Exception as exc:
                    log.info("Developer command failed: %s", type(exc).__name__)
                    self.controller.chain.fail()
                    return self._say(text, str(exc))
        return False

    def _note(self, text, root, match) -> bool:
        item = match.group(1).strip(" .!")
        from ..redact import redact

        if redact(item) != item:
            return self._say(text, "I will not store passwords or keys.")
        self.store.remember(item[:300], project=str(root))
        return self._say(text, f"Noted for {root.name}.")

    def _recall(self, text, root, match) -> bool:
        notes = [t for _, t in self.store.memories(project=str(root))]
        return self._say(text, f"About {root.name}: " + "; ".join(notes[:8]) + "." if notes
                         else f"I have no notes about {root.name}.")

    def _background(self, text: str, work: Callable, handler: Callable) -> bool:
        c = self.controller
        c._begin(text)

        def run(request_id: int) -> None:
            try:
                result = ToolResult(True, data=work())
            except Exception as exc:
                result = ToolResult(False, error=str(exc))
            self.finished.emit(request_id, handler, result)

        threading.Thread(target=run, args=(c.request_id,), name="chat", daemon=True).start()
        c.refresh_state()
        return True

    def _on_finished(self, request_id: int, handler: Callable, result: ToolResult) -> None:
        c = self.controller
        if request_id != c.request_id or c.cancel is None:
            return
        if not result.ok:
            c.reply_failed.emit(request_id, result.error)
            return
        handler(request_id, result.data)

    def _finish(self, request_id: int, reply: str) -> None:
        self.controller.token.emit(request_id, reply)
        self.controller.reply_done.emit(request_id, reply)

    def _load(self, root: Path):
        result = self.controller.registry.run("project.analyse", {"root": root})
        if not result.ok:
            raise RuntimeError(result.error)
        return result.data

    def _analyse(self, text, root, match) -> bool:
        def show(request_id: int, analysis: project.Analysis) -> None:
            problems = analysis.problems
            self.controller.cards.show(Notice(
                f"Project: {analysis.root.name}", f"{len(problems)} things to look at", key="analysis",
                persistent=True, details="\n".join(problems[:25]) or "Nothing found by these checks.",
            ))
            first = " ".join(p.rstrip(".") + "." for p in problems[:4])
            limit = "" if analysis.complete else " I could not read every file."
            self.controller.history_stub = f"[analysed the project {analysis.root.name}]"
            count = f"{len(problems)} thing{'' if len(problems) == 1 else 's'}"
            self._finish(request_id, f"{analysis.headline()} I found {count} to look at. {first} "
                                     f"These checks read the code without running it, so they miss logic errors.{limit}")

        return self._background(text, lambda: self._load(root), show)

    def _stream(self, request_id: int, text: str, messages: list[dict], opening: str, stub: str) -> None:
        self.controller._on_stopped(request_id)
        self.controller.skills._stream(text, messages, opening, stub, show_user=False)

    def _explain(self, text, root, match) -> bool:
        def show(request_id: int, analysis: project.Analysis) -> None:
            self._stream(request_id, text, project.explanation_messages(analysis, text), "",
                         f"[explained the project {analysis.root.name}]")

        return self._background(text, lambda: self._load(root), show)

    def _review(self, text, root, match) -> bool:
        wanted = match.group(1)

        def work():
            analysis = self._load(root)
            path = project.find_file(analysis, wanted)
            if path is None:
                raise RuntimeError(f"There is no file called {wanted} in {root.name}.")
            return (path, *project.review_messages(analysis, path, text))

        def show(request_id: int, data) -> None:
            path, messages, complete = data
            opening = f"Reviewing {path.name}. " + ("" if complete else "Only the first part fits. ")
            self._stream(request_id, text, messages, opening, f"[reviewed {path.name}]")

        return self._background(text, work, show)

    # ---- git ----------------------------------------------------------------

    def _status(self, text, root, match) -> bool:
        def work():
            return git.changes(root), git.branch(root), git.diff_summary(root)

        def show(result) -> None:
            found, branch, summary = result
            if not found:
                self._say(text, f"Branch {branch}. Everything is committed.")
                return
            listed = "\n".join(f"{status}  {path}" for status, path in found[:40])
            self.controller.cards.show(Notice(
                "Uncommitted changes", f"{len(found)} files on {branch}", key="git-status", persistent=True,
                details=listed + ("\n\n" + summary if summary else "")))
            self._say(text, f"{len(found)} files are changed on branch {branch}: "
                            f"{', '.join(path for _, path in found[:4])}. The card lists them.")

        self.controller.background(text, work, show)
        return True

    def _log(self, text, root, match) -> bool:
        def show(commits) -> None:
            if not commits:
                self._say(text, "There are no commits yet.")
                return
            self.controller.cards.show(Notice(
                "Recent commits", commits[0][2], key="git-log", persistent=True,
                details="\n".join(f"{h}  {d}  {s}" for h, d, s in commits)))
            self._say(text, "Latest commits: " + "; ".join(f"{s}, on {d}" for _, d, s in commits[:3]) + ".")

        self.controller.background(text, lambda: git.log(root), show)
        return True

    def _branches(self, text, root, match) -> bool:
        return self._say(text, f"You are on {git.branch(root)}. Branches: {', '.join(git.branches(root)) or 'none yet'}.")

    def _new_branch(self, text, root, match) -> bool:
        name = match.group(1).rstrip(".")
        return self._confirm(text, "Create branch", str(root), f"Create the branch {name} in {root.name}?",
                             lambda: git.create_branch(root, name))

    def _init(self, text, root, match) -> bool:
        return self._confirm(text, "Initialise Git", str(root), f"Make {root.name} a Git repository?",
                             lambda: git.init(root))

    def _commit(self, text, root, match) -> bool:
        def show(found) -> None:
            if not found:
                self._say(text, "There is nothing to commit.")
                self.controller.chain.fail()
                return
            paths = [p for _, p in found]
            blocked = git.secrets_among(paths)
            if blocked:
                self.controller.chain.fail()
                self._say(text, f"I will not commit {', '.join(blocked[:3])}: it looks like a password or key "
                                "file. Add it to .gitignore first.")
                return
            message = (match.group(1) or "").strip(" .\"'") or f"Update {', '.join(Path(p).name for p in paths[:3])}"
            detail = f"Message: {message}\n" + "\n".join(f"{s}  {p}" for s, p in found[:40])
            self._confirm(text, "Commit", detail,
                          f"Commit {len(found)} files in {root.name} with the message: {message}?",
                          lambda: git.commit(root, message, paths))

        self.controller.background(text, lambda: git.changes(root), show)
        return True

    def _push(self, text, root, match) -> bool:
        def show(target) -> None:
            address, name, outgoing = target
            if not outgoing:
                self.controller.chain.fail()
                self._say(text, "There is nothing new to push.")
                return
            detail = f"To: {address}\nBranch: {name}\n" + "\n".join(outgoing[:20])
            self._confirm(text, "Push", detail,
                          f"Upload {len(outgoing)} commits on {name} to {address}?", lambda: git.push(root))

        self.controller.background(text, lambda: git.push_target(root), show)
        return True

    def _pull(self, text, root, match) -> bool:
        return self._confirm(text, "Pull", str(root), f"Download the latest changes into {root.name}?",
                             lambda: git.pull(root))

    # ---- github -------------------------------------------------------------

    def _list_card(self, request_id: int, title: str, rows: list[tuple[str, str]], empty: str) -> None:
        if not rows:
            self._finish(request_id, empty)
            return
        first_link = next((link for _, link in rows if link.startswith("https://github.com/")), "")
        self.controller.cards.show(Notice(
            title, "\n".join(label for label, _ in rows[:5]), key="github", persistent=True,
            details="\n".join(f"{label}\n{link}" for label, link in rows[:15]),
            actions=[("Open first", lambda: self.controller._open_link(first_link))] if first_link else [],
        ))
        self.controller.history_stub = f"[listed {title.lower()}]"
        self._finish(request_id, f"{len(rows)} found. {'; '.join(label for label, _ in rows[:4])}.")

    def _show_repositories(self, request_id: int, data: list[dict]) -> None:
        self._list_card(request_id, "Your repositories", [
            (f"{r.get('name')} ({str(r.get('visibility', '')).lower()})", str(r.get("url", ""))) for r in data
        ], "I found no repositories.")

    def _issues(self, text, root, match) -> bool:
        return self._background(text, lambda: git.issues(root), lambda rid, data: self._list_card(
            rid, "Open issues", [(f"#{i.get('number')} {i.get('title')}", str(i.get("url", ""))) for i in data],
            "There are no open issues."))

    def _prs(self, text, root, match) -> bool:
        return self._background(text, lambda: git.pull_requests(root), lambda rid, data: self._list_card(
            rid, "Pull requests", [(f"#{i.get('number')} {i.get('title')}", str(i.get("url", ""))) for i in data],
            "There are no open pull requests."))

    def _new_repo(self, text, root, match) -> bool:
        name = match.group(1).rstrip(".")
        return self._confirm(text, "Create repository", str(root),
                             f"Create a private GitHub repository called {name} for {root.name}? Nothing is uploaded yet.",
                             lambda: git.create_repository(root, name))

    def _new_pr(self, text, root, match) -> bool:
        title = match.group(1).strip(" .\"'")
        return self._confirm(text, "Open pull request", str(root), f"Open a pull request titled {title}?",
                             lambda: git.create_pull_request(root, title))
