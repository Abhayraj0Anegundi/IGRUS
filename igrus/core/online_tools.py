"""The online abilities as registered tools: same validation, time limit and log as the others.

They call the controller's fetch functions so tests can replace them.
"""

from __future__ import annotations

from datetime import datetime

from .tools import Registry, Tool


def register(registry: Registry, controller) -> None:
    for tool in (
        Tool("online.weather", "Weather for a city (Open-Meteo)", {"city": str},
             lambda city, cancel: controller.fetch_weather(city), timeout_seconds=30),
        Tool("online.market", "Price and history of a share, index or coin (Yahoo Finance)", {"company": str},
             lambda company, cancel: controller.fetch_market(company), timeout_seconds=45),
        Tool("online.news", "Recent headlines from publishers' feeds", {"categories": list},
             lambda categories, cancel: controller.fetch_news(categories), timeout_seconds=40),
        Tool("online.article", "Text of one article from a known publisher", {"url": str},
             lambda url, cancel: controller.fetch_article(url), timeout_seconds=25),
        Tool("online.search", "Headlines and encyclopedia entries about a topic", {"query": str},
             lambda query, cancel: controller.fetch_search(query), timeout_seconds=40),
    ):
        registry.register(tool)


def weather_source(now: datetime | None = None) -> str:
    return f"Open-Meteo weather model, fetched {(now or datetime.now()):%d %b, %I:%M %p}"


def market_source(series) -> str:
    return (f"Yahoo Finance (unofficial), price time {series.as_of.astimezone():%d %b, %I:%M %p}. "
            "May be delayed.")
