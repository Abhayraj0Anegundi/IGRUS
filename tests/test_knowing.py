"""Share market overview, and looking up what the first answer did not know. No internet."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from igrus.online import market
from igrus.online.news import Story


def series(symbol, span):
    return market.Series(symbol, symbol, "x", "points", 101.0, 100.0, datetime(2026, 11, 27, 10, tzinfo=timezone.utc), "1d")


@pytest.mark.parametrize("said", [
    "Can you say what and all is going on in the share market right now?", "how is the stock market today",
    "how's the market",
])
def test_market_questions_are_recognised(said):
    assert market.asks_overview(said)


@pytest.mark.parametrize("said", [
    "how does the stock market work", "show me a graph of the stock market", "should I buy in the share market",
    "open the supermarket website",
])
def test_other_questions_are_not(said):
    assert not market.asks_overview(said)


def test_figures_come_from_the_data():
    text = market.overview(series, datetime(2026, 11, 29))
    assert "not trading" in text and "Friday 27 November" in text and "Sensex 101, up 1.00 percent" in text


def test_overview_reaches_the_user(controller, wait_for, fake_ollama):
    controller.fetch_series = series
    controller.fetch_search = lambda q: ([Story("Sensex rises", "", "https://x/1", datetime.now(timezone.utc),
                                                "Mint", "search")], [])
    controller.send("what is going on in the share market")
    wait_for(lambda: controller.cancel is None, 20)
    assert "Nifty 50 101" in controller.conversation.history[-1]["content"] and fake_ollama.requests == []


@pytest.fixture
def researcher(controller):
    asked = []
    controller.settings.research_in_browser = True
    controller.read_research = lambda query: asked.append(query) or "Petrol in Bangalore is 111.68 rupees. " * 20
    return asked


def offered(controller):
    return controller.search_offer is not None and controller.cancel is None


def test_not_knowing_offers_a_search_and_does_nothing_until_yes(controller, wait_for, fake_ollama, researcher):
    fake_ollama.reply = ["I do not know that yet."]
    controller.send("can you tell me what a zorblax is")
    wait_for(lambda: offered(controller), 20)
    assert researcher == [] and "Would you like me to search" in controller.conversation.history[-1]["content"]
    controller.send("yes")
    wait_for(lambda: researcher and controller.cancel is None and len(fake_ollama.requests) == 2, 20)
    assert researcher == ["what a zorblax is"]
    assert "111.68" in fake_ollama.requests[-1]["messages"][0]["content"]


@pytest.mark.parametrize("then", [["no"], ["what time is it", "yes"], ["okay"]])
def test_without_a_clear_yes_nothing_is_searched(controller, wait_for, fake_ollama, researcher, then):
    fake_ollama.reply = ["I do not know that yet."]
    controller.send("what a zorblax is")
    wait_for(lambda: offered(controller), 20)
    for said in then:
        controller.send(said)
        wait_for(lambda: controller.cancel is None, 20)
    assert researcher == []


@pytest.mark.parametrize("said", ["how are you", "what is a black hole", "tell me a joke"])
def test_ordinary_conversation_offers_and_opens_nothing(controller, wait_for, fake_ollama, researcher, said):
    controller.send(said)
    wait_for(lambda: controller.cancel is None, 20)
    assert researcher == [] and controller.search_offer is None


def test_an_explicit_web_search_needs_no_question(controller, wait_for, fake_ollama):
    searched = []
    story = Story("Result", "", "https://x/1", datetime.now(timezone.utc), "BBC", "search")
    controller.fetch_search = lambda q: searched.append(q) or ([story], [])
    controller.send("search the web for electric scooters")
    wait_for(lambda: controller.cancel is None and searched, 20)
    assert "electric scooters" in searched[0] and controller.search_offer is None


def test_research_on_request_and_about_the_last_question(controller, wait_for, fake_ollama, researcher):
    fake_ollama.reply = ["Done."]
    controller.send("research about electric scooters")
    wait_for(lambda: controller.cancel is None and researcher, 20)
    controller.send("find out about it")
    wait_for(lambda: controller.cancel is None and len(researcher) == 2, 20)
    assert researcher[0] == "electric scooters" and "scooters" in researcher[1]


def test_personal_questions_are_not_searched(controller, wait_for, fake_ollama):
    fake_ollama.reply = ["I do not have that information."]
    controller.fetch_search = lambda q: pytest.fail("searched a personal question")
    controller.send("when is my sister's birthday")
    wait_for(lambda: controller.cancel is None, 20)


def test_a_search_that_finds_nothing_offers_the_browser(controller, wait_for, fake_ollama, researcher):
    fake_ollama.reply = ["I could not find that information."]
    story = Story("Something", "", "https://x/1", datetime.now(timezone.utc), "BBC", "search")
    controller.fetch_search = lambda q: ([story], [])
    controller.send("search for the tallest person alive")
    wait_for(lambda: offered(controller), 20)
    assert researcher == []
    controller.send("yes please search")
    wait_for(lambda: researcher and controller.cancel is None, 20)
    assert len(researcher) == 1


def test_an_explicit_search_is_not_a_share_price(controller):
    plan = controller._plan_by_rules("search for the price of petrol in Bangalore")
    assert plan.tool == "search" and "petrol" in plan.query


def test_only_the_tab_igrus_opened_is_read_and_closed():
    from igrus.online import research
    from igrus.system import browsers, desktop

    window = desktop.Window(5, "gold rate - Google Search - Brave", "brave.exe")
    closed = []

    class Web:
        def open_in(self, program, address):
            assert address.startswith("https://www.google.com/search?q=gold+rate")

        def windows(self, program):
            return [window]

        def tabs(self, found):
            return [browsers.Tab(window, 0, "My bank"), browsers.Tab(window, 1, "gold rate - Google Search")]

        def close(self, tab):
            closed.append(tab.name)
            return True

    text = research.read("gold rate", "brave.exe", Web(), lambda handle, title: "x" * 300, lambda s: None)
    assert len(text) == 300 and closed == ["gold rate - Google Search"]


def test_a_joke_containing_those_words_is_not_researched():
    from igrus.controller import _admits_not_knowing

    joke = ("A man asked a librarian for a book about Pavlov's dog and Schrodinger's cat. The librarian said: it "
            "rings a bell, but I don't know whether it is here or not.")
    assert not _admits_not_knowing(joke)
    assert _admits_not_knowing("I do not know that yet.")
