"""Voice input: endpointing, the microphone state machine, process recovery and app flow.

No real microphone, model or speaker is used.
"""

from __future__ import annotations

import sys
import time
from types import SimpleNamespace

import numpy as np
import pytest

from igrus import ACTIVATION_RESPONSE
from igrus.ui.orb import State
from igrus.voice import listen_worker as lw
from igrus.voice.listener import MAX_RESTARTS, Listener
from igrus.voice.tts import SpeechEngine

QUIET = np.zeros(lw.BLOCK, np.float32)
LOUD = np.full(lw.BLOCK, 0.2, np.float32)


def run_endpointer(blocks):
    endpointer = lw.Endpointer()
    for block in blocks:
        result = endpointer.feed(block)
        if result:
            return result, endpointer
    return None, endpointer


def test_endpointer_stops_after_speech_then_silence():
    result, endpointer = run_endpointer([QUIET] * 5 + [LOUD] * 15 + [QUIET] * 35)
    assert result == "done" and len(endpointer.audio()) >= 10 * lw.BLOCK


def test_endpointer_gives_up_on_silence():
    assert run_endpointer([QUIET] * 200)[0] == "timeout"


def test_endpointer_has_a_maximum_length():
    assert run_endpointer([LOUD] * 1000)[0] == "done"


@pytest.mark.parametrize("text", ["Rise, IGRUS.", "Arise, Igrus.", "rise igris", "Rise, Egress!", "Hey, rise IGRUS"])
def test_wake_phrase_spellings_are_accepted(text):
    assert lw.is_wake_phrase(text)


@pytest.mark.parametrize("text", [
    "IGRUS", "Open the egress door.", "IGRUS is here.", "Rise and shine.", "Nice dress.", "",
    "I told them to rise IGRUS yesterday evening",
])
def test_other_speech_does_not_wake(text):
    assert not lw.is_wake_phrase(text)


# What the unhinted pass wrote for the owner's real "Rise, IGRUS" recordings.
@pytest.mark.parametrize("text", [
    "Guys, big gris.", "Arise, Igrus.", "lies egress", "Ra'is Igris", "Rise, Igris.", "Rise, Egress!",
    "Rise Igris", "Nice, Igris.", "Rise Iglis.", "VIVE IGRID", "Rise Igrat.",
])
def test_second_look_accepts_what_was_really_heard(text):
    assert lw.sounds_like_name(text)


@pytest.mark.parametrize("text", [
    "Yes, it is.", "Right if it is", "I think it is", "Five degrees.", "He agrees.", "That is gross.",
    "Cut the grass.", "", "Rise and shine.", "Why is it so easy?", "Life is high.", "Right, guys.", "I agree.",
    "Clean the glass.",
])
def test_second_look_rejects_ordinary_speech(text):
    assert not lw.sounds_like_name(text)


def test_a_hinted_match_alone_does_not_wake():
    wake, calls = phrase_wake("Rise, IGRUS.", plain="Yes, it is.")
    assert not any(wake.feed(b) for b in [QUIET] * 10 + [LOUD] * 12 + [QUIET] * 20)
    assert len(calls) == 1


def phrase_wake(heard, plain="Rise, Igris."):
    calls = []

    def transcribe_wake(audio):
        calls.append(len(audio) / lw.RATE)
        return heard

    detector = lambda block, speaking: block[0] > 0.1
    recogniser = SimpleNamespace(transcribe_wake=transcribe_wake, transcribe_plain=lambda audio: plain)
    return lw.PhraseWake(detector, recogniser), calls


def test_wake_checks_a_short_utterance_once():
    wake, calls = phrase_wake("Rise, IGRUS.")
    results = [wake.feed(b) for b in [QUIET] * 20 + [LOUD] * 12 + [QUIET] * 20]
    assert results.count(True) == 1 and len(calls) == 1 and calls[0] < 2.5


def test_wake_ignores_long_talk_and_clicks_without_transcribing():
    wake, calls = phrase_wake("Rise, IGRUS.")
    for block in [LOUD] * 100 + [QUIET] * 10 + [LOUD] + [QUIET] * 20:
        assert not wake.feed(block)
    assert calls == []


