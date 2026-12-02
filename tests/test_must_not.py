"""Things IGRUS must not do. Each sentence here once caused real harm or a false answer."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest


@pytest.fixture
def loaded(controller):
    store = controller.assistant.store
    soon = datetime.now() + timedelta(days=1)
    store.add_reminder("pay rent", soon)
    store.add_reminder("call mom", soon)
    return controller


def settle(controller, wait_for):
    wait_for(lambda: controller.cancel is None)


@pytest.mark.parametrize("text", [
    "How do I delete all reminders?",
    "How do I delete all reminders on my phone?",
    "Can you tell me how to clear my reminders",
    "Don't delete my reminders.",
    "How do I cancel a reminder in Outlook?",
    "why would anyone remove all reminders",
])
def test_questions_never_delete_reminders(loaded, wait_for, text):
    loaded.send(text)
    settle(loaded, wait_for)
    assert len(loaded.assistant.store.reminders()) == 2


def test_deleting_several_reminders_needs_a_yes(loaded, wait_for):
    loaded.send("delete all my reminders")
    assert len(loaded.assistant.store.reminders()) == 2 and "Say yes" in loaded.speech.said[-1]
    loaded.send("no")
    assert len(loaded.assistant.store.reminders()) == 2
    loaded.send("Please clear all reminders")
    loaded.send("yes")
    assert loaded.assistant.store.reminders() == []


def test_an_unrelated_reply_does_not_confirm(loaded, wait_for):
    loaded.send("delete all reminders")
    loaded.send("tell me about routing")
    settle(loaded, wait_for)
    loaded.send("yes")
    settle(loaded, wait_for)
    assert len(loaded.assistant.store.reminders()) == 2


@pytest.mark.parametrize("text", [
    "Find my latest project report and summarise it.",
    "Can you read the README file in my project?",
    "search my documents for the invoice",
    "what is in my resume file",
])
def test_requests_about_my_files_stay_local_and_ask_first(controller, fake_ollama, text):
    controller.send(text)  # the conftest fetchers raise if anything tries to go online
    assert fake_ollama.requests == []
    assert controller.cards.get("folder") is not None  # nothing is looked at before permission


@pytest.mark.parametrize("text", [
    "How is my laptop performing?",
    "How much memory is being used?",
    "Is the GPU under heavy load?",
    "Is my system running low on storage?",
    "Show me my GPU memory usage.",
    "what is my battery percentage",
    "how much charge do I have",
])
def test_laptop_figures_are_measured_never_invented(controller, fake_ollama, monkeypatch, text):
    from igrus.system import info

    reading = {"cpu": 7.0, "memory": (9.0, 31.7, 28.0), "disks": {"C:": (11.0, 200.0)}, "battery": (55.0, True),
               "gpu": {"load": 3.0, "used_gb": 1.0, "total_gb": 8.0, "temperature": 40.0}, "errors": 0}
    monkeypatch.setattr(info, "measure", lambda log_file: reading)
    controller.send(text)
    assert fake_ollama.requests == []
    assert any(figure in controller.speech.said[-1] for figure in ("7 percent", "9.0 of", "3 percent", "11 of", "55 percent"))
    assert not controller.manage_window.isVisible()


def test_opening_a_main_folder_still_works(controller):
    controller.settings.ask_before_opening = True
    controller.send("open my documents folder")
    assert controller.cards.get("permission") is not None


def test_a_public_report_is_not_treated_as_a_private_file():
    from igrus.skills import is_file_request

    assert not is_file_request("show me the report on climate change")
    assert is_file_request("read me my notes")


@pytest.mark.parametrize("text", [
    "how does computer memory work",
    "how do I organise my files better",
    "I have an assignment on operating system memory, quiz me",
])
def test_ordinary_questions_are_still_answered(controller, wait_for, fake_ollama, text):
    controller.send(text)
    settle(controller, wait_for)
    assert len(fake_ollama.requests) >= 1
