"""Everyday requests that used to reach the chat model, which cannot do any of them."""

from __future__ import annotations

from datetime import datetime

import pytest

from test_hands import FakeDesktop, FakeWeb


class Everyday(FakeDesktop):
    def show(self, window, how):
        self.done.append(("show", how))

    def set_volume(self, percent):
        self.done.append(("volume", percent))

    def lock(self):
        self.done.append(("lock",))

    def power(self, action):
        self.done.append(("power", action))

    def settings_page(self, page):
        self.done.append(("settings", page))


@pytest.fixture
def fake(controller):
    controller.hands.system = Everyday()
    controller.hands.web = FakeWeb(controller.hands.system)
    return controller.hands.system


def last(controller):
    return controller.conversation.history[-1]["content"]


def acted(fake):
    return [item for item in fake.done if item[0] != "focus"]


@pytest.mark.parametrize("said, done", [
    ("increase the volume", ("press", "volume up")), ("decrease volume", ("press", "volume down")),
    ("turn the volume up a bit", ("press", "volume up")), ("set volume to 40", ("volume", 40)),
    ("skip this song", ("press", "next track")), ("scroll to the bottom", ("press", "bottom")),
    ("refresh the page", ("press", "refresh")), ("take a screenshot", ("press", "screenshot")),
    ("minimize this window", ("show", "minimise")), ("lock my laptop", ("lock",)),
    ("zoom in", ("press", "zoom in")), ("show desktop", ("press", "show desktop")),
    ("increase brightness", ("settings", "ms-settings:display")),
])
def test_done_at_once(controller, fake, fake_ollama, said, done):
    controller.send(said)
    assert acted(fake) == [done] and fake_ollama.requests == []


@pytest.mark.parametrize("said, done", [
    ("shut down the computer", ("power", "shutdown")), ("restart my laptop", ("power", "restart")),
    ("paste it", ("press", "paste")), ("undo", ("press", "undo")), ("save the file", ("press", "save")),
    ("put my laptop to sleep", ("power", "sleep")),
])
def test_waits_for_yes(controller, fake, said, done):
    controller.send(said)
    assert acted(fake) == [] and controller.hands.pending is not None
    controller.send("yes")
    assert acted(fake) == [done]


@pytest.mark.parametrize("said, reply", [
    ("send an email to my mom", "cannot send messages"), ("call mom", "phone calls"),
    ("empty the recycle bin", "will not empty"), ("what's on my screen", "cannot see"),
    ("start a stopwatch", "no stopwatch"), ("make a new text file", "What should I call it"),
    ("what time is it", "It is "), ("what's the date today", "Today is "), ("never mind", "Alright"),
])
def test_answered_honestly_without_the_model(controller, fake, fake_ollama, said, reply):
    controller.send(said)
    assert reply in last(controller) and acted(fake) == [] and fake_ollama.requests == []


@pytest.mark.parametrize("said, text", [
    ("set a timer for 5 minutes", "your timer"), ("set an alarm for 7 am", "your alarm"),
    ("wake me up at 6", "your alarm"),
])
def test_timers_and_alarms_become_reminders(controller, said, text):
    controller.send(said)
    assert [r.text for r in controller.assistant.store.reminders()] == [text]
    controller.send(f"cancel the {text.split()[1]}")
    assert controller.assistant.store.reminders() == []


def test_a_to_do_asks_when(controller):
    controller.send("add buy milk to my to do list")
    assert "When should I remind you to buy milk" in last(controller)
    controller.send("at 6 pm")
    assert [r.text for r in controller.assistant.store.reminders()] == ["buy milk"]


def test_play_something_looks_for_a_video(controller, fake, wait_for):
    opened = []
    controller.open_url = lambda link: opened.append(link) or True
    controller.send("play despacito")
    wait_for(lambda: opened)
    assert "despacito" in opened[0]


@pytest.mark.parametrize("said", ["play a game with me", "how do I take a screenshot", "don't lock my laptop"])
def test_not_actions(controller, fake, wait_for, said):
    controller.send(said)
    wait_for(lambda: controller.cancel is None, 20)
    assert acted(fake) == []


def test_creating_a_file_and_folder_waits_for_yes(controller, fake, tmp_path):
    controller.skills.access.once.add(str(tmp_path))
    for said, path in (("create a folder called work", tmp_path / "work"),
                       ("create a file called ideas in work", tmp_path / "work" / "ideas.txt")):
        controller.send(said)
        assert not path.exists()
        controller.send("yes")
        assert path.exists()
    controller.send("create a folder called work")
    assert "already exists" in last(controller)
    controller.send("create a file called run.bat")
    assert "plain text" in last(controller)


def test_quit_by_voice(controller, wait_for):
    quits = []
    controller.quit = lambda: quits.append(1)
    controller.send("quit igrus")
    assert "Goodbye" in last(controller)
    wait_for(lambda: quits, 10)


def test_a_named_project_is_planned(controller):
    controller.send("create a project called robot arm")
    assert "Say create, or cancel" in last(controller)


def test_timer_lengths_add_up_and_wake_up_means_the_morning(controller):
    controller.assistant.now = lambda: datetime(2026, 11, 30, 10, 0)
    controller.send("set a timer for 1 hour and 30 minutes")
    controller.send("wake me up at 6")
    due = sorted(r.due for r in controller.assistant.store.reminders())
    assert due == [datetime(2026, 11, 30, 11, 30), datetime(2026, 12, 1, 6, 0)]


def test_typed_cancel_still_answers_an_open_question(controller):
    controller.send("add buy milk to my to do list")
    controller.send("cancel")
    assert "no reminder" in last(controller)


@pytest.mark.parametrize("said", [
    "write an email to my boss asking for leave", "call me boss", "play the role of an interviewer",
])
def test_ordinary_chat_is_left_to_the_model(controller, fake, fake_ollama, wait_for, said):
    controller.send(said)
    wait_for(lambda: controller.cancel is None, 20)
    assert fake_ollama.requests and acted(fake) == []
