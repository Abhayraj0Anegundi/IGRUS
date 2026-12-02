"""Interface behaviour: activation, replies, failures, recovery, cards, shutdown."""

from __future__ import annotations

from igrus import ACTIVATION_RESPONSE, diagnostics
from igrus.ui.cards import NotificationCenter, Notice
from igrus.ui.orb import State


def test_startup_and_shutdown(controller, qapp):
    controller.start(background=False)
    qapp.processEvents()
    assert controller.orb.isVisible() and controller.panel.isVisible()
    controller.shutdown()
    controller.shutdown()  # safe to repeat
    assert not controller.orb.isVisible() and not controller.panel.isVisible()


def test_background_start_keeps_windows_hidden(controller, qapp):
    controller.start(background=True)
    qapp.processEvents()
    assert not controller.orb.isVisible() and not controller.panel.isVisible()


def test_activation(controller, qapp):
    controller.activate("test wake event")
    qapp.processEvents()
    assert controller.panel.isVisible()
    assert controller.speech.said == [ACTIVATION_RESPONSE]
    assert controller.current_state() is State.AWAITING


def test_muted_voice_says_nothing(controller):
    controller.set_voice(False)
    controller.activate("test")
    assert controller.speech.said == []


def test_reply_is_streamed_spoken_and_saved(controller, wait_for, fake_ollama):
    controller.send("hello")
    wait_for(lambda: controller.cancel is None)
    assert controller.speech.said == ["Hello, master."]
    assert [m["content"] for m in controller.store.recent()] == ["hello", "Hello, master."]
    assert not controller.panel.busy
    # A follow-up question carries the earlier turn with it.
    controller.send("and again")
    wait_for(lambda: controller.cancel is None)
    sent = [m["content"] for m in fake_ollama.requests[-1]["messages"]][1:]
    assert sent == ["hello", "Hello, master.", "and again"]


def test_gpu_failure_falls_back_to_cpu(controller, wait_for, fake_ollama):
    fake_ollama.mode = "cpu_only_ok"
    controller.send("hello")
    wait_for(lambda: controller.cancel is None)
    assert controller.gpu_broken
    assert [r["options"].get("num_gpu") for r in fake_ollama.requests] == [None, 0]
    assert controller.cards.get("gpu") is not None
    assert controller.store.count() == 2


def test_failure_on_both_gpu_and_cpu_stops_after_one_retry(controller, wait_for, fake_ollama):
    fake_ollama.mode = "gpu_crash"
    controller.send("hello")
    wait_for(lambda: controller.cancel is None)
    assert len(fake_ollama.requests) == 2
    assert controller.cards.get("request") is not None
    assert controller.store.count() == 0


def test_empty_reply_is_not_reported_as_success(controller, wait_for, fake_ollama):
    fake_ollama.mode = "empty"
    controller.send("hello")
    wait_for(lambda: controller.cancel is None)
    assert controller.cards.get("request") is not None
    assert controller.store.count() == 0


def test_stop_abandons_a_slow_reply(controller, wait_for, fake_ollama):
    fake_ollama.mode = "hang"
    controller.send("hello")
    wait_for(lambda: len(fake_ollama.requests) == 1)
    controller.stop()
    assert controller.cancel is None and not controller.panel.busy
    assert controller.cards.get("request") is None


def test_outage_is_announced_once_then_recovery(controller, qapp):
    down = [diagnostics.Status("Local AI runtime", diagnostics.ERROR, "unreachable")]
    up = [diagnostics.Status("Local AI runtime", diagnostics.OK, "fine")]
    controller._on_health(down, [])
    card = controller.cards.get("ai")
    controller._on_health(down, [])
    assert controller.cards.get("ai") is card and card.notice.persistent
    assert controller.current_state() is State.OFFLINE
    controller._on_health(up, ["llama3.1:8b"])
    assert controller.cards.get("ai").notice.title == "Local AI restored"
    assert controller.current_state() is State.IDLE


def test_health_check_runs_in_background(controller, wait_for):
    controller.check_health()
    wait_for(lambda: controller.ai_ok is True)
    assert controller.models == ["llama3.1:8b"]


def test_history_deletion(controller, wait_for):
    controller.send("hello")
    wait_for(lambda: controller.cancel is None)
    controller.erase_history()
    assert controller.store.count() == 0 and controller.conversation.history == []


def test_diagnostics_lists_every_component(controller):
    names = {s.component for s in controller.all_statuses()}
    assert {"Wake-word engine", "Microphone", "Speech recognition", "Local AI runtime", "Text-to-speech",
            "Memory database", "Internet", "Tool execution"} <= names


def test_cards_dismiss_replace_queue_and_actions(qapp, wait_for):
    center = NotificationCenter()
    for i in range(6):
        center.show(Notice("t", "m", key=str(i), persistent=True))
    assert len(center.visible) == 4 and len(center.waiting) == 2
    center.get("0").close_button.click()
    assert center.get("0") is None and len(center.visible) == 4
    tops = [card.y() for card in center.visible]
    assert tops == sorted(tops)

    center.clear()
    clicked = []
    center.show(Notice("a", "b", key="k", details="more", actions=[("Go", lambda: clicked.append(1))]))
    card = center.get("k")
    height = card.height()
    card.toggle_details()
    assert card.height() > height
    card.action_buttons[0].click()
    assert clicked == [1] and center.get("k") is None


def test_new_results_are_not_stuck_behind_passing_cards(qapp):
    center = NotificationCenter()
    center.show(Notice("keep", "m", key="reminder-1", persistent=True))
    for name in ("weather", "reply", "autostart"):
        center.show(Notice(name, "m", key=name))
    center.show(Notice("news", "m", key="story-1"))
    assert center.get("story-1") is not None and center.get("reminder-1") is not None
    assert center.get("weather") is None
    center.show(Notice("on", "m", key="wake"))  # a minor notice displaces nothing
    assert center.get("story-1") is not None and center.get("wake") is None
    center.clear()


def test_card_persistence_rules(qapp, wait_for):
    assert Notice("e", "m", kind="error").persistent
    assert Notice("p", "m", kind="permission").persistent
    assert not Notice("s", "m", kind="success").persistent
    center = NotificationCenter()
    center.show(Notice("s", "m", key="s", timeout_ms=50))
    wait_for(lambda: center.get("s") is None)
