"""Search inside files, duplicates, comparison and memory search. Temporary folders only."""

from __future__ import annotations

import pytest

from igrus.files import analysis
from igrus.files.access import Access


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "docs"
    root.mkdir()
    (root / "report_a.md").write_text("Report A\nThe budget is 5000 rupees.\nUses Arduino.\n", encoding="utf-8")
    (root / "report_b.md").write_text("Report B\nThe budget is 9000 rupees.\nUses Raspberry Pi.\n", encoding="utf-8")
    (root / "copy.txt").write_text("same words", encoding="utf-8")
    (root / "copy (1).txt").write_text("same words", encoding="utf-8")
    (root / "passwords.txt").write_text("Arduino", encoding="utf-8")
    return root


@pytest.fixture
def allowed(controller, folder):
    controller.skills.store.allow(f"read:{folder}", "x")
    return controller


def done(controller, wait_for):
    wait_for(lambda: controller.cancel is None, 20)


@pytest.mark.parametrize("text,term", [
    ("which of my files mention Arduino?", "Arduino"),
    ("find my documents containing budget", "budget"),
    ("search my notes that talk about routing protocols", "routing protocols"),
    ("which files contain the word deadline", "deadline"),
    ("what is a file", None),
])
def test_content_requests(text, term):
    assert analysis.content_term(text) == term


def test_content_search_skips_secret_files(folder):
    found, complete = analysis.find_in_files(Access(lambda: [str(folder)]), "arduino")
    assert [p.name for p, _ in found] == ["report_a.md"] and "Arduino" in found[0][1] and complete
    assert analysis.find_in_files(Access(lambda: []), "arduino")[0] == []


def test_duplicates_are_found_and_nothing_is_removed(folder):
    groups, complete = analysis.duplicates(Access(lambda: [str(folder)]))
    assert complete and [sorted(p.name for p in g) for g in groups] == [["copy (1).txt", "copy.txt"]]
    assert len(list(folder.iterdir())) == 5


def test_which_files_mention_in_the_app(allowed, wait_for, fake_ollama):
    allowed.send("which of my files mention Arduino?")
    done(allowed, wait_for)
    assert "report_a.md" in allowed.speech.said[-1] and allowed.cards.get("content") is not None
    assert fake_ollama.requests == []
    assert "Arduino" not in allowed.store.recent()[-1]["content"]


def test_duplicate_request_in_the_app(allowed, wait_for):
    allowed.send("find duplicate files in my documents")
    done(allowed, wait_for)
    assert "have not deleted anything" in " ".join(allowed.speech.said)
    assert allowed.cards.get("duplicates") is not None


def test_comparing_two_documents(allowed, wait_for, fake_ollama):
    allowed.send("compare my two reports")
    wait_for(lambda: fake_ollama.requests and allowed.cancel is None, 20)
    system = fake_ollama.requests[-1]["messages"][0]["content"]
    assert "report_a.md" in system and "report_b.md" in system and "9000" in system
    assert "[compared the files" in allowed.store.recent()[-1]["content"]


def test_without_permission_nothing_is_scanned(controller):
    controller.send("which of my files mention Arduino?")
    assert controller.cards.get("folder") is not None and controller.assistant.store.activity() == []


def test_memory_search(controller):
    controller.send("remember that my exam is on Friday")
    controller.send("remember I like tea")
    controller.send("what do you remember about my exam?")
    assert "exam is on Friday" in controller.speech.said[-1] and "tea" not in controller.speech.said[-1]
    controller.send("what do you remember about my car?")
    assert "not asked me to remember anything about that" in controller.speech.said[-1]


def test_comparison_prompt_calls_files_by_name_not_by_letter():
    """Letters follow search order, so "file A" could mean report_b."""
    from pathlib import Path

    from igrus.files.documents import Document

    first, second = Document(Path("report_b.md"), "Uses a Raspberry Pi.", ""), Document(Path("report_a.md"), "Uses Arduino.", "")
    system = analysis.comparison_messages(first, second, "compare them")[0][0]["content"]
    assert "<<<FILE report_b.md\n" in system and "<<<FILE report_a.md\n" in system
    assert "FILE A:" not in system and "FILE B:" not in system
