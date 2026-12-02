"""Slow work runs off the interface thread, and can time out or be dropped. Release item F."""

from __future__ import annotations

import threading
import time

import pytest

from igrus.core.jobs import Jobs
from igrus.core.tools import ToolError
from test_hands import FakeDesktop, FakeWeb


def test_work_runs_elsewhere_and_the_answer_comes_back_here(qapp, wait_for):
    jobs, seen = Jobs(), []
    jobs.start(lambda: threading.current_thread(),
               lambda worker: seen.append((worker, threading.current_thread())), pytest.fail)
    wait_for(lambda: seen)
    assert seen[0][0] is not threading.main_thread() and seen[0][1] is threading.main_thread()
    assert jobs.active == 0


@pytest.mark.parametrize("error, text", [(ToolError("no such tab"), "no such tab"), (ValueError("x"), "went wrong")])
def test_a_failure_is_reported_not_raised(qapp, wait_for, error, text):
    jobs, seen = Jobs(), []

    def work():
        raise error

    jobs.start(work, pytest.fail, seen.append)
    wait_for(lambda: seen)
    assert text in seen[0]


def test_timeout_and_cancel_ignore_the_late_result(qapp, wait_for):
    jobs, release, done, failed = Jobs(), threading.Event(), [], []
    jobs.start(lambda: release.wait(5), done.append, failed.append, timeout=0.1)
    wait_for(lambda: failed)
    assert "too long" in failed[0]
    number = jobs.start(lambda: release.wait(5), done.append, failed.append)
    jobs.cancel(number)
    jobs.start(lambda: release.wait(5), done.append, failed.append)
    jobs.cancel_all()
    release.set()
    end = time.monotonic() + 0.3
    while time.monotonic() < end:
        qapp.processEvents()
    assert done == [] and len(failed) == 1 and jobs.active == 0


class SlowWeb(FakeWeb):
    release: threading.Event

    def tabs(self, found):
        self.release.wait(10)
        return super().tabs(found)


@pytest.fixture
def slow(controller):
    controller.jobs.inline = False
    controller.hands.system = FakeDesktop()
    web = controller.hands.web = SlowWeb(controller.hands.system)
    web.release = threading.Event()
    yield web
    web.release.set()


def test_reading_tabs_does_not_hold_up_the_window(controller, slow, wait_for):
    started = time.monotonic()
    controller.send("close the news tab")
    assert time.monotonic() - started < 1 and controller.cancel is not None  # shown as working
    slow.release.set()
    wait_for(lambda: controller.hands.pending is not None)
    assert controller.cancel is None


def test_stop_drops_the_result_and_asks_nothing(controller, slow, wait_for, qapp):
    controller.send("close the news tab")
    controller.user_stop()
    slow.release.set()
    wait_for(lambda: controller.jobs.active == 0)
    qapp.processEvents()
    assert controller.cancel is None and controller.hands.pending is None


def test_a_newer_request_drops_the_older_one(controller, slow, wait_for, qapp):
    controller.send("close the news tab")
    controller.send("what time is it")
    slow.release.set()
    end = time.monotonic() + 0.3
    while time.monotonic() < end:
        qapp.processEvents()
    assert controller.hands.pending is None and "It is" in controller.conversation.history[-1]["content"]


def test_quitting_while_a_job_runs_is_safe(controller, slow, qapp):
    controller.send("close the news tab")
    controller.shutdown()
    assert controller.jobs.active == 0
    slow.release.set()
    end = time.monotonic() + 0.3
    while time.monotonic() < end:
        qapp.processEvents()
    assert controller.hands.pending is None


@pytest.mark.parametrize("answer, reminders", [("no", 0), ("yes", 1)])
def test_a_task_waits_for_background_steps(controller, slow, wait_for, answer, reminders):
    controller.send("close the news tab and then remind me tomorrow at 5 pm to follow up")
    wait_for(lambda: controller.chain.active and controller.cancel is not None)
    assert controller.assistant.store.reminders() == []
    slow.release.set()
    wait_for(lambda: controller.hands.pending is not None, 10)
    assert controller.assistant.store.reminders() == []
    controller.send(answer)
    wait_for(lambda: not controller.chain.active, 10)
    assert len(controller.assistant.store.reminders()) == reminders