class FakeStream:
    opened = 0

    def __init__(self, fail=False, **kwargs):
        if fail:
            raise OSError("no device")
        FakeStream.opened += 1
        self.closed = False

    def start(self):
        pass

    def abort(self):
        pass

    def close(self):
        self.closed = True


def make_worker(fail=False):
    events = []
    worker = lw.Worker(SimpleNamespace(microphone="", pause=2.5, max_length=90.0), lambda **m: events.append(m))
    worker.sd = SimpleNamespace(
        _terminate=lambda: None, _initialize=lambda: None, default=SimpleNamespace(device=(0, 0)),
        InputStream=lambda **kw: FakeStream(fail=fail, **kw), query_devices=lambda *a: {"name": "Fake mic"},
    )
    worker.recogniser = SimpleNamespace(transcribe=lambda audio: "open the folder")
    worker.wake = SimpleNamespace(feed=lambda block: block[0] > 0.5, reset=lambda: None)
    return worker, events


def feed(worker, blocks):
    for block in blocks:
        worker.audio.put(block)
        worker._step()


def names(events):
    return [e["event"] for e in events if e["event"] != "level"]


def test_microphone_stays_closed_until_needed():
    worker, events = make_worker()
    assert not worker._wants_microphone() and worker.stream is None
    worker._handle({"cmd": "listen"})
    feed(worker, [LOUD])
    assert worker.stream is not None


def test_listen_transcribes_and_closes_microphone():
    worker, events = make_worker()
    worker._handle({"cmd": "listen"})
    worker._step()  # opens the stream
    for block in [LOUD] * 15 + [QUIET] * 35:
        if worker.endpointer is None:
            break
        feed(worker, [block])
    assert worker.stream is None
    assert names(events)[-3:] == ["transcribing", "mic", "transcript"] or "transcript" in names(events)
    assert events[-1] == {"event": "transcript", "text": "open the folder"}


def test_wake_word_detected_and_ignored_while_paused():
    wake_block = np.full(lw.BLOCK, 0.9, np.float32)
    worker, events = make_worker()
    worker._handle({"cmd": "wake", "enabled": True})
    worker._step()
    worker._handle({"cmd": "pause", "paused": True})
    feed(worker, [wake_block])
    assert "wake" not in names(events)
    worker._handle({"cmd": "pause", "paused": False})
    feed(worker, [wake_block])
    assert names(events).count("wake") == 1


def test_mute_blocks_listening_and_wake():
    worker, events = make_worker()
    worker._handle({"cmd": "wake", "enabled": True})
    worker._handle({"cmd": "mute", "muted": True})
    assert not worker._wants_microphone()
    worker._handle({"cmd": "listen"})
    assert worker.endpointer is None and events[-1]["event"] == "error"


def test_broken_microphone_is_retried_a_limited_number_of_times():
    worker, events = make_worker(fail=True)
    worker._handle({"cmd": "wake", "enabled": True})
    for _ in range(10):
        worker.retry_at = 0
        if not worker._wants_microphone():
            break
        worker._step()
    assert worker.mic_failures == 3 and not worker._wants_microphone()
    assert names(events).count("error") == 1


