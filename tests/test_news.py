"""News: intent, parsing, freshness, offline behaviour and follow-ups. No internet is used."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

from igrus.online import news

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


def feed(*items) -> bytes:
    body = "".join(
        f"<item><title>{title}</title><link>{link}</link>"
        f"<description>&lt;p&gt;About {title}&lt;/p&gt;</description>"
        f"<pubDate>{format_datetime(NOW - timedelta(hours=age))}</pubDate></item>"
        for title, age, link in items
    )
    return f"<rss><channel>{body}</channel></rss>".encode()


def stories(count=3):
    return [news.Story(f"Headline {i}", f"Summary {i}", f"https://example.org/{i}", NOW, "BBC", "world")
            for i in range(1, count + 1)]


@pytest.mark.parametrize("text,expected", [
    ("What is going on in the world right now?", ["world"]),
    ("what's happening in the world", ["world"]),
    ("Give me the latest AI news", ["artificial intelligence"]),
    ("any technology and business headlines?", ["technology", "business"]),
    ("news from India", ["india"]),
])
def test_news_requests_are_recognised(text, expected):
    assert news.detect_request(text) == expected


@pytest.mark.parametrize("text", [
    "what is happening with my code", "explain how the internet works", "open my project folder",
])
def test_ordinary_questions_stay_offline(text):
    assert news.detect_request(text) is None


def test_old_undated_and_unsafe_items_are_dropped():
    body = feed(("Fresh", 1, "https://a/1"), ("Old", 90, "https://a/2"), ("Bad", 1, "javascript:alert(1)"))
    got, failed = news.fetch(["india"], download=lambda url: body, now=NOW)
    assert [s.title for s in got] == ["Fresh"] and failed == []
    assert got[0].summary == "About Fresh"


def test_one_failed_source_is_reported_and_others_used():
    def download(url):
        if "npr" in url:
            raise OSError("down")
        return feed((url, 1, "https://a/1"))

    got, failed = news.fetch(["world"], download=download, now=NOW)
    assert len(got) == 2 and failed == ["NPR"]


def test_offline_is_stated_not_invented():
    def offline(url):
        raise OSError("no network")

    with pytest.raises(news.NewsUnavailable, match="internet"):
        news.fetch(["world"], download=offline, now=NOW)
    with pytest.raises(news.NewsUnavailable, match="48 hours"):
        news.fetch(["india"], download=lambda url: feed(("Old", 90, "https://a/2")), now=NOW)


def test_document_type_declarations_are_refused():
    with pytest.raises(ValueError):
        news.parse_feed(b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>', "x", "world")


@pytest.mark.parametrize("text,number", [
    ("explain the second story", 2), ("open article number 3", 3), ("open the 1st one", 1), ("hello", None),
])
def test_story_references(text, number):
    assert news.story_number(text) == number


def test_news_flow_with_cards_sources_and_follow_ups(controller, wait_for, fake_ollama):
    controller.fetch_news = lambda categories: (stories(), [])
    opened = []
    controller.open_url = lambda link: opened.append(link) or True

    controller.send("What is going on in the world right now?")
    wait_for(lambda: controller.cancel is None)
    prompt = fake_ollama.requests[-1]["messages"]
    assert "Headline 2" in prompt[0]["content"] and len(prompt) == 2
    assert controller.cards.get("story-1") is not None

    controller.send("Explain the second story")
    wait_for(lambda: controller.cancel is None)
    assert "Headline 2" in fake_ollama.requests[-1]["messages"][0]["content"]

    asked = len(fake_ollama.requests)
    controller.send("Find me the original article")
    assert opened == ["https://example.org/2"] and len(fake_ollama.requests) == asked


def test_offline_news_request_reports_failure(controller, wait_for, fake_ollama):
    def offline(categories):
        raise news.NewsUnavailable("I could not reach any news source.")

    controller.fetch_news = offline
    controller.send("latest news")
    wait_for(lambda: controller.cancel is None)
    assert controller.cards.get("request") is not None and fake_ollama.requests == []


def test_internal_labels_are_not_given_to_the_voice():
    item = news.Story("T", "", "https://x/1", NOW, "S", "search")
    assert "[search]" not in news.digest([item]) and "[world]" in news.digest(stories(1))


def test_news_can_be_turned_off(controller, wait_for, fake_ollama):
    controller.settings.online_news = False
    controller.send("latest news")
    wait_for(lambda: controller.cancel is None)
    assert len(fake_ollama.requests) == 1
