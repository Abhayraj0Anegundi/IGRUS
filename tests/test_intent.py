"""Choosing a tool with the model: validation, fallback and flow. The model is faked."""

from __future__ import annotations

import json

import pytest

from igrus.ai import intent


def reply(tool, **values):
    return json.dumps({"tool": tool, "city": "", "company": "", "topic": "", "query": "", **values})


def test_valid_choices():
    assert intent.parse(reply("weather", city="Pune"), "is it wet in Pune") == intent.Plan("weather", city="Pune")
    assert intent.parse(reply("stock", company="Nifty 50 stock"), "pull up nifty fifty").company == "nifty"
    assert intent.parse(reply("news", topic="nonsense"), "catch me up").categories == ["world"]
    assert intent.parse(reply("search", query="match result"), "who won").query == "match result"


@pytest.mark.parametrize("bad", ["", "not json", '{"tool":"delete_files"}', "[1]", "{}"])
def test_unusable_replies_are_rejected(bad):
    assert intent.parse(bad, "hello") is None


def test_invented_names_are_dropped():
    assert intent.parse(reply("weather", city="Paris"), "will it rain today").city == ""
    assert intent.parse(reply("stock", company="Tesla"), "show me a graph").company == ""
    # a follow-up may take the name from the previous request
    assert intent.parse(reply("weather", city="Pune"), "and tomorrow?", "weather in Pune").city == "Pune"


def test_secrets_are_never_searched():
    assert intent.parse(reply("search", query="x"), "search my password is hunter2").tool == "chat"


ROADSTER = ("I said Tesla Roadster, not Tesla Road, Roadster, the car, the new one which is the flying car. "
            "Yeah, can you show me like the pop-ups and videos")


def test_asking_to_see_media_always_searches():
    plan = intent.with_media(intent.Plan("chat"), ROADSTER)
    assert plan.tool == "search" and plan.videos and "Roadster" in plan.query
    assert intent.with_media(intent.Plan("search", query="Tesla Roadster"), ROADSTER).query == "Tesla Roadster"
    assert intent.with_media(intent.Plan("chat"), "explain how video compression works").tool == "chat"


def test_media_request_shows_article_and_video_cards(controller, wait_for, fake_ollama):
    from datetime import datetime, timezone

    from igrus.online.news import Story

    story = Story("Roadster unveiled", "", "https://x/1", datetime.now(timezone.utc), "BBC", "search")
    controller.fetch_search = lambda query: ([story], [])
    opened = []
    controller.open_url = lambda link: opened.append(link) or True
    controller.send(ROADSTER)
    wait_for(lambda: controller.cancel is None)
    assert controller.cards.get("story-1") is not None
    controller.cards.get("videos").action_buttons[0].click()
    assert opened[0].startswith("https://www.youtube.com/results?search_query=")


@pytest.fixture
def smart(controller, fake_ollama):
    controller.settings.smart_intent = True
    return controller, fake_ollama


def test_rambling_sentence_reaches_the_weather_tool(smart, wait_for):
    controller, fake = smart
    fake.reply = [reply("weather", city="Bangalore")]
    asked = []
    controller.fetch_weather = lambda city: asked.append(city) or "It is wet."
    controller.send("so today was very wet, how much came down in Bangalore, like how much of it was it")
    wait_for(lambda: controller.cancel is None and asked)
    assert asked == ["Bangalore"] and controller.speech.said[-1] == "It is wet."
    assert len(fake.requests) == 1 and fake.requests[0]["format"] == intent.SCHEMA
    assert controller.store.count() == 2


def test_chat_choice_gets_a_normal_reply(smart, wait_for):
    controller, fake = smart
    fake.reply = [reply("chat")]
    controller.send("let us talk")
    wait_for(lambda: len(fake.requests) == 2 and controller.cancel is None)
    assert "format" not in fake.requests[1]


def test_unreadable_choice_falls_back_to_rules(smart, wait_for):
    controller, fake = smart  # the fake answers "Hello, master.", which is not JSON
    asked = []
    controller.fetch_weather = lambda city: asked.append(city) or "Fine."
    controller.send("weather in Pune")
    wait_for(lambda: controller.cancel is None and asked)
    assert asked == ["pune"]


def test_stock_without_a_name_asks_once(smart, wait_for):
    controller, fake = smart
    fake.reply = [reply("stock")]
    controller.send("show me some graph")
    wait_for(lambda: controller.cancel is None and controller.speech.said)
    assert "Which company" in controller.speech.said[-1] and not controller.panel.busy


def test_stop_while_choosing(smart, wait_for):
    controller, fake = smart
    fake.mode = "hang"
    controller.send("weather in Pune")
    wait_for(lambda: len(fake.requests) == 1)
    controller.stop()
    assert controller.cancel is None and not controller.panel.busy
