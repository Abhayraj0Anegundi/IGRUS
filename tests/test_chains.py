"""Several requests in one sentence."""

from __future__ import annotations

import pytest

from igrus.core import chains
from igrus.online import web
from igrus.ui.orb import State


@pytest.mark.parametrize("text,steps", [
    ("Check the weather in Pune and then open VS Code.", ["Check the weather in Pune", "open VS Code"]),
    ("open notepad, then show me the Infosys stock; tell me the news",
     ["open notepad", "show me the Infosys stock", "tell me the news"]),
    ("show the news and then remind me at 7 to study and then open the door",
     ["show the news", "remind me at 7 to study and then open the door"]),
])
def test_splitting(text, steps):
    assert chains.split(text) == steps


@pytest.mark.parametrize("text", [
    "tell me a story about a king and then he went home",
    "remind me to open the report and then check my email",
    "remember that I wake up and then check my phone",
    "how do I open a file and then close it",
    "open VS Code",
    "I woke up and then I ate",
])
def test_single_requests_are_not_split(text):
    assert chains.split(text) is None


def finished(controller, wait_for):
    wait_for(lambda: not controller.chain.active and controller.cancel is None, 20)


def test_steps_run_in_order(controller, wait_for):
    asked = []
    controller.fetch_weather = lambda city: asked.append(city) or f"Fine in {city}."
    controller.send("check the weather in Pune and then check the weather in Delhi")
    assert controller.current_state() in (State.THINKING, State.EXECUTING)
    finished(controller, wait_for)
    assert asked == ["pune", "delhi"]
    wait_for(lambda: controller.cards.get("task") is not None)
    assert controller.cards.get("task").notice.title == "Task finished"


def test_a_failed_step_stops_the_chain(controller, wait_for):
    asked = []

    def weather(city):
        asked.append(city)
        raise web.LookupFailed("offline")

    controller.fetch_weather = weather
    controller.send("check the weather in Pune and then check the weather in Delhi")
    finished(controller, wait_for)
    assert asked == ["pune"]
    wait_for(lambda: controller.cards.get("task") is not None)
    card = controller.cards.get("task").notice
    assert card.title == "Task stopped" and "Delhi" in card.message


def test_a_step_that_needs_an_answer_waits_then_continues(controller, wait_for):
    asked = []
    controller.fetch_weather = lambda city: asked.append(city) or "Fine."
    controller.send("create a new project called Demo and then check the weather in Delhi")
    wait_for(lambda: controller.skills.waiting_approval is not None)
    for _ in range(100):
        controller.chain.advance()
    assert asked == [] and not (controller.skills.workspace_base / "Demo").exists()
    controller.send("create")
    finished(controller, wait_for)
    assert (controller.skills.workspace_base / "Demo").exists() and asked == ["delhi"]


def test_stop_cancels_the_rest(controller, wait_for, fake_ollama):
    fake_ollama.mode = "hang"
    controller.send("explain routing and then check the weather in Delhi")
    wait_for(lambda: len(fake_ollama.requests) == 1)
    controller.user_stop()
    assert not controller.chain.active and controller.cancel is None
