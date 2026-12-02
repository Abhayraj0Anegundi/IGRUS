"""Showing what the online tools return: news, charts, cards and pictures.

Part of Controller, split out by subject. Widgets are touched only on the main thread.
"""

from __future__ import annotations

import logging
import threading
import time
from PySide6.QtGui import QGuiApplication
from .core import online_tools
from .online import market, news
from .ui.cards import Notice

NEWS_CONTEXT_SECONDS = 30 * 60
log = logging.getLogger("igrus.controller")


class ResultsMixin:
    def _weather_card(self, city: str) -> None:
        self.cards.show(Notice(
            f"Weather: {city.title()}", online_tools.weather_source(), key="weather", timeout_ms=60000,
        ))

    def _news_is_fresh(self) -> bool:
        return bool(self.stories) and time.monotonic() - self.stories_at < NEWS_CONTEXT_SECONDS

    def _on_news(self, request_id: int, stories: list, failed: list) -> None:
        if request_id != self.request_id or self.cancel is None:
            return
        self.stories, self.stories_at, self.last_story = stories, time.monotonic(), 0
        self.news_status = f"{len(stories)} stories fetched" + (f"; failed: {', '.join(failed)}" if failed else "")
        for key in [f"story-{i}" for i in range(1, 7)]:
            self.cards.dismiss(key)
        for number, story in enumerate(stories, 1):
            self.cards.show(Notice(
                f"{number}. {story.source} · {story.category.title()}",
                f"{story.title}\n{story.when()}",
                details=story.summary,
                actions=[("Open article", lambda link=story.link: self.open_url(link))],
                timeout_ms=180000, key=f"story-{number}",
            ))
        self._load_images(stories)
        if failed:
            self.cards.show(Notice(
                "Some news sources failed", ", ".join(failed), kind="warning", persistent=False, key="news-failed",
            ))

    def _open_story_request(self, text: str) -> bool:
        """'Open the second article': done directly, never decided by the model."""
        if not self._news_is_fresh() or not news.wants_open(text):
            return False
        number = news.story_number(text) or self.last_story
        if not 1 <= number <= len(self.stories):
            reply = f"Which story shall I open? Say a number from one to {len(self.stories)}."
        else:
            story = self.stories[number - 1]
            self.last_story = number
            if self.open_url(story.link):
                reply = f"Opening the {story.source} article in your browser."
            else:
                reply = f"I could not open the browser. The address is {story.link}"
        self._reply_directly(text, reply)
        return True

    def _market_follow_up(self, text: str) -> bool:
        """Questions about the stock already on screen."""
        recent = self.report if time.monotonic() - self.report_at < NEWS_CONTEXT_SECONDS else None
        lowered = text.lower()
        if market.is_advice_question(text) and (recent or "stock" in lowered or "share" in lowered):
            self._reply_directly(text, market.advice_answer(recent))
            return True
        if recent and market.refers_back(text) and any(w in lowered for w in ("show", "open", "graph", "chart")):
            self._reply_directly(text, f"Here is the {recent.series.name} chart again.")
            link = market.tradingview_url(recent.series)
            if self.settings.market_chart != "tradingview" or not self.open_url(link):
                self._present_chart()
            return True
        return False

    def _on_market(self, request_id: int, item: market.Report) -> None:
        if request_id != self.request_id or self.cancel is None:
            return
        self.report, self.report_at = item, time.monotonic()
        self.chart_window.show_report(item)
        if self.settings.market_chart == "tradingview":
            link = market.tradingview_url(item.series)
            if self.open_url(link):
                self.chart_window.hide()  # it would cover the browser
                self.cards.show(Notice(
                    f"{item.series.symbol} on TradingView",
                    f"{item.series.name}\n{market.money(item.series.price, item.series.currency)}",
                    details=online_tools.market_source(item.series),
                    kind="success", timeout_ms=20000, key="market",
                    actions=[("IGRUS chart", self._present_chart), ("Open again", lambda: self._open_link(link))],
                ))
                return
            self.cards.show(Notice(
                "Could not open the browser", "Showing the IGRUS chart instead.", kind="warning", key="market",
            ))
        self._present_chart()

    def _present_chart(self) -> None:
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.chart_window.move(area.left() + 24, max(area.top() + 24, area.center().y() - self.chart_window.height() // 2))
        self.chart_window.show()
        self.chart_window.raise_()

    def _load_series(self, symbol: str, span: str) -> None:
        def work() -> None:
            try:
                result = self.fetch_series(symbol, span)
            except market.MarketUnavailable as exc:
                result = str(exc)
            except Exception:
                log.exception("Price history failed")
                result = "The price history could not be loaded."
            if not self._quitting:
                self.series_ready.emit(symbol, span, result)

        threading.Thread(target=work, name="market", daemon=True).start()

    def _on_series(self, symbol: str, span: str, result) -> None:
        if isinstance(result, str):
            if self.chart_window.range == span:
                self.chart_window.set_problem(result)
        else:
            self.chart_window.set_series(result)

    def _open_link(self, link: str) -> None:
        if not self.open_url(link):
            self.cards.show(Notice("Could not open the browser", link, kind="error"))

    def _show_sources(self) -> None:
        lines = [f"{i}. {s.title}\n    {s.source} · {s.when()}" for i, s in enumerate(self.stories, 1)]
        self.panel.add_message("assistant", "Sources\n" + "\n".join(lines))

    def _load_images(self, stories: list) -> None:
        wanted = [(f"story-{i}", s.image) for i, s in enumerate(stories, 1) if s.image]
        if not wanted:
            return

        def work() -> None:
            for key, url in wanted:
                try:
                    data = self.fetch_image(url)
                except Exception as exc:  # a missing picture never matters
                    log.info("No picture for a card: %s", type(exc).__name__)
                    continue
                if self._quitting:
                    return
                self.image_ready.emit(key, url, data)

        threading.Thread(target=work, name="images", daemon=True).start()

    def _on_image(self, key: str, url: str, data: bytes, ) -> None:
        number = int(key.split("-")[1])
        if number <= len(self.stories) and self.stories[number - 1].image == url:  # still the same story
            card = self.cards.get(key)
            if card is not None:
                card.set_image(data)
