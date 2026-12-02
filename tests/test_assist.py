"""Memory, reminders and opening apps. Nothing real is opened."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from igrus.assist import apps, timeparse
from igrus.assist.store import PersonalStore

NOW = datetime(2026, 11, 28, 14, 30)  # a Saturday afternoon


def at(day, hour, minute=0):
    return datetime(2026, 11, day, hour, minute)


@pytest.mark.parametrize("text,due,repeat", [
    ("in 20 minutes", NOW + timedelta(minutes=20), ""),
    ("in half an hour", NOW + timedelta(minutes=30), ""),
    ("after two hours", NOW + timedelta(hours=2), ""),
    ("at 7 PM", at(28, 19), ""),
    ("at 7 p.m.", at(28, 19), ""),
    ("at seven", at(28, 19), ""),
    ("at 9 am", at(29, 9), ""),
    ("tomorrow", at(29, 9), ""),
    ("tomorrow at 5", at(29, 17), ""),
    ("tomorrow morning", at(29, 9), ""),
    ("tonight", at(28, 20), ""),
    ("on Monday at 10:15 am", datetime(2026, 11, 30, 10, 15), ""),
    ("every day at 8 am", at(29, 8), "daily"),
    ("every friday at 6 pm", datetime(2026, 12, 4, 18), "weekly"),
])
def test_times(text, due, repeat):
    assert timeparse.parse(f"remind me {text} to study", NOW)[:2] == (due, repeat)


def test_no_time_is_not_guessed():
    assert timeparse.parse("remind me to call the dentist", NOW)[0] is None


@pytest.fixture
def assistant(controller):
    item = controller.assistant
    item.now = lambda: NOW
    return item


def last(controller):
    return controller.speech.said[-1]


@pytest.mark.parametrize("text,task", [
    ("Remind me to work on IGRUS at 7 PM.", "work on IGRUS"),
    ("Hey, can you remind me tomorrow about my assignment?", "my assignment"),
    ("set a reminder for 6 pm to call mom", "call mom"),
    ("remind me in 10 minutes that the rice is on", "the rice is on"),
])
def test_creating_reminders(controller, assistant, fake_ollama, text, task):
    controller.send(text)
    assert [r.text for r in assistant.store.reminders()] == [task]
    assert "Reminder set" in last(controller) and fake_ollama.requests == []


def test_asks_for_the_time_then_creates(controller, assistant):
    controller.send("remind me to submit the report")
    assert "When" in last(controller) and assistant.store.reminders() == []
    controller.send("tomorrow at 9 am")
    assert assistant.store.reminders()[0].due == at(29, 9)


def test_due_reminder_shows_card_speaks_and_can_snooze(controller, assistant):
    assistant.store.add_reminder("stretch", NOW - timedelta(seconds=1))
    assistant.check_reminders()
    card = controller.cards.get("reminder-1")
    assert card.notice.persistent and "stretch" in last(controller)
    assert assistant.store.reminders() == []
    card.action_buttons[0].click()
    assert assistant.store.reminders()[0].due == NOW + timedelta(minutes=10)


def test_repeating_reminder_moves_forward(controller, assistant):
    assistant.store.add_reminder("water", NOW - timedelta(days=3), "daily")
    assistant.check_reminders()
    assert assistant.store.reminders()[0].due == NOW + timedelta(days=1)


def test_reminders_survive_a_restart_and_cancel(tmp_path, controller, assistant):
    assistant.store.add_reminder("pay rent", at(30, 9))
    assert PersonalStore(tmp_path / "test.db").reminders()[0].text == "pay rent"
    controller.send("cancel the rent reminder")
    assert assistant.store.reminders() == []


def test_questions_are_not_reminders(controller, assistant, wait_for):
    controller.send("can you remind me what routing means")
    wait_for(lambda: controller.cancel is None)
    assert assistant.store.reminders() == []


def test_remember_use_show_and_forget(controller, assistant, wait_for, fake_ollama):
    controller.send("Remember that I prefer concise news briefings.")
    controller.send("remember I study computer science")
    assert len(assistant.store.memories()) == 2
    controller.send("tell me about routing")
    wait_for(lambda: controller.cancel is None)
    assert "concise news briefings" in fake_ollama.requests[-1]["messages"][0]["content"]
    controller.send("what do you remember about me?")
    assert controller.manage_window.isVisible() and "computer science" in last(controller)
    controller.send("forget about the news briefings")
    assert [t for _, t in assistant.store.memories()] == ["I study computer science"]


@pytest.mark.parametrize("text", [
    "remember my password is hunter2", "remember that my ATM pin is 4821", "remember my card number is 4111111111111111",
])
def test_secrets_are_not_remembered(controller, assistant, text):
    controller.send(text)
    assert assistant.store.memories() == [] and "will not store" in last(controller)


def test_remember_questions_are_not_saved(controller, assistant, wait_for):
    controller.send("do you remember what I said?")
    wait_for(lambda: controller.cancel is None)
    assert assistant.store.memories() == []


APPS = [apps.Target("Visual Studio Code", "app", "Microsoft.VisualStudioCode"),
        apps.Target("WhatsApp", "app", "5319275A.WhatsAppDesktop!App")]


@pytest.fixture
def opener(assistant):
    opened = []
    assistant.controller.settings.ask_before_opening = True
    assistant.apps = APPS
    assistant.launch = lambda target: opened.append(target.name)
    return assistant, opened


def test_nothing_opens_without_permission(controller, opener):
    assistant, opened = opener
    controller.send("Open VS Code")
    assert opened == [] and controller.cards.get("permission").notice.persistent
    controller.send("yes")
    assert opened == ["Visual Studio Code"] and assistant.store.permissions() == []
    controller.send("open vscode please")
    assert opened == ["Visual Studio Code"]  # "once" is not remembered


def test_always_allow_then_revoke(controller, opener):
    assistant, opened = opener
    controller.send("can you open WhatsApp for me")
    controller.cards.get("permission").action_buttons[2].click()
    controller.send("open whatsapp")
    assert opened == ["WhatsApp", "WhatsApp"]
    assistant.store.revoke(assistant.store.permissions()[0][0])
    controller.send("open whatsapp")
    assert len(opened) == 2


def test_denied_and_unknown(controller, opener):
    assistant, opened = opener
    controller.send("open whatsapp")
    controller.send("no")
    controller.send("open my photoshop")
    assert opened == [] and "could not find" in last(controller)
    assert assistant.store.activity()[0][3] == "denied"


def test_launch_failure_is_reported(controller, opener):
    assistant, _ = opener

    def broken(target):
        raise OSError("access denied")

    assistant.launch = broken
    controller.send("open whatsapp")
    controller.send("yes")
    assert "could not open" in last(controller)


def test_dangerous_tools_are_not_listed_and_folders_resolve(monkeypatch):
    listing = (b'[{"Name":"Registry Editor","AppID":"x\\\\regedit.exe"},{"Name":"Uninstall Zoom","AppID":"a"},'
               b'{"Name":"Notepad","AppID":"Microsoft.Notepad!App"},{"Name":"Odd","AppID":"a & calc"}]')
    monkeypatch.setattr(apps.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": listing})())
    assert [a.name for a in apps.list_apps()] == ["Notepad"]
    assert apps.find("igrus project", []).kind == "folder"
    assert apps.find("format c drive", []) is None
