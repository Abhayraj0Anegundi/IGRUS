"""Moving, copying and editing files: only after "yes", never overwriting, always with a backup."""

from __future__ import annotations

import pytest

from igrus.config import data_dir
from igrus.files import changes


def last(controller):
    return controller.conversation.history[-1]["content"]


@pytest.fixture
def folder(controller, tmp_path):
    root = tmp_path / "allowed"
    (root / "Archive").mkdir(parents=True)
    (root / "notes.txt").write_bytes(b"buy milk\r\ncall Sam on Monday\r\n")
    controller.skills.access.once.add(str(root))
    return root


def test_add_waits_for_yes_and_keeps_a_backup(controller, folder):
    notes = folder / "notes.txt"
    old = notes.read_bytes()
    controller.send("add bread and then eggs to my notes dot txt")
    assert notes.read_bytes() == old and controller.hands.pending is not None
    controller.send("yes")
    assert notes.read_bytes() == old + b"bread and then eggs\r\n"
    assert [p.read_bytes() for p in (data_dir() / "backups").iterdir()] == [old]
    assert not list(folder.glob("*.igrus-tmp"))


@pytest.mark.parametrize("said, expected", [
    ("replace monday with Friday in notes.txt", b"buy milk\r\ncall Sam on Friday\r\n"),
    ("change milk to oat milk in notes.txt", b"buy oat milk\r\ncall Sam on Monday\r\n"),
    ("remove buy milk from notes.txt", b"\r\ncall Sam on Monday\r\n"),
])
def test_replace_and_remove(controller, folder, said, expected):
    controller.send(said)
    controller.send("yes")
    assert (folder / "notes.txt").read_bytes() == expected


def test_only_whole_words_are_replaced():
    assert changes.replaced("cat category", "cat", "dog") == ("dog category", 1)


def test_no_means_no(controller, folder):
    old = (folder / "notes.txt").read_bytes()
    controller.send("add x to notes.txt")
    controller.send("no")
    assert (folder / "notes.txt").read_bytes() == old


def test_a_file_changed_in_the_meantime_is_left_alone(controller, folder):
    controller.send("add x to notes.txt")
    (folder / "notes.txt").write_text("newer")
    controller.send("yes")
    assert (folder / "notes.txt").read_text() == "newer" and "changed after" in last(controller)


@pytest.mark.parametrize("verb, stays", [("move", False), ("copy", True)])
def test_move_and_copy(controller, folder, wait_for, verb, stays):
    controller.send(f"{verb} notes.txt to the archive folder")
    assert not (folder / "Archive" / "notes.txt").exists()
    controller.send("yes")
    wait_for(lambda: "notes.txt to Archive" in last(controller) and "?" not in last(controller))
    assert (folder / "Archive" / "notes.txt").exists() and (folder / "notes.txt").exists() is stays


def test_move_never_overwrites(controller, folder):
    (folder / "Archive" / "notes.txt").write_text("keep me")
    controller.hands.find_files = lambda name: [folder / "notes.txt"]
    controller.send("move notes.txt to archive")
    assert "already has" in last(controller) and controller.hands.pending is None
    assert (folder / "Archive" / "notes.txt").read_text() == "keep me"


@pytest.mark.parametrize("said, reply", [
    ("move notes.txt to Windows", "no folder called"),
    ("add hello to report.docx", "plain text"),
    ("add del everything to run.bat", "plain text"),
    ("replace zebra with lion in notes.txt", "did not find"),
    ("add x to missing.txt", "no file called"),
])
def test_refusals_change_nothing(controller, folder, said, reply):
    controller.send(said)
    assert reply in last(controller) and controller.hands.pending is None


def test_outside_allowed_folders_nothing_is_edited(controller, tmp_path):
    (tmp_path / "notes.txt").write_text("x")
    controller.send("add y to notes.txt")
    assert "not allowed any yet" in last(controller) and (tmp_path / "notes.txt").read_text() == "x"


def test_a_misheard_ending_still_finds_the_file_and_names_it(controller, folder):
    controller.send("replace milk with curd in notes.pxt")
    assert "notes.txt" in last(controller) and controller.hands.pending is not None
    controller.send("yes")
    assert b"buy curd" in (folder / "notes.txt").read_bytes()


def test_a_file_request_never_reaches_the_chat_model(controller, folder, fake_ollama):
    controller.send("add milk into the shopping.txt list please sir")
    assert "did not change anything" in last(controller) and fake_ollama.requests == []


def test_the_models_own_question_and_claim_do_nothing(controller, folder, fake_ollama):
    controller.conversation.add("assistant", "I think you meant notes.txt. Say yes or no.")
    controller.send("yes")
    assert "not done anything" in last(controller) and fake_ollama.requests == []
