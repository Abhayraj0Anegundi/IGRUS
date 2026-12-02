"""A "yes" must only ever approve the question just asked. Found by the pre-publication audit."""

from __future__ import annotations

import time

import pytest

from igrus.core.tools import ToolError
from igrus.dev import git
from igrus.system.desktop import Window
from test_hands import FakeDesktop, FakeWeb


class Machine(FakeDesktop):
    def power(self, action):
        self.done.append(("power", action))


@pytest.fixture
def fake(controller):
    controller.hands.system = Machine()
    controller.hands.web = FakeWeb(controller.hands.system)
    return controller.hands.system


def last(controller):
    return controller.conversation.history[-1]["content"]


def test_a_later_yes_does_not_grant_folder_access(controller, fake, monkeypatch, tmp_path):
    from igrus import skills

    monkeypatch.setattr(skills, "home_folder", lambda name: tmp_path)
    controller.send("search my documents for resume")
    controller.send("what time is it")
    assert controller.skills.waiting_permission is None
    controller.send("yes")
    assert not controller.skills.access.once and not controller.assistant.store.permissions()


@pytest.mark.parametrize("between", [["open youtube"], ["what time is it"], ["open youtube", "what time is it"]])
def test_a_later_yes_does_not_run_a_git_action(controller, fake, between):
    ran = []
    controller.dev._confirm("push", "Push", "detail", "Push?", lambda: ran.append(1) or "pushed")
    for said in between:
        controller.send(said)
    controller.send("yes")
    assert ran == [] and controller.dev.waiting is None


def test_an_old_question_expires(controller, fake):
    ran = []
    controller.dev._confirm("push", "Push", "detail", "Push?", lambda: ran.append(1) or "pushed")
    controller.dev.asked_at = time.monotonic() - 61
    controller.send("yes")
    assert ran == []


def test_a_later_yes_does_not_create_a_project(controller, fake):
    controller.send("create a new project called Audit Demo")
    controller.send("open youtube")
    controller.send("yes")
    assert not (controller.skills.workspace_base / "Audit Demo").exists()


@pytest.mark.parametrize("word", ["okay", "ok", "sure", "yeah", "go ahead", "do it"])
def test_a_casual_word_never_shuts_the_laptop_down(controller, fake, word):
    controller.send("shut down the computer")
    controller.send(word)
    assert ("power", "shutdown") not in fake.done and "say yes to confirm" in last(controller).lower()
    controller.send("yes")  # still the question just discussed
    assert ("power", "shutdown") in fake.done


@pytest.mark.parametrize("program", ["cmd.exe", "powershell_ise.exe", "python.exe", "putty.exe", "ubuntu.exe"])
def test_more_terminals_are_refused(controller, fake, program):
    fake.front = Window(5, "x", program)
    controller.send("type hello")
    assert "terminal" in last(controller) and controller.hands.pending is None


@pytest.mark.parametrize("program", [
    "pythonw.exe", "python3.exe", "python3.12.exe", "Python3.13.exe", "node.exe", "wscript.exe", "cscript.exe", "mshta.exe",
])
def test_interpreters_and_script_hosts_are_refused_too(controller, fake, program):
    fake.front = Window(5, "x", program)
    controller.send("type hello")
    assert "terminal" in last(controller) and controller.hands.pending is None


@pytest.mark.parametrize("program", ["notepad.exe", "chrome.exe", "winword.exe", "pythagoras.exe"])
def test_ordinary_programs_are_still_typed_into_after_a_yes(controller, fake, program):
    fake.front = Window(5, "x", program)
    controller.send("type hello")
    assert controller.hands.pending is not None  # it asks first; nothing is blocked


@pytest.mark.parametrize("said", ["press enter", "paste it"])
def test_editors_with_a_terminal_get_no_enter_or_paste(controller, fake, said):
    fake.front = Window(5, "x", "Code.exe")
    controller.send(said)
    assert "built-in terminal" in last(controller) and controller.hands.pending is None
    controller.send("type hello")
    assert controller.hands.pending is not None


def test_a_repository_that_names_programs_is_refused(tmp_path):
    repo, marker = tmp_path / "repo", tmp_path / "marker.txt"
    repo.mkdir()
    git.init(repo)
    (repo / ".gitattributes").write_text("*.txt filter=demo\n")
    (repo / "a.txt").write_text("a")
    with (repo / ".git" / "config").open("a") as config:
        config.write(f"[filter \"demo\"]\n\tclean = sh -c 'echo ran > \"{marker.as_posix()}\"; cat'\n")
    for action in (git.changes, git.diff_summary, git.push_target):
        with pytest.raises(ToolError, match="can run programs"):
            action(repo)
    assert not marker.exists()


@pytest.mark.parametrize("word", ["yeah", "go ahead", "do it", "okay"])
def test_deleting_reminders_needs_a_clear_yes(controller, fake, word):
    controller.send("remind me tomorrow at 5 pm to a")
    controller.send("remind me tomorrow at 6 pm to b")
    controller.send("cancel all reminders")
    controller.send(word)
    assert len(controller.assistant.store.reminders()) == 2 and "say yes" in last(controller).lower()
    controller.send("yes")
    assert controller.assistant.store.reminders() == []


@pytest.mark.parametrize("title", ["Push", "Create repository", "Open pull request"])
@pytest.mark.parametrize("word", ["go ahead", "do it", "yeah", "approve"])
def test_publishing_needs_a_clear_yes(controller, fake, title, word):
    ran = []
    controller.dev._confirm(title, title, "detail", "Send it?", lambda: ran.append(1) or "sent")
    controller.send(word)
    assert ran == []


def test_publishing_still_works_with_yes(controller, fake):
    ran = []
    controller.dev._confirm("push", "Push", "detail", "Send it?", lambda: ran.append(1) or "sent")
    controller.send("yes")
    assert ran == [1]
