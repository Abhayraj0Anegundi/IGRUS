"""Summaries that use earlier results, and optional video results. No real key or internet."""

from __future__ import annotations

import json

import pytest

from igrus.core import chains
from igrus.core.tools import ToolError
from igrus.online import videos


def test_a_later_step_uses_earlier_results(controller, wait_for, fake_ollama):
    controller.fetch_weather = lambda city: f"It is sunny in {city}, 31 degrees."
    controller.send("check the weather in Pune and then summarise what you found")
    assert chains.split("check the weather in Pune and then summarise what you found")
    wait_for(lambda: not controller.chain.active and controller.cancel is None, 20)
    system = fake_ollama.requests[-1]["messages"][0]["content"]
    assert "31 degrees" in system and "check the weather in Pune" in system


def test_plan_with_several_lookups_ends_with_a_summary(controller, wait_for):
    started, read_only = [], []
    controller.chain.start = lambda steps, spoken, lookups: started.extend(steps) or read_only.extend(lookups)
    controller.proposed_plan = ["search for routing", "how is my laptop"]
    controller._start_plan()
    assert started[-1] == "summarise what you found" and read_only == [0, 1]


def reply(*ids):
    return json.dumps({"items": [{"id": {"videoId": i}, "snippet": {
        "title": "Robots &amp; arms", "channelTitle": "Lab", "description": "d",
        "thumbnails": {"medium": {"url": "https://i.ytimg.com/vi/x/m.jpg"}}}} for i in ids]}).encode()


def test_video_results_are_parsed_and_the_key_never_leaks():
    seen = []
    found = videos.search("robot", "SECRETKEY", lambda url: seen.append(url) or reply("abc123", "bad id!"))
    assert [v.link for v in found] == ["https://www.youtube.com/watch?v=abc123"] and found[0].title == "Robots & arms"

    def refuse(url):
        error = OSError(url)
        error.code = 403
        raise error

    with pytest.raises(ToolError) as failure:
        videos.search("robot", "SECRETKEY", refuse)
    assert "SECRETKEY" not in str(failure.value) and failure.value.__cause__ is None
    with pytest.raises(ToolError, match="no videos"):
        videos.search("robot", "k", lambda url: b'{"items": []}')


def test_without_a_key_only_the_search_card_appears(controller):
    controller._offer_videos("robot arm")
    assert controller.cards.get("videos") is not None and controller.cards.get("video-1") is None


def test_with_a_key_video_cards_replace_it(controller, wait_for, monkeypatch):
    monkeypatch.setenv("IGRUS_YOUTUBE_API_KEY", "k")
    controller.fetch_videos = lambda query, key: videos.search(query, key, lambda url: reply("abc123"))
    controller.fetch_thumbnail = lambda url: b""
    opened = []
    controller.open_url = lambda link: opened.append(link) or True
    controller._offer_videos("robot arm")
    wait_for(lambda: controller.cards.get("video-1") is not None)
    controller.cards.get("video-1").action_buttons[0].click()
    assert opened == ["https://www.youtube.com/watch?v=abc123"]
