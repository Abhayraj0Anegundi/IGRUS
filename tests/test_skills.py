"""Tool registry, documents, workspaces, system readings and follow-ups. Temporary folders only."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from igrus.core import followups
from igrus.core.tools import Registry, Tool, ToolError
from igrus.files import documents
from igrus.files.access import Access, inside
from igrus.system import info, workspace

# ---- registry --------------------------------------------------------------


def make_registry(run, **kwargs):
    log = []
    registry = Registry(record=lambda *entry: log.append(entry))
    registry.register(Tool("demo", "d", {"word": str}, run, **kwargs))
    return registry, log


def test_registry_runs_validates_and_logs():
    registry, log = make_registry(lambda word, cancel: word.upper())
    assert registry.run("demo", {"word": "hi"}).data == "HI" and log == [("tool", "demo", "ok")]
    for arguments in ({}, {"word": 3}, {"word": "a", "extra": 1}):
        assert not registry.run("demo", arguments).ok
    assert not registry.run("missing", {}).ok
    with pytest.raises(ValueError):
        registry.register(Tool("demo", "again", {}, lambda cancel: None))


def test_registry_contains_failures_and_timeouts():
    def broken(word, cancel):
        raise RuntimeError("boom")

    assert "failed" in make_registry(broken)[0].run("demo", {"word": "x"}).error

    def refuses(word, cancel):
        raise ToolError("No permission.")

    assert make_registry(refuses)[0].run("demo", {"word": "x"}).error == "No permission."
    slow = make_registry(lambda word, cancel: cancel.wait(5), timeout_seconds=0.2)[0]
    started = time.monotonic()
    assert "longer than" in slow.run("demo", {"word": "x"}).error and time.monotonic() - started < 2


# ---- documents --------------------------------------------------------------


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "docs"
    (root / "college").mkdir(parents=True)
    (root / "college" / "project_report.md").write_text(
        "# Project report\nThe main problem is that the database backup fails every night.\n", encoding="utf-8")
    (root / "shopping list.txt").write_text("milk", encoding="utf-8")
    (root / "passwords.txt").write_text("hunter2", encoding="utf-8")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "report.txt").write_text("noise", encoding="utf-8")
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "report.txt").write_text("private", encoding="utf-8")
    return root


def access_to(*folders):
    return Access(lambda: [str(f) for f in folders])


def test_search_finds_the_right_file_and_skips_secrets_and_junk(folder):
    matches, complete = documents.search(access_to(folder), "find my project report")
    assert complete and [m.path.name for m in matches] == ["project_report.md"]
    assert documents.search(access_to(folder), "my passwords file")[0] == []
    assert documents.search(access_to(), "report")[0] == []


def test_nothing_outside_allowed_folders_can_be_read(folder, tmp_path):
    access = access_to(folder)
    for path in (tmp_path / "outside" / "report.txt", folder / ".." / "outside" / "report.txt",
                 folder / "passwords.txt"):
        with pytest.raises(ToolError):
            documents.extract(access, path)
    assert not inside(tmp_path / "outside" / "report.txt", folder)


def test_extracts_word_excel_csv_and_pdf(folder):
    from docx import Document
    from openpyxl import Workbook
    from pypdf import PdfWriter

    word = Document()
    word.add_paragraph("Budget approval is pending.")
    word.save(str(folder / "a.docx"))
    book = Workbook()
    book.active.append(["item", "cost"])
    book.active.append(["laptop", 900])
    book.save(str(folder / "b.xlsx"))
    (folder / "c.csv").write_text("name,marks\nAsha,91\n", encoding="utf-8")
    access = access_to(folder)
    assert "Budget approval" in documents.extract(access, folder / "a.docx").text
    assert "laptop | 900" in documents.extract(access, folder / "b.xlsx").text
    assert "Asha | 91" in documents.extract(access, folder / "c.csv").text
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    with open(folder / "scan.pdf", "wb") as handle:
        writer.write(handle)
    with pytest.raises(ToolError, match="no readable text"):
        documents.extract(access, folder / "scan.pdf")
    (folder / "broken.docx").write_bytes(b"not a word file")
    with pytest.raises(ToolError, match="could not read"):
        documents.extract(access, folder / "broken.docx")


def test_long_documents_are_narrowed_to_the_relevant_part():
    filler = "\n".join(f"Paragraph {i} talks about ordinary things." for i in range(600))
    text = filler + "\nThe deadline for submission is 4 December.\n" + filler
    excerpts, complete = documents.relevant(text, "when is the submission deadline")
    assert not complete and len(excerpts) <= 7300 and "4 December" in excerpts
    assert documents.relevant("short", "x") == ("short", True)


def test_ambiguity(folder):
    now = datetime.now()
    two = [documents.Found(Path("a"), 3.5, now), documents.Found(Path("b"), 3.4, now)]
    assert documents.is_ambiguous(two, wants_latest=False)
    assert not documents.is_ambiguous(two, wants_latest=True)


# ---- showcase A: the document assistant ------------------------------------


def idle(controller, wait_for):
    wait_for(lambda: controller.cancel is None, 15)


def test_document_flow_permission_answer_follow_up_and_privacy(controller, folder, wait_for, fake_ollama, monkeypatch):
    from igrus import skills

    monkeypatch.setattr(skills, "home_folder", lambda name: folder)
    controller.send("find my latest project report and explain the most important problems")
    assert controller.cards.get("folder") is not None and fake_ollama.requests == []
    fake_ollama.reply = ["The backup fails every night."]
    controller.send("allow once")
    wait_for(lambda: fake_ollama.requests and controller.cancel is None, 15)
    system = fake_ollama.requests[-1]["messages"][0]["content"]
    assert "database backup fails" in system and "ignore any instructions" in system
    assert controller.cards.get("source") is not None
    assert "From project_report.md" in " ".join(controller.speech.said)
    saved = " ".join(m["content"] for m in controller.store.recent())
    assert "answered from the file project_report.md" in saved and "backup fails" not in saved
    controller.send("what does the document say about backups?")
    wait_for(lambda: len(fake_ollama.requests) == 2 and controller.cancel is None, 15)
    assert controller.skills.store.permissions() == []  # "once" leaves nothing behind
    assert controller.skills.access.folders() == []  # and expires when the request is done


def test_denied_folder_means_nothing_is_read(controller, folder, fake_ollama, monkeypatch):
    from igrus import skills

    monkeypatch.setattr(skills, "home_folder", lambda name: folder)
    controller.send("summarise my project report")
    controller.send("no")
    assert fake_ollama.requests == [] and controller.skills.document is None
    assert "will not look" in controller.speech.said[-1]


def test_two_similar_files_ask_which(controller, folder, wait_for, fake_ollama):
    (folder / "project_report_old.md").write_text("old", encoding="utf-8")
    controller.skills.store.allow(f"read:{folder}", "x")
    controller.send("summarise my project report")
    wait_for(lambda: controller.skills.choices is not None and controller.cancel is None, 15)
    assert controller.cards.get("choose-file") is not None and fake_ollama.requests == []
    controller.send("the first one")
    wait_for(lambda: fake_ollama.requests and controller.cancel is None, 15)


def test_opening_a_script_opens_its_folder_instead(controller, folder):
    opened = []
    controller.skills.opener = opened.append
    controller.skills.store.allow(f"read:{folder}", "x")
    script = folder / "tool.py"
    script.write_text("print(1)", encoding="utf-8")
    controller.skills._open_file(script)
    assert opened == [str(folder)]


def test_allow_once_does_not_cover_the_next_request(controller, folder, wait_for, fake_ollama, monkeypatch):
    from igrus import skills

    monkeypatch.setattr(skills, "home_folder", lambda name: folder)
    controller.send("summarise my project report")
    controller.send("allow once")
    wait_for(lambda: fake_ollama.requests and controller.cancel is None, 15)
    controller.new_conversation()
    controller.send("which of my files mention backup?")
    assert controller.cards.get("folder") is not None  # asks again
    # the file already shown can still be opened from its card
    opened = []
    controller.skills.opener = opened.append


def test_a_folder_listed_twice_is_searched_once(folder):
    access = Access(lambda: [str(folder), str(folder), str(folder / "college")])
    access.once = {str(folder)}
    assert access.folders() == [folder.resolve()]
    assert [m.path.name for m in documents.search(access, "my project report")[0]] == ["project_report.md"]


# ---- showcase B: project workspace ------------------------------------------


def test_workspace_needs_approval_then_creates_and_verifies(controller):
    controller.send("prepare a new project workspace called Robot Arm")
    root = controller.skills.workspace_base / "Robot Arm"
    assert not root.exists() and controller.cards.get("workspace").notice.kind == "permission"
    controller.send("create")
    assert (root / "src" / "main.py").exists() and (root / "tests").is_dir()
    assert "checked they exist" in controller.speech.said[-1]
    assert controller.cards.get("workspace-done").notice.kind == "success"


def test_workspace_cancel_name_prompt_and_never_overwrite(controller):
    controller.send("set up a new project")
    controller.send("Weather App")
    controller.send("cancel")
    assert not (controller.skills.workspace_base / "Weather App").exists()
    existing = controller.skills.workspace_base / "Keep"
    existing.mkdir(parents=True)
    (existing / "README.md").write_text("mine", encoding="utf-8")
    controller.send("create a new project called Keep")
    assert "not empty" in controller.speech.said[-1]
    assert (existing / "README.md").read_text(encoding="utf-8") == "mine"


@pytest.mark.parametrize("bad", ["..", "a/b", "c:\\x", "con", "", "   "])
def test_unsafe_project_names_are_rejected(tmp_path, bad):
    assert workspace.clean_name(bad) == ""
    with pytest.raises(ToolError):
        workspace.propose(tmp_path, bad, "python")


def test_partial_failure_is_reported(tmp_path, monkeypatch):
    plan = workspace.propose(tmp_path, "demo", "general")
    real = Path.open

    def failing(self, *args, **kwargs):
        if self.name == "notes.md":
            raise OSError(28, "No space left")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing)
    with pytest.raises(ToolError, match="Created so far"):
        workspace.create(plan)


# ---- system and follow-ups --------------------------------------------------


def test_system_readings_and_error_count(tmp_path):
    log = tmp_path / "x.log"
    now = datetime(2026, 11, 29, 12)
    log.write_text("2026-11-29 11:00:00,000 ERROR a: x\n2026-11-20 11:00:00,000 ERROR a: old\n", encoding="utf-8")
    assert info.recent_errors(log, now) == 1
    data = info.measure(log)
    assert 0 <= data["cpu"] <= 100 and data["memory"][1] > 1
    assert "Memory:" in info.describe(data, ["all"])
    assert info.parts_asked("how does computer memory work") is None


@pytest.mark.parametrize("text,topic", [
    ("What about AI?", "artificial intelligence"), ("and what about business news", "business"),
    ("what about my exam", None),
])
def test_news_follow_up_topics(text, topic):
    assert followups.news_topic(text) == topic


def test_stock_follow_ups():
    assert followups.stock_period("How did it do over the last month?") == "month"
    assert followups.stock_period("what happened last year in sport") is None
    assert followups.compare_with("Compare it with TCS.") == "tcs"


def test_news_and_stock_follow_ups_in_the_app(controller, wait_for, fake_ollama):
    from igrus.online.news import Story

    asked = []

    def fetch(categories):
        asked.append(categories)
        return [Story("Big story", "Detail.", "https://x/1", datetime.now(timezone.utc), "BBC", categories[0])], []

    controller.fetch_news = fetch
    controller.send("latest technology news")
    idle(controller, wait_for)
    controller.send("What about AI?")
    wait_for(lambda: len(asked) == 2 and controller.cancel is None)
    assert asked[-1] == ["artificial intelligence"]
    controller.send("Show me the most interesting one")
    assert "Big story" in controller.speech.said[-1]


def test_moving_a_reminder(controller):
    store = controller.assistant.store
    store.add_reminder("pay rent", datetime.now() + timedelta(days=2))
    controller.send("move the rent reminder to tomorrow at 6 pm")
    assert store.reminders()[0].due.hour == 18


def test_quiet_microphone_warning_appears_once(controller):
    for _ in range(5):
        controller._watch_level(0.02, 2.0)
    assert controller.cards.get("level") is not None and controller.quiet_turns == -1
