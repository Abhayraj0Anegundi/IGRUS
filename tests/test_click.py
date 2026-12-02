"""Clicking presses one verified control or nothing. Release item C."""

from __future__ import annotations

import json

import pytest

from igrus.core.tools import ToolError
from igrus.system import desktop
from test_hands import CHROME, FakeDesktop, FakeWeb


def control(name="Send", kind="Button", ident="7", context="toolbar"):
    return desktop.Control(name, kind, "", ident, context)


@pytest.fixture
def fake(controller):
    controller.hands.system = FakeDesktop()
    controller.hands.web = FakeWeb(controller.hands.system)
    return controller.hands.system


def last(controller):
    return controller.conversation.history[-1]["content"]


def clicked(fake):
    return [item for item in fake.done if item[0] == "click"]


def test_one_match_is_confirmed_by_its_real_name(controller, fake):
    fake.controls = [control("Send feedback")]
    controller.send("click on Send")
    assert 'Click the button "Send feedback"' in last(controller) and clicked(fake) == []
    controller.send("yes")
    assert clicked(fake) == [("click", "Send feedback")]


def test_several_matches_are_never_guessed_between(controller, fake):
    fake.controls = [control(ident="1", context="Draft one"), control(ident="2", context="Draft two")]
    controller.send("click Send")
    assert "2 controls match" in last(controller) and "Draft two" in last(controller)
    assert controller.hands.pending is None
    controller.send("yes")
    assert clicked(fake) == []


def test_a_missing_control_clicks_nothing(controller, fake):
    fake.controls = []
    controller.send("click Send")
    assert "could not find" in last(controller) and controller.hands.pending is None


@pytest.mark.parametrize("name, word, goes", [
    ("Delete account", "yeah", False), ("Delete account", "yes", True), ("Next", "yeah", True),
])
def test_risky_controls_need_a_clear_yes(controller, fake, name, word, goes):
    fake.controls = [control(name)]
    controller.send(f"click {name}")
    controller.send(word)
    assert bool(clicked(fake)) is goes


def test_a_changed_window_is_refused_before_looking_or_pressing(monkeypatch):
    monkeypatch.setattr(desktop, "same_window", lambda window: False)
    monkeypatch.setattr(desktop, "_click_script", lambda *a, **k: pytest.fail("ran the script"))
    with pytest.raises(ToolError, match="changed or gone"):
        desktop.find_controls(CHROME, "Send")
    with pytest.raises(ToolError, match="clicked nothing"):
        desktop.click(CHROME, "Send", control())


@pytest.mark.parametrize("answer, message", [("CHANGED", "changed after"), ("CANNOT", "cannot be pressed"),
                                             ("", "changed after")])
def test_only_ok_counts_as_clicked(monkeypatch, answer, message):
    monkeypatch.setattr(desktop, "same_window", lambda window: True)
    monkeypatch.setattr(desktop, "_click_script", lambda *a, **k: answer)
    with pytest.raises(ToolError, match=message):
        desktop.click(CHROME, "Send", control())


def test_the_press_names_the_very_control_that_was_shown(monkeypatch):
    sent = {}
    monkeypatch.setattr(desktop, "same_window", lambda window: True)
    monkeypatch.setattr(desktop, "_click_script",
                        lambda window, name, **values: sent.update(values) or "OK")
    assert desktop.click(CHROME, "send", control("Send", ident="4.2")) == "Send"
    assert sent == {"mode": "press", "id": "4.2", "found": "Send"}


def test_script_output_is_validated(monkeypatch):
    monkeypatch.setattr(desktop, "same_window", lambda window: True)
    monkeypatch.setattr(desktop, "_click_script", lambda *a, **k: "not json")
    with pytest.raises(ToolError, match="could not read"):
        desktop.find_controls(CHROME, "Send")
    good = [{"name": "Send", "kind": "Button", "automationId": "a", "id": "1", "context": ""}]
    monkeypatch.setattr(desktop, "_click_script", lambda *a, **k: json.dumps(good))
    assert desktop.find_controls(CHROME, "Send") == [desktop.Control("Send", "Button", "a", "1", "")]
