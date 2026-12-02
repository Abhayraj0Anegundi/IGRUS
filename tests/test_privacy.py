"""Dictated words are never saved, and deleting history removes copied words. Release items A and B."""

from __future__ import annotations

import logging

import pytest

from igrus import hands
from igrus.config import data_dir
from igrus.system.desktop import Window
from test_hands import FakeDesktop, FakeWeb

SECRET = "zebraquartz4417"


@pytest.fixture
def fake(controller):
    controller.hands.system = FakeDesktop()
    controller.hands.web = FakeWeb(controller.hands.system)
    return controller.hands.system


def on_disk(tmp_path) -> bytes:
    """Every byte of every database file and anything else IGRUS wrote, except the user's own files."""
    files = list(tmp_path.glob("test.db*")) + [p for p in data_dir().rglob("*") if p.is_file()]
    return b"".join(p.read_bytes() for p in files)


@pytest.mark.parametrize("said", [
    f"type {SECRET}", f"can you type out {SECRET} please", f"I want you to type {SECRET}",
    f"press enter and then type {SECRET}", f"open youtube and type {SECRET}",
])
def test_dictated_words_never_reach_disk_or_logs(controller, fake, wait_for, tmp_path, caplog, said):
    caplog.set_level(logging.DEBUG)
    controller.send(said)
    controller.send("yes")
    wait_for(lambda: not controller.chain.active and controller.cancel is None, 20)
    assert SECRET.encode() not in on_disk(tmp_path)
    assert SECRET not in caplog.text


def test_typing_still_types_after_yes(controller, fake):
    controller.send(f"type {SECRET} and more")
    controller.send("yes")
    assert ("type", f"{SECRET} and more") in fake.done
    assert all(SECRET not in m["content"] for m in controller.conversation.history if m["role"] == "user")


def test_a_refused_dictation_is_not_saved_either(controller, fake, tmp_path):
    fake.front = Window(9, "x", "cmd.exe")
    controller.send(f"type {SECRET}")
    assert SECRET.encode() not in on_disk(tmp_path)


def test_words_put_into_a_file_stay_out_of_history_and_activity(controller, fake, tmp_path):
    folder = tmp_path / "mine"
    folder.mkdir()
    (folder / "n.txt").write_text("alpha")
    controller.skills.access.once.add(str(folder))
    for said in (f"add {SECRET} to n.txt", f"replace alpha with {SECRET} in n.txt"):
        controller.send(said)
        controller.send("yes")
    assert SECRET in (folder / "n.txt").read_text()
    saved = b"".join(p.read_bytes() for p in tmp_path.glob("test.db*"))
    assert SECRET.encode() not in saved


@pytest.mark.parametrize("said", [
    "what type of triangle has equal sides", "tell me about type safety", "remind me to type the report",
])
def test_ordinary_sentences_are_still_saved_in_full(said):
    assert hands.for_history(said, "reply") == (said, "reply")


def test_deleting_history_removes_every_copied_word(controller, fake, tmp_path):
    personal = controller.assistant.store
    controller.send("what is a " + SECRET)  # a conversation turn
    controller.send("stop")
    personal.log("open", SECRET, "requested")
    personal.log("tool", "online.search", f"failed: {SECRET}")
    controller.send(f"hello {SECRET}")
    controller.stop()
    controller.store.add("user", SECRET)
    before = len(personal.activity(100))
    controller.erase_history()
    assert controller.store.count() == 0 and controller.conversation.history == []
    rows = personal.activity(100)
    assert len(rows) == before and all(row[0] and row[1] and row[2] == row[3] == "" for row in rows)
    assert SECRET.encode() not in b"".join(p.read_bytes() for p in tmp_path.glob("test.db*"))


def test_deleting_history_keeps_what_the_user_asked_to_have_kept(controller, fake):
    controller.send("remember that I like tea")
    controller.send("remind me tomorrow at 5 pm to water plants")
    controller.erase_history()
    assert controller.assistant.store.memories() and controller.assistant.store.reminders()


@pytest.mark.parametrize("said", [
    "can you just type {w}", "quickly type {w}", "could you also type {w}", "I would like you to type {w}",
    "I'd like you to type out {w}", "enter the text {w}", "key in {w}", "in notepad type {w}",
    "open notepad, type {w}", "please type in the box {w}", "click the search box and type {w}",
])
def test_polite_and_unusual_dictation_is_not_saved(controller, fake, wait_for, tmp_path, said):
    controller.send(said.format(w=SECRET))
    wait_for(lambda: controller.cancel is None, 20)
    controller.chain.cancel()
    assert SECRET.encode() not in on_disk(tmp_path)


def test_any_wording_that_ends_up_typing_is_not_saved(controller, fake, fake_ollama, wait_for, tmp_path):
    fake_ollama.reply = ['{"action":"type","target":"' + SECRET + '","browser":"","new_name":""}']
    controller.send(f"i wanted to click the box for {SECRET}")
    wait_for(lambda: controller.hands.pending is not None, 20)
    controller.send("yes")
    assert ("type", SECRET) in fake.done and SECRET.encode() not in on_disk(tmp_path)


@pytest.mark.parametrize("said", [
    "what is the type of this file", "which blood type am i", "in python, what types are there",
    "he wants to type the essay himself",
])
def test_more_ordinary_sentences_are_kept(said):
    assert hands.for_history(said, "r") == (said, "r")


@pytest.mark.parametrize("said", [
    "open notepad, type {w}", "open notepad please type {w}", "go to the site and dictate {w}",
    "open youtube in brave and type {w}",
])
def test_dictated_words_are_never_searched_or_opened(controller, fake, wait_for, tmp_path, said):
    opened = []
    controller.open_url = lambda link: opened.append(link) or True
    controller.assistant.apps = []
    controller.send(said.format(w=SECRET))
    wait_for(lambda: controller.cancel is None, 20)
    controller.chain.cancel()
    assert not any(SECRET in str(item) for item in opened + [i for i in fake.done if i[0] == "open"])
    assert SECRET.encode() not in on_disk(tmp_path)
