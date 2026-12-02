"""Watching programs, quiet hours, the task list and wake sensitivity."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from igrus.system import watch
from igrus.voice import listen_worker as lw


@pytest.mark.parametrize("text,name", [
    ("watch chrome", "chrome"), ("Tell me when VS Code closes.", "vs code"),
    ("keep an eye on notepad", "notepad"), ("notify me if Spotify crashes", "spotify"),
    ("tell me when the match starts", None), ("watch a very long film with me tonight", None),
])
def test_watch_requests(text, name):
    assert watch.watch_request(text) == name


def test_watcher_reports_a_closed_program_once():
    state = {"chrome": {1, 2}}
    watcher = watch.Watcher(lambda name: state.get(name, set()))
    assert watcher.add("chrome") and not watcher.add("missing")
    assert watcher.check() == []
    state["chrome"] = set()
    assert watcher.check() == ["chrome"] and watcher.check() == []


def test_process_names_are_matched():
    processes = lambda attrs: [SimpleNamespace(pid=7, info={"name": "Code.exe"})]
    assert watch.running("vs code", processes) == {7} and watch.running("chrome", processes) == set()


@pytest.mark.parametrize("text,result", [
    ("quiet hours from 10 pm to 7 am", ("22:00", "07:00")), ("set quiet hours 10 to 7", ("22:00", "07:00")),
    ("quiet hours from 13:00 to 14:30", ("13:00", "14:30")), ("turn off quiet hours", "off"),
    ("what are quiet hours", None),
])
def test_quiet_requests(text, result):
    assert watch.quiet_request(text) == result


def test_quiet_hours_across_midnight():
    at = lambda h: datetime(2026, 11, 29, h, 30)
    assert watch.is_quiet("22:00", "07:00", at(23)) and watch.is_quiet("22:00", "07:00", at(3))
    assert not watch.is_quiet("22:00", "07:00", at(12)) and not watch.is_quiet("", "", at(3))


def test_reminders_are_silent_but_shown_in_quiet_hours(controller):
    now = datetime.now()
    controller.settings.quiet_start = (now - timedelta(hours=1)).strftime("%H:%M")
    controller.settings.quiet_end = (now + timedelta(hours=1)).strftime("%H:%M")
    controller.assistant.store.add_reminder("stretch", now - timedelta(seconds=1))
    controller.assistant.check_reminders()
    assert controller.cards.get("reminder-1") is not None and controller.speech.said == []


def test_watch_and_task_list_in_the_app(controller):
    state = {"notepad": {1}}
    controller.watcher = watch.Watcher(lambda name: state.get(name, set()))
    controller.send("watch notepad")
    controller.send("show my active tasks")
    assert "watching notepad" in controller.speech.said[-1]
    state.clear()
    controller.check_watched()
    assert controller.cards.get("watch-notepad") is not None
    controller.send("what are you working on?")
    assert "Nothing is running" in controller.speech.said[-1]


@pytest.mark.parametrize("strict,woke", [(True, False), (False, True)])
def test_sensitivity_controls_the_second_check(strict, woke):
    recogniser = SimpleNamespace(transcribe_wake=lambda a: "Rise, IGRUS.", transcribe_plain=lambda a: "yes it is")
    quiet, loud = np.zeros(1600, np.float32), np.full(1600, 0.2, np.float32)
    wake = lw.PhraseWake(lambda block, speaking: block[0] > 0.1, recogniser, strict=strict)
    assert any([wake.feed(b) for b in [quiet] * 5 + [loud] * 10 + [quiet] * 10]) is woke


def test_okay_after_starting_a_watch_does_not_reach_the_model(controller, fake_ollama):
    controller.watcher.find = lambda name: {1}
    controller.send("tell me when chrome closes")
    before = len(fake_ollama.requests)
    controller.send("Okay")
    assert len(fake_ollama.requests) == before
    assert controller.conversation.history[-1]["content"] == "Alright."


def test_the_model_is_told_what_is_being_watched(controller, wait_for, fake_ollama):
    controller.watcher.find = lambda name: {1}
    controller.send("tell me when chrome closes")
    controller.send("why can you not do that")
    wait_for(lambda: controller.cancel is None and fake_ollama.requests)
    system = fake_ollama.requests[-1]["messages"][0]["content"]
    assert "watching these programs right now" in system and "chrome" in system
