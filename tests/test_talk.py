"""Longer turns, back-and-forth conversation, lookup and weather. No internet or microphone."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from types import SimpleNamespace

import numpy as np
import pytest

from igrus.online import web
from igrus.online.news import Story
from igrus.voice import listen_worker as lw

from test_voice import FakeListener, LOUD, QUIET, make_worker, names

NOW = datetime(2026, 11, 27, 12, tzinfo=timezone.utc)
SOFT = np.full(lw.BLOCK, 0.009, np.float32)


def run(endpointer, blocks):
    for n, block in enumerate(blocks):
        if endpointer.feed(block):
            return n
    return None


def test_thinking_pauses_do_not_cut_you_off():
    # speak, pause 2 seconds, speak again
    blocks = [LOUD] * 10 + [QUIET] * 20 + [LOUD] * 10
    assert run(lw.Endpointer(), blocks) is None


def test_long_speech_is_allowed_and_waiting_does_not_count():
    endpointer = lw.Endpointer()
    assert run(endpointer, [QUIET] * 60 + [LOUD] * 600) is None  # 6 s wait, 60 s of talking


def test_soft_words_mid_sentence_still_count():
    endpointer = lw.Endpointer()
    assert run(endpointer, [LOUD] * 5 + [SOFT] * 60) is None


def test_detector_decides_not_loudness():
    # Speech quieter than room noise would be ignored by a loudness rule.
    endpointer = lw.Endpointer(is_speech=lambda block, speaking: block[0] == QUIET[0] + 0.001)
    voice = np.full(lw.BLOCK, 0.001, np.float32)
    assert run(endpointer, [voice] * 100) is None and endpointer.speaking


def test_a_single_word_gets_extra_time():
    assert run(lw.Endpointer(), [LOUD] * 5 + [QUIET] * 40) is None  # 4 s of silence
    assert run(lw.Endpointer(), [LOUD] * 20 + [QUIET] * 40) is not None


def listening_worker(transcript):
    worker, events = make_worker()
    worker.args = SimpleNamespace(microphone="", pause=3.0, max_length=90.0)
    calls = []

    def transcribe(audio):
        calls.append(len(audio))
        return transcript

    worker.recogniser = SimpleNamespace(transcribe=transcribe)
    worker._handle({"cmd": "listen"})
    worker._step()
    return worker, events, calls


def talk(worker, blocks):
    for block in blocks:
        if worker.endpointer is None:
            return
        worker._listen(block)
        if worker.draft is not None:
            worker.draft.thread.join()


def test_transcription_happens_during_the_pause_and_only_once():
    worker, events, calls = listening_worker("tell me about routing.")
    talk(worker, [LOUD] * 15 + [QUIET] * 40)
    assert events[-1] == {"event": "transcript", "text": "tell me about routing."} and len(calls) == 1


def test_a_clear_question_ends_sooner_than_a_statement():
    for transcript, expected in (("what is the weather in Pune?", "question"), ("so I was saying", "pause")):
        worker, events, calls = listening_worker(transcript)
        blocks = 0
        while worker.endpointer is not None:
            talk(worker, [LOUD if blocks < 15 else QUIET])
            blocks += 1
        assert next(e for e in events if e["event"] == "turn")["reason"] == expected
        assert (blocks - 15) * 0.1 == pytest.approx(1.9 if expected == "question" else 3.0, abs=0.15)


def test_speaking_again_discards_the_early_transcript():
    worker, events, calls = listening_worker("done.")
    talk(worker, [LOUD] * 15 + [QUIET] * 12 + [LOUD] * 5 + [QUIET] * 40)
    assert len(calls) == 2 and calls[1] > calls[0]


def test_noise_is_not_turned_into_a_request():
    worker, events, calls = listening_worker("show me Tesla stock")
    for _ in range(3):
        worker.endpointer.feed(np.full(lw.BLOCK, 0.003, np.float32))
    worker.endpointer.speaking, worker.endpointer.voiced = True, 0.2
    worker._finish("done", "button")
    assert events[-1] == {"event": "no_speech"} and calls == []


def test_finish_command_transcribes_what_was_said():
    worker, events = make_worker()
    worker.args = SimpleNamespace(microphone="", pause=2.5, max_length=90.0)
    worker._handle({"cmd": "listen"})
    for _ in range(5):
        worker.endpointer.feed(LOUD)
    worker._handle({"cmd": "finish"})
    assert names(events)[-1] == "transcript" and worker.endpointer is None
    assert next(e for e in events if e["event"] == "turn")["reason"] == "button"


@pytest.fixture
def voiced(controller):
    listener = FakeListener()
    controller.listener = listener
    return controller, listener


def say(controller, text):
    for kind in ("listening", "transcribing"):
        controller._on_voice_event({"event": kind})
    controller._on_voice_event({"event": "transcript", "text": text})


def test_listens_again_after_answering_a_spoken_request(voiced, wait_for, qapp):
    controller, listener = voiced
    say(controller, "hello there")
    wait_for(lambda: controller.cancel is None)
    assert listener.count("listen") == 0  # not while still speaking
    controller.speech.pending_done()
    qapp.processEvents()
    assert listener.count("listen") == 1
    controller._on_voice_event({"event": "listening"})
    controller._on_voice_event({"event": "no_speech"})
    assert controller.cards.get("mic") is None  # silence just ends the conversation


def test_conversation_continues_with_the_real_speech_engine(voiced, wait_for):
    import sys

    from igrus.voice.tts import SpeechEngine

    controller, listener = voiced
    script = "import sys\nprint('READY', flush=True)\nfor line in sys.stdin: print('OK', flush=True)"
    controller.speech = SpeechEngine(command=[sys.executable, "-c", script])
    say(controller, "hello there")
    wait_for(lambda: listener.count("listen") == 1, timeout=10)
    controller.speech.shutdown()


def test_typed_requests_do_not_open_the_microphone(voiced, wait_for):
    controller, listener = voiced
    controller.send("hello")
    wait_for(lambda: controller.cancel is None)
    assert listener.count("listen") == 0


def test_goodbye_ends_the_conversation(voiced, fake_ollama):
    controller, listener = voiced
    say(controller, "that's all")
    assert fake_ollama.requests == [] and listener.count("listen") == 0
    assert "Very well" in controller.speech.said[-1]


@pytest.mark.parametrize("how", ["talk", "hotkey"])
def test_interrupting_speech_listens_at_once_without_greeting(voiced, how):
    controller, listener = voiced
    controller._on_speech_state(True)
    assert controller.panel.talk.text() == "Interrupt"
    stopped = controller.speech.stopped
    controller.talk() if how == "talk" else controller.activate("hotkey")
    assert controller.speech.stopped > stopped and listener.count("listen") == 1
    assert controller.speech.said == []  # no greeting in the middle of a conversation


def test_talk_button_while_listening_means_done(voiced):
    controller, listener = voiced
    controller._on_voice_event({"event": "listening"})
    controller.talk()
    assert listener.count("finish") == 1 and listener.count("cancel") == 0


@pytest.mark.parametrize("text", [
    "Who won the cricket match yesterday?", "what is the latest iPhone", "search for electric cars in India",
    "who is the current prime minister of Japan", "Can you tell me the live score of India versus Japan",
    "give me news about cricket",
])
def test_current_questions_are_looked_up(text):
    assert web.detect_search(text)


@pytest.mark.parametrize("text", [
    "explain what a black hole is", "how are you today", "what did I say yesterday",
    "can you help me with my homework today", "hello", "tell me a joke",
])
def test_private_and_timeless_questions_stay_on_the_laptop(text):
    assert web.detect_search(text) is None


@pytest.mark.parametrize("text,city", [
    ("What's the weather in Bengaluru today?", "bengaluru"), ("will it rain tomorrow", ""),
    ("temperature in New Delhi right now", "new delhi"), ("what is the temperature of my cpu", None),
    ("explain black holes", None),
    ("Yeah, so I was saying that today was a very rainy day. So, can you show me like how much how much did it "
     "rain today in Bangalore like how much of it it was", "bangalore"),
    ("how hot is it in Delhi", "delhi"), ("the rain in the story was sad", None),
])
def test_weather_detection(text, city):
    assert web.detect_weather(text) == city


def fake_download(url: str) -> bytes:
    if "news.google" in url:
        stamp = format_datetime(NOW - timedelta(hours=2))
        return (f"<rss><channel><item><title>India win by 5 runs - Cricbuzz</title><link>https://x/1</link>"
                f"<pubDate>{stamp}</pubDate></item></channel></rss>").encode()
    if "wikipedia" in url:
        return json.dumps({"query": {"pages": {"1": {
            "index": 1, "title": "Cricket", "extract": "A bat and ball game.", "fullurl": "https://w/1",
            "touched": "2026-11-01T00:00:00Z"}}}}).encode()
    if "geocoding" in url:
        return b'{"results":[{"name":"Pune","country":"India","latitude":1,"longitude":2}]}'
    return json.dumps({
        "current": {"temperature_2m": 22.8, "apparent_temperature": 24.6, "relative_humidity_2m": 81, "weather_code": 3},
        "daily": {"precipitation_sum": [4.2, 0.0], "temperature_2m_max": [28.5, 28.3], "temperature_2m_min": [20.2, 19.1],
                  "precipitation_probability_max": [53, 38], "weather_code": [51, 3]},
    }).encode()


def test_search_and_weather_results():
    stories, failed = web.search("match", fake_download, now=NOW)
    assert [(s.title, s.source) for s in stories] == [("India win by 5 runs", "Cricbuzz"), ("Cricket", "Wikipedia")]
    assert failed == []
    report = web.weather("pune", fake_download)
    assert "estimated at 4.2 millimetres" in report
    assert "Pune, India it is 23 degrees and overcast" in report and "53 percent chance of rain" in report


def test_the_right_city_is_chosen():
    asked = []

    def download(url):
        if "geocoding" in url:
            asked.append(url)
            return json.dumps({"results": [
                {"name": "Smalltown", "country": "Elsewhere", "latitude": 0, "longitude": 0, "population": 500},
                {"name": "Bengaluru", "country": "India", "latitude": 1, "longitude": 2, "population": 8000000},
            ]}).encode()
        return fake_download(url)

    assert "Bengaluru, India" in web.weather("bangalore", download)
    assert "name=Bengaluru" in asked[0]


def test_offline_lookup_is_reported():
    def offline(url):
        raise OSError("down")

    with pytest.raises(web.LookupFailed, match="internet"):
        web.search("x", offline)
    with pytest.raises(web.LookupFailed, match="internet"):
        web.weather("x", offline)


def test_general_news_question_is_not_mistaken_for_a_topic():
    assert not web.asks_about_topic("What is going on in the world right now?")
    assert web.asks_about_topic("give me news about cricket")


def test_lookup_answers_from_sources(controller, wait_for, fake_ollama):
    story = Story("India win by 5 runs", "", "https://x/1", NOW, "Cricbuzz", "search")
    controller.fetch_search = lambda query: ([story], [])
    controller.send("Who won the match yesterday?")
    wait_for(lambda: controller.cancel is None)
    system = fake_ollama.requests[-1]["messages"][0]["content"]
    assert "India win by 5 runs" in system and "Do not guess" in system
    assert controller.cards.get("story-1") is not None


def test_weather_asks_for_a_city_then_remembers_home(controller, wait_for, fake_ollama):
    controller.fetch_weather = lambda city: f"Weather for {city}."
    controller.send("what's the weather")
    assert "Which city" in controller.speech.said[-1]
    controller.send("my city is Pune")
    controller.send("what's the weather")
    wait_for(lambda: controller.cancel is None)
    assert controller.speech.said[-1] == "Weather for Pune." and fake_ollama.requests == []
