"""Keys, typing, clicking, closing and file changes, against a stand-in desktop."""

from __future__ import annotations

import pytest

from igrus.ai import actions
from igrus.system import browsers, desktop

CHROME = desktop.Window(10, "Inbox - Google Chrome", "chrome.exe")
SHELL = desktop.Window(11, "Windows PowerShell", "powershell.exe")


class FakeDesktop:
    printable = staticmethod(desktop.printable)

    def __init__(self):
        self.done = []
        self.front = CHROME

    def foreground(self):
        return self.front

    def windows(self):
        return [CHROME]

    def focus(self, window):
        self.done.append(("focus", window.handle))

    def press(self, key):
        self.done.append(("press", key))

    def type_text(self, text):
        self.done.append(("type", text))

    controls = None  # what find_controls returns; None means one button with the asked name

    def find_controls(self, window, name):
        return self.controls if self.controls is not None else [desktop.Control(name, "Button", "", "1", "")]

    def click(self, window, name, control):
        self.done.append(("click", control.name))
        return control.name

    def close(self, window):
        self.done.append(("close", window.handle))

    def recycle(self, path):
        self.done.append(("recycle", path.name))


BRAVE = desktop.Window(20, "Classes - Brave", "brave.exe")


class FakeWeb:
    def __init__(self, system):
        self.system = system
        self.titles = ["Classes - Google Classroom", "News", "Maths - Google Classroom"]
        self.selected = None

    def windows(self, program=None):
        return [BRAVE] if program in (None, "brave.exe") else []

    def tabs(self, found):
        return [browsers.Tab(w, i, name) for w in found for i, name in enumerate(self.titles)]

    def select(self, tab):
        return True

    def close(self, tab):
        del self.titles[tab.index]
        return True

    def open_in(self, program, address):
        self.system.done.append(("open", program, address))


@pytest.fixture
def fake(controller):
    controller.hands.system = FakeDesktop()
    controller.hands.web = FakeWeb(controller.hands.system)
    return controller.hands.system


def last(controller):
    return controller.conversation.history[-1]["content"]


def acted(fake):
    return [item for item in fake.done if item[0] != "focus"]


@pytest.mark.parametrize("said, key", [
    ("pause", "play"), ("play the video", "play"), ("volume up", "volume up"), ("next song", "next track"),
    ("scroll down please", "scroll down"), ("go back", "back"), ("open a new tab", "new tab"),
])
def test_harmless_keys_act_at_once(controller, fake, said, key):
    controller.send(said)
    assert acted(fake) == [("press", key)] and controller.hands.pending is None


@pytest.mark.parametrize("said, result", [
    ("type hello there and then goodbye", ("type", "hello there and then goodbye")),
    ("press enter", ("press", "enter")),
    ("click on Send", ("click", "Send")),
    ("close the tab", ("press", "close tab")),
    ("close chrome", ("close", 10)),
])
def test_changes_wait_for_yes(controller, fake, wait_for, said, result):
    controller.send(said)
    assert acted(fake) == [] and controller.cards.get("hands") is not None
    controller.send("yes")
    wait_for(lambda: result in fake.done)
    assert acted(fake) == [result]


def test_no_and_other_requests_do_nothing(controller, fake, wait_for):
    controller.send("press enter")
    controller.send("no")
    controller.send("press enter")
    controller.send("what are my reminders?")
    controller.send("yes")
    wait_for(lambda: controller.cancel is None, 20)
    assert acted(fake) == []


def test_an_old_card_cannot_confirm_a_newer_request(controller, fake):
    controller.send("press enter")
    old = controller.cards.get("hands").action_buttons[1]
    controller.send("close chrome")
    old.click()
    assert ("press", "enter") not in fake.done


def test_nothing_is_typed_into_a_terminal(controller, fake):
    fake.front = SHELL
    for said in ("type del everything", "press enter", "click run"):
        controller.send(said)
        assert "terminal" in last(controller)
    assert fake.done == [] and controller.hands.pending is None


def test_line_breaks_cannot_press_enter():
    assert desktop.printable("a\nb\r\tc") == "a b  c"


@pytest.mark.parametrize("said", [
    "how do I close chrome", "do not close chrome", "type of triangle with equal sides",
    "don't delete notes.txt", "can you tell me how to click faster",
])
def test_must_not_act(controller, fake, wait_for, said):
    controller.send(said)
    wait_for(lambda: controller.cancel is None, 20)
    assert acted(fake) == [] and controller.hands.pending is None