def until(condition, timeout=8.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("timed out")


def test_graphics_recognition_falls_back_to_the_small_model():
    class Model:
        def __init__(self, fail):
            self.fail = fail

        def transcribe(self, audio, **kwargs):
            if self.fail:
                raise RuntimeError("CUDA out of memory")
            return [SimpleNamespace(text="from the small model", no_speech_prob=0.0)], None

    recogniser = lw.Recogniser.__new__(lw.Recogniser)
    recogniser.lock = __import__("threading").Lock()
    recogniser.model, recogniser.accurate = Model(False), Model(True)
    assert recogniser.transcribe(np.zeros(1600, np.float32)) == "from the small model"
    assert recogniser.accurate is None and "memory" in recogniser.accurate_problem


def test_voice_choice_and_backup(tmp_path):
    from igrus.app import voice_commands
    from igrus.config import Settings

    settings = Settings(models_dir=str(tmp_path / "models"))
    assert voice_commands(settings) == (None, None)  # nothing downloaded: Windows voice
    folder = tmp_path / "models" / "kokoro"
    folder.mkdir(parents=True)
    for name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        (folder / name).write_bytes(b"x")
    preferred, backup = voice_commands(settings)
    assert any("kokoro_worker.py" in part for part in preferred) and "powershell.exe" in backup


def test_crashing_listener_restarts_then_gives_up():
    events = []
    listener = Listener([sys.executable, "-c", "raise SystemExit(3)"], events.append)
    listener.start()
    until(lambda: any(e == {"event": "stopped", "restarting": False} for e in events))
    time.sleep(0.3)
    assert [e["restarting"] for e in events] == [True] * MAX_RESTARTS + [False]
    listener.shutdown()


def test_missing_listener_program_is_reported():
    events = []
    Listener(["definitely-not-a-program"], events.append).start()
    assert events[0]["event"] == "error" and events[0]["fatal"]


def test_failed_natural_voice_falls_back():
    broken = [sys.executable, "-c", "print('FAIL no model', flush=True)"]
    working = [sys.executable, "-c", "import sys\nprint('READY',flush=True)\nfor l in sys.stdin: print('OK',flush=True)"]
    errors, done = [], []
    engine = SpeechEngine(command=broken, fallback_command=working, on_error=errors.append)
    assert engine.say("hello", lambda: done.append(1))
    until(lambda: done)
    assert engine.using_fallback and engine.available and engine.last_error is None and len(errors) == 1
    engine.shutdown()


class FakeListener:
    def __init__(self):
        self.calls = []
        self.ready = True
        self.muted = self.wake_enabled = False

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, *args))

    def count(self, name):
        return sum(1 for c in self.calls if c[0] == name)


@pytest.fixture
def voiced(controller):
    listener = FakeListener()
    controller.listener = listener
    controller.panel.talk.clicked.connect(lambda: None)
    controller.mute_action = controller.wake_action = SimpleNamespace(setChecked=lambda value: None)
    return controller, listener


def test_listening_starts_only_after_the_greeting(voiced, qapp):
    controller, listener = voiced
    controller.activate("test")
    assert controller.speech.said == [ACTIVATION_RESPONSE] and listener.count("listen") == 0
    controller.speech.pending_done()
    qapp.processEvents()
    assert listener.count("listen") == 1


def test_stop_during_greeting_means_no_listening(voiced, qapp):
    controller, listener = voiced
    controller.activate("test")
    done = controller.speech.pending_done
    controller.stop()
    done()
    qapp.processEvents()
    assert listener.count("listen") == 0


def test_with_voice_off_listening_starts_at_once(voiced):
    controller, listener = voiced
    controller.settings.voice_enabled = False
    controller.activate("test")
    assert listener.count("listen") == 1 and controller.speech.said == []


def test_transcript_is_sent_as_a_request(voiced, wait_for, fake_ollama):
    controller, listener = voiced
    for kind in ("listening", "transcribing"):
        controller._on_voice_event({"event": kind})
    controller._on_voice_event({"event": "transcript", "text": "hello there"})
    wait_for(lambda: controller.cancel is None)
    assert fake_ollama.requests[-1]["messages"][-1]["content"] == "hello there"


def test_cancelled_speech_is_never_sent(voiced, fake_ollama):
    controller, listener = voiced
    controller._on_voice_event({"event": "listening"})
    controller._on_voice_event({"event": "transcribing"})
    controller.cancel_listening()
    controller._on_voice_event({"event": "transcript", "text": "delete everything"})
    assert fake_ollama.requests == []


def test_wake_event_activates(voiced):
    controller, listener = voiced
    controller._on_voice_event({"event": "wake"})
    assert controller.speech.said == [ACTIVATION_RESPONSE]


def test_recognition_failure_offers_retry_and_typing(voiced):
    controller, listener = voiced
    controller._on_voice_event({"event": "listening"})
    assert controller.current_state() is State.LISTENING
    controller._on_voice_event({"event": "error", "message": "model failed"})
    card = controller.cards.get("mic")
    assert card.action_buttons[0].text() == "Try again" and controller.current_state() is not State.LISTENING
    assert controller.panel.input.isEnabled()


def test_mute_cancels_and_is_remembered(voiced):
    controller, listener = voiced
    controller._on_voice_event({"event": "listening"})
    controller.set_mic_muted(True)
    assert controller.settings.mic_muted and ("set_muted", True) in listener.calls
    controller.talk()
    assert listener.count("listen") == 0 and controller.cards.get("mic") is not None
