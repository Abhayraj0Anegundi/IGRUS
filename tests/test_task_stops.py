"""A multi-step task stops at the first refusal, denial or failure. Release item D."""

from __future__ import annotations

import pytest

from igrus.core.tools import ToolError
from test_hands import FakeDesktop, FakeWeb


@pytest.fixture
def fake(controller):
    controller.hands.system = FakeDesktop()
    controller.hands.web = FakeWeb(controller.hands.system)
    return controller.hands.system


def run(controller, wait_for, text, *answers):
    controller.send(text)
    for answer in answers:
        wait_for(controller._waiting_for_permission, 10)
        controller.send(answer)
    wait_for(lambda: not controller.chain.active, 10)
    return [m for m in controller.assistant.store.reminders()]


TAIL = " and then remind me tomorrow at 5 pm to follow up"


@pytest.mark.parametrize("answer", ["no", "cancel"])
def test_refusing_a_step_skips_the_rest(controller, fake, wait_for, answer):
    assert run(controller, wait_for, "press enter" + TAIL, answer) == []
    assert ("press", "enter") not in fake.done


def test_moving_on_without_agreeing_stops_the_task(controller, fake, wait_for):
    controller.send("press enter" + TAIL)
    wait_for(controller._waiting_for_permission, 10)
    controller.send("what time is it")
    wait_for(lambda: not controller.chain.active, 10)
    assert controller.assistant.store.reminders() == [] and ("press", "enter") not in fake.done


def test_agreeing_lets_the_task_finish(controller, fake, wait_for):
    assert len(run(controller, wait_for, "press enter" + TAIL, "yes")) == 1


def test_a_step_that_fails_after_yes_skips_the_rest(controller, fake, wait_for):
    def broken(key):
        raise ToolError("Windows blocked the keys.")

    fake.press = broken
    assert run(controller, wait_for, "press enter" + TAIL, "yes") == []


@pytest.mark.parametrize("first", [
    "close the nonexistent thing tab", "delete missing.txt", "open my secret diary",
])
def test_a_step_that_cannot_be_done_skips_the_rest(controller, fake, wait_for, first):
    assert run(controller, wait_for, first + TAIL) == []


def test_denied_folder_permission_skips_the_rest(controller, fake, wait_for):
    assert run(controller, wait_for, "find my project report" + TAIL, "no") == []


def test_the_skipped_steps_are_reported(controller, fake, wait_for):
    shown = []
    add = controller.panel.add_message
    controller.panel.add_message = lambda role, text: shown.append(text) or add(role, text)
    run(controller, wait_for, "press enter" + TAIL, "no")
    note = next(t for t in shown if "did not succeed" in t)
    assert "Step 1" in note and "Skipped: remind me tomorrow" in note


def test_a_task_waits_for_the_delete_question(controller, fake, wait_for, qapp):
    controller.send("remind me tomorrow at 5 pm to a")
    controller.send("remind me tomorrow at 6 pm to b")
    controller.send("cancel all reminders and then remind me tomorrow at 7 pm to c")
    wait_for(controller._waiting_for_answer, 10)
    assert len(controller.assistant.store.reminders()) == 2
    controller.send("no")
    wait_for(lambda: not controller.chain.active, 10)
    assert len(controller.assistant.store.reminders()) == 2


@pytest.mark.parametrize("reply, stops", [
    ("I found no app called photoshop, so I searched the web for it.", False),
    ("I could not pick a video, so I opened the YouTube results for x.", False),
    ("Reminder set tomorrow at 5 PM.", False), ("There are no open issues.", False),
    ("I could not find a place called Zzz.", True), ("Cancelled. Nothing was done.", True),
    ("I will not store passwords.", True),
])
def test_which_replies_stop_a_task(reply, stops):
    from igrus.core.chains import _REFUSED

    assert bool(_REFUSED.match(reply)) is stops
