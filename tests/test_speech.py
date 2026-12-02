"""Speech engine isolation and recovery, using a stand-in worker process."""

from __future__ import annotations

import sys
import textwrap
import time

import pytest

from igrus.voice.tts import SentenceBuffer, SpeechEngine, speakable


def worker(body: str) -> list[str]:
    script = "import sys, time\nprint('READY', flush=True)\nfor line in sys.stdin:\n" + textwrap.indent(body, "    ")
    return [sys.executable, "-c", script]


def until(condition, timeout=8.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("timed out")


def test_sentences_are_released_as_they_complete():
    buffer = SentenceBuffer()
    assert buffer.feed("Hello there") == []
    assert buffer.feed(". How are") == ["Hello there."]
    assert buffer.flush() == ["How are"]


def test_markdown_is_not_read_aloud():
    assert speakable("**Bold** [link](http://x.y) ```py\ncode\n```") == "Bold link Code shown on screen."


@pytest.mark.parametrize("text,expected", [
    ("Dr. Rao met Mr. Singh at 5 p.m. in the U.S. embassy.",
     ["Dr. Rao met Mr. Singh at 5 p.m. in the U.S. embassy."]),
    ("Here are two points.\n1. Speed matters.\n2. Quality too.",
     ["Here are two points.", "1. Speed matters.", "2. Quality too."]),
    ("Yes. Sure. I can help, e.g. with routing.", ["Yes. Sure.", "I can help, e.g. with routing."]),
    ("It costs 3.5 lakh. J. K. Rowling wrote it! So do I. Right?",
     ["It costs 3.5 lakh.", "J. K. Rowling wrote it!", "So do I. Right?"]),
])
def test_sentences_are_not_broken_into_fragments(text, expected):
    for size in (1, 7, len(text)):  # however the tokens arrive
        buffer, got = SentenceBuffer(), []
        for i in range(0, len(text), size):
            got += buffer.feed(text[i:i + size])
        got += buffer.flush()
        assert " ".join(got) == " ".join(expected)
        assert all(len(s) >= 5 and not s.endswith(("Dr.", "Mr.", "e.g.")) for s in got)


def test_finished_marker_fires_after_everything_is_spoken():
    # Conversation mode depends on this; it once never fired.
    order = []
    engine = SpeechEngine(command=worker("time.sleep(0.2); print('OK', flush=True)"))
    engine.say("first sentence", lambda: order.append("first"))
    engine.say("second sentence", lambda: order.append("second"))
    assert engine.when_done(lambda: order.append("finished"))
    until(lambda: order[-1:] == ["finished"])
    assert order == ["first", "second", "finished"]
    done = []
    engine.when_done(lambda: done.append(1))  # nothing left to say
    until(lambda: done)
    engine.shutdown()


def test_marker_is_dropped_when_interrupted():
    fired = []
    engine = SpeechEngine(command=worker("time.sleep(30)"))
    engine.say("hello")
    engine.when_done(lambda: fired.append(1))
    until(lambda: engine.ready)
    engine.stop()
    time.sleep(0.5)
    assert fired == []
    engine.shutdown()


def test_later_sentences_are_sent_before_the_first_finishes(tmp_path):
    log = tmp_path / "received.txt"
    script = ("import sys, time\nprint('READY', flush=True)\n"
              "lines = [sys.stdin.readline() for _ in range(3)]\n"
              f"open({str(log)!r}, 'w').write(str(len(lines)))\n"
              "for _ in lines: print('OK', flush=True)\n"
              "sys.stdin.readline()")
    engine = SpeechEngine(command=[sys.executable, "-c", script])
    for text in ("one sentence", "two sentence", "three sentence"):
        engine.say(text)
    until(log.exists)  # impossible if each waited for the previous OK
    engine.shutdown()


def test_speaks_and_reports_state():
    states = []
    engine = SpeechEngine(command=worker("print('OK', flush=True)"), on_state=states.append)
    engine.say("hello")
    until(lambda: states == [True, False])
    assert engine.last_error is None
    engine.shutdown()


def test_repeated_failures_pause_speech_without_looping():
    errors = []
    engine = SpeechEngine(command=worker("sys.exit(1)"), on_error=errors.append)
    for _ in range(6):
        engine.say("hello")
    until(lambda: not engine.available)
    time.sleep(0.3)
    assert len(errors) == 3
    engine.reset()
    assert engine.available
    engine.shutdown()


def test_hung_worker_is_killed():
    errors = []
    engine = SpeechEngine(command=worker("time.sleep(30)"), on_error=errors.append, timeout=1.0)
    engine.say("hello")
    until(lambda: errors)
    engine.shutdown()


def test_stop_interrupts_without_counting_as_failure():
    errors = []
    engine = SpeechEngine(command=worker("time.sleep(30)"), on_error=errors.append)
    engine.say("hello")
    until(lambda: engine.ready)
    engine.stop()
    time.sleep(0.4)
    assert errors == [] and engine.available
    engine.shutdown()
