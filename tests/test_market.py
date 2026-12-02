"""Market requests, statistics, honesty and the chart window. No internet is used."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from igrus.online import market

END = datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc)


def fake_get(url: str) -> dict:
    if "search" in url:
        return {
            "quotes": [{"symbol": "OPT", "quoteType": "OPTION"}, {"symbol": "ACME.NS", "quoteType": "EQUITY"}],
            "news": [{"title": "Acme news", "publisher": "Wire", "link": "https://example.org/a"},
                     {"title": "Bad", "link": "file:///c:/x"}],
        }
    times = [int((END - timedelta(days=364 - i)).timestamp()) for i in range(365)]
    closes = [100.0 + i for i in range(365)]
    closes[10] = None
    return {"chart": {"result": [{
        "meta": {"symbol": "ACME.NS", "longName": "Acme Ltd", "fullExchangeName": "NSE", "currency": "INR",
                 "regularMarketPrice": 464.0, "regularMarketTime": times[-1], "previousClose": 460.0},
        "timestamp": times, "indicators": {"quote": [{"close": closes}]},
    }]}}


@pytest.mark.parametrize("text,expected", [
    ("Show me the graph of Reliance stock", "reliance"),
    ("show me the graphs of tata motors", "tata motors"),
    ("TCS share price", "tcs"),
    ("what is the price of Tesla stock today?", "tesla"),
    ("How is Nifty doing today?", "nifty"),
    ("how is the stock market today", "nifty 50"),
    ("show me the graphs of a trading stock", ""),
])
def test_market_requests(text, expected):
    assert market.detect_request(text) == expected


@pytest.mark.parametrize("text", [
    "what is a stock", "how does the stock market work", "explain how the internet works",
    "stock market news", "explain the second story",
])
def test_other_questions_are_not_market_requests(text):
    assert market.detect_request(text) is None


SPOKEN_FOLLOW_UP = ("What do you think will happen if I buy now this stock? What do you think? "
                    "Will it rise or will I profit from it or loss?")


@pytest.mark.parametrize("text", [
    SPOKEN_FOLLOW_UP, "should I buy this stock", "will the stock price go up tomorrow",
    "why did the stock fall",
])
def test_questions_about_a_stock_are_not_company_names(text):
    assert market.detect_request(text) is None


def test_will_it_rise_gets_an_honest_answer_from_data(controller, wait_for, fake_ollama):
    controller.fetch_market = lambda query: market.report(query, fake_get)
    controller.send("Show me Acme stock")
    wait_for(lambda: controller.cancel is None)
    controller.send(SPOKEN_FOLLOW_UP)
    answer = controller.speech.said[-1]
    assert "cannot tell whether Acme Ltd" in answer and "could lose money" in answer
    assert fake_ollama.requests == [] and controller.cards.get("request") is None


def test_report_figures_and_wording():
    item = market.report("acme", fake_get)
    assert item.series.symbol == "ACME.NS" and len(item.series.points) == 364
    assert item.stats["high"] == 464.0
    assert item.stats["day"] == pytest.approx((464 / 460 - 1) * 100)
    assert item.stats["year"] == pytest.approx(364.0)
    assert [h.title for h in item.headlines] == ["Acme news"]
    spoken = market.describe(item)
    assert "464.00 INR" in spoken and "cannot know where it will go" in spoken
    assert "will rise" not in spoken and "buy" not in spoken.lower()


def test_indian_listing_preferred_only_for_the_same_company():
    def quote(symbol, name):
        return {"symbol": symbol, "quoteType": "EQUITY", "shortname": name}

    assert market.best_symbol([quote("INFY", "Infosys Limited"), quote("INFY.NS", "INFOSYS LTD.")]) == "INFY.NS"
    assert market.best_symbol([quote("TSLA", "Tesla, Inc."), quote("OTHER.NS", "Other Ltd")]) == "TSLA"


def test_unrelated_headlines_are_not_shown():
    series = market.history("ACME.NS", "1y", fake_get)
    headlines = [
        market.Headline("Methanex strengthens flexibility", "Z", "https://x/1", ("MEOH",)),
        market.Headline("Acme wins a large order", "Z", "https://x/2"),
        market.Headline("Results announced", "Z", "https://x/3", ("ACME.NS",)),
    ]
    assert [h.link for h in market.relevant(headlines, series)] == ["https://x/2", "https://x/3"]


def test_moving_average():
    assert market.moving_average([1, 2, 3, 4], 2) == [None, 1.5, 2.5, 3.5]


def test_offline_and_unknown_are_reported():
    def offline(url):
        raise OSError("down")

    with pytest.raises(market.MarketUnavailable, match="internet"):
        market.report("acme", offline)
    with pytest.raises(market.MarketUnavailable, match="could not find"):
        market.report("zzz", lambda url: {"quotes": [], "news": []})
    with pytest.raises(market.MarketUnavailable, match="nothing usable"):
        market.history("X", "1y", lambda url: {"chart": {"result": None}})


def test_chart_flow_without_the_model(controller, wait_for, fake_ollama, qapp):
    controller.fetch_market = lambda query: market.report(query, fake_get)
    controller.fetch_series = lambda symbol, span: market.history(symbol, span, fake_get)
    controller.settings.market_chart = "igrus"
    controller.send("Show me Acme stock")
    wait_for(lambda: controller.cancel is None)
    window = controller.chart_window
    assert window.isVisible() and "Acme Ltd" in window.title.text()
    assert fake_ollama.requests == []  # numbers never come from the model
    assert "Acme Ltd" in controller.store.recent()[-1]["content"]
    window.select_range("6mo")
    wait_for(lambda: window.chart.series is not None)
    assert window.chart.series.range == "6mo" and any(window.chart.average)
    window.chart.hover = window.chart.index_at(100)
    assert not window.grab().isNull()
    controller.send("explain that to me simply")
    wait_for(lambda: controller.cancel is None)
    assert "ACME.NS" in fake_ollama.requests[-1]["messages"][0]["content"]


def test_tradingview_opens_the_matching_chart(controller, wait_for):
    opened = []
    controller.open_url = lambda link: opened.append(link) or True
    controller.fetch_market = lambda query: market.report(query, fake_get)
    controller.send("Show me Acme stock")
    wait_for(lambda: controller.cancel is None)
    assert opened == ["https://www.tradingview.com/chart/?symbol=NSE%3AACME"]
    assert not controller.chart_window.isVisible() and controller.cards.get("market") is not None


def test_chart_window_is_used_if_the_browser_will_not_open(controller, wait_for):
    controller.open_url = lambda link: False
    controller.fetch_market = lambda query: market.report(query, fake_get)
    controller.send("Show me Acme stock")
    wait_for(lambda: controller.cancel is None)
    assert controller.chart_window.isVisible()


def test_vague_request_asks_which(controller, fake_ollama):
    controller.send("show me the graphs of a trading stock")
    assert fake_ollama.requests == [] and "Which company" in controller.speech.said[-1]
