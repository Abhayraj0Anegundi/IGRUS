"""The answer about opening IGRUS again is fixed, because a wrong one leaves the user stuck."""

from __future__ import annotations

import pytest


@pytest.mark.parametrize("said", [
    "if I just quit IGRUS how can I access you again", "how do I open you after closing", "how to start igrus",
])
def test_the_answer_is_true_and_not_from_the_model(controller, fake_ollama, said):
    controller.send(said)
    answer = controller.conversation.history[-1]["content"]
    assert "cannot hear you" in answer and "desktop" in answer and fake_ollama.requests == []


def test_open_igrus_while_running_shows_the_panel(controller, fake_ollama):
    controller.send("open IGRUS")
    assert "already open" in controller.conversation.history[-1]["content"] and fake_ollama.requests == []


def test_opening_again_brings_back_a_lost_orb(controller):
    controller.orb.move(-5000, -5000)
    controller.activate("second launch")
    screen = controller.orb.screen().availableGeometry()
    assert controller.orb.isVisible() and screen.contains(controller.orb.frameGeometry())


def test_only_one_copy_can_start(qapp, tmp_path):
    from igrus.app import claim_instance

    first = claim_instance(tmp_path / "igrus.lock")
    assert first is not None and claim_instance(tmp_path / "igrus.lock") is None
    first.unlock()
    assert claim_instance(tmp_path / "igrus.lock") is not None