def test_delete_goes_to_the_recycle_bin_after_yes(controller, fake, tmp_path):
    (tmp_path / "notes.txt").write_text("x")
    controller.skills.access.once.add(str(tmp_path))
    controller.send("delete notes dot txt")
    assert fake.done == [] and "Recycle Bin" in last(controller)
    controller.send("yes")
    assert fake.done == [("recycle", "notes.txt")]


def test_files_outside_allowed_folders_and_key_files_are_left_alone(controller, fake, tmp_path):
    (tmp_path / "notes.txt").write_text("x")
    controller.send("delete notes.txt")
    assert "no file called" in last(controller)
    (tmp_path / "passwords.txt").write_text("x")
    controller.skills.access.once.add(str(tmp_path))
    controller.send("delete passwords.txt")
    assert "passwords or keys" in last(controller) and fake.done == []


def test_rename_never_overwrites(controller, fake, tmp_path):
    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "b.txt").write_text("b")
    controller.skills.access.once.add(str(tmp_path))
    controller.hands.find_files = lambda name: [tmp_path / name] if (tmp_path / name).exists() else []
    controller.send("rename a.txt to b")
    assert "already exists" in last(controller)
    controller.send("rename a.txt to final report")
    controller.send("yes")
    assert (tmp_path / "final report.txt").read_text() == "a" and (tmp_path / "b.txt").read_text() == "b"


def test_closing_something_that_is_not_a_program_is_not_claimed(controller, fake):
    controller.hands.web.titles = []
    assert controller.hands.handle("close the chart") is False and fake.done == []


@pytest.mark.parametrize("said", [
    "Can you close Google Classroom page even in Brave?", "close the google classroom tab",
    "delete the classroom page from my brave", "close google classroom in brave",
])
def test_tabs_are_closed_by_name_after_yes_and_checked(controller, fake, said):
    controller.send(said)
    assert acted(fake) == [] and "2 tabs" in last(controller)
    controller.send("yes")
    assert controller.hands.web.titles == ["News"] and last(controller).startswith("Closed")


def test_a_tab_that_stays_open_is_not_reported_closed(controller, fake):
    controller.hands.web.close = lambda tab: False
    controller.send("close the news tab")
    controller.send("yes")
    assert "could not close" in last(controller)


def test_missing_tab_or_browser_says_nothing_changed(controller, fake):
    controller.send("close the youtube tab")
    assert "Nothing was changed" in last(controller)
    controller.send("close the news tab in opera gx")
    assert "not open" in last(controller) and fake.done == []


def test_open_in_a_named_browser(controller, fake):
    controller.send("open youtube in opera gx")
    assert fake.done == [("open", "opera.exe", "https://www.youtube.com")]


def test_an_action_said_another_way_never_reaches_chat(controller, fake, fake_ollama, wait_for):
    fake_ollama.reply = ['{"action":"close_tab","target":"google classroom","browser":"brave","new_name":""}']
    controller.send("I wanted to delete the google classroom thing from my brave")
    wait_for(lambda: controller.hands.pending is not None, 20)
    assert acted(fake) == [] and len(fake_ollama.requests) == 1


def test_if_the_action_is_unclear_nothing_is_claimed(controller, fake, fake_ollama, wait_for):
    fake_ollama.reply = ['{"action":"none","target":"","browser":"","new_name":""}']
    controller.send("close the whatsit")
    wait_for(lambda: controller.cancel is None and "did not do anything" in last(controller), 20)
    assert acted(fake) == []


def test_the_model_cannot_invent_names():
    reply = '{"action":"delete_file","target":"thesis.docx","browser":"","new_name":""}'
    assert actions.command(reply, "delete that thing", ["my thesis.docx is ready"]) is None
    reply = '{"action":"type","target":"send money","browser":"","new_name":""}'
    assert actions.command(reply, "type something nice", []) is None


def test_yes_to_nothing_is_not_answered_by_the_model(controller, fake, fake_ollama):
    controller.conversation.add("assistant", "Are you sure you want me to close it?")
    controller.send("Yes")
    assert "not done anything" in last(controller) and fake_ollama.requests == []
