"""Floating price chart: headline figure, line with hover read-out, statistics and headlines."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..online import market
from . import theme

# Dark-surface categorical slots 1 and 2, validated against the navy background.
PRICE = "#338ced"
AVERAGE = "#e76624"
LABELS = {"1d": "1D", "5d": "5D", "1mo": "1M", "6mo": "6M", "1y": "1Y", "5y": "5Y"}


class LineChart(QWidget):
    MARGIN_RIGHT, MARGIN_BOTTOM, MARGIN_TOP = 66, 22, 8

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(230)
        self.setMouseTracking(True)
        self.series: market.Series | None = None
        self.average: list = []
        self.hover: int | None = None

    def set_series(self, series: market.Series | None, average: list | None = None) -> None:
        self.series, self.average, self.hover = series, average or [], None
        self.update()

    def _plot(self) -> QRectF:
        return QRectF(2, self.MARGIN_TOP, self.width() - self.MARGIN_RIGHT - 2,
                      self.height() - self.MARGIN_TOP - self.MARGIN_BOTTOM)

    def index_at(self, x: float) -> int | None:
        if not self.series:
            return None
        plot, count = self._plot(), len(self.series.points)
        return min(max(round((x - plot.left()) / plot.width() * (count - 1)), 0), count - 1)

    def mouseMoveEvent(self, event) -> None:
        self.hover = self.index_at(event.position().x())
        self.update()

    def leaveEvent(self, event) -> None:
        self.hover = None
        self.update()

    def _time_format(self) -> str:
        return {"1d": "%H:%M", "5d": "%d %b %H:%M", "5y": "%b %Y"}.get(self.series.range, "%d %b %Y")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if not self.series:
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(self.rect(), Qt.AlignCenter, "Loading…")
            return
        points = self.series.points
        closes = [c for _, c in points]
        shown = closes + [v for v in self.average if v is not None]
        low, high = min(shown), max(shown)
        pad = (high - low) * 0.08 or abs(high) * 0.01 or 1
        low, high = low - pad, high + pad
        plot = self._plot()

        def at(i: int, value: float) -> QPointF:
            return QPointF(plot.left() + plot.width() * i / (len(points) - 1),
                           plot.bottom() - plot.height() * (value - low) / (high - low))

        small = QFont(painter.font())
        small.setPointSizeF(8)
        painter.setFont(small)
        for step in range(4):  # recessive grid with value labels
            value = low + (high - low) * (step + 0.5) / 4
            y = at(0, value).y()
            painter.setPen(QPen(QColor(139, 163, 199, 38), 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(QRectF(plot.right() + 6, y - 8, self.MARGIN_RIGHT - 6, 16), Qt.AlignVCenter,
                             f"{value:,.2f}")
        for i, align in ((0, Qt.AlignLeft), (len(points) // 2, Qt.AlignHCenter), (len(points) - 1, Qt.AlignRight)):
            x = at(i, low).x()
            left = x if align == Qt.AlignLeft else x - 110 if align == Qt.AlignRight else x - 55
            painter.drawText(QRectF(left, plot.bottom() + 4, 110, 16), align,
                             points[i][0].astimezone().strftime(self._time_format()))

        line = QPainterPath(at(0, closes[0]))
        for i in range(1, len(points)):
            line.lineTo(at(i, closes[i]))
        area = QPainterPath(line)
        area.lineTo(plot.right(), plot.bottom())
        area.lineTo(plot.left(), plot.bottom())
        wash = QColor(PRICE)
        wash.setAlpha(26)
        painter.fillPath(area, wash)
        painter.setPen(QPen(QColor(PRICE), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(line)

        average = QPainterPath()
        started = False
        for i, value in enumerate(self.average):
            if value is None:
                continue
            average.lineTo(at(i, value)) if started else average.moveTo(at(i, value))
            started = True
        painter.setPen(QPen(QColor(AVERAGE), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(average)

        if self.hover is not None:
            self._paint_tooltip(painter, plot, at)

    def _paint_tooltip(self, painter, plot, at) -> None:
        i = self.hover
        when, close = self.series.points[i]
        spot = at(i, close)
        painter.setPen(QPen(QColor(230, 241, 255, 90), 1))
        painter.drawLine(QPointF(spot.x(), plot.top()), QPointF(spot.x(), plot.bottom()))
        painter.setPen(QPen(QColor(theme.NAVY), 2))
        painter.setBrush(QColor(PRICE))
        painter.drawEllipse(spot, 5, 5)
        rows = [when.astimezone().strftime(self._time_format()), market.money(close, self.series.currency)]
        if i < len(self.average) and self.average[i] is not None:
            rows.append(f"50-day avg {self.average[i]:,.2f}")
        width = max(painter.fontMetrics().horizontalAdvance(r) for r in rows) + 18
        box = QRectF(spot.x() + 10, plot.top() + 4, width, 16 * len(rows) + 10)
        if box.right() > plot.right():
            box.moveRight(spot.x() - 10)
        painter.setPen(QPen(QColor(53, 224, 255, 90), 1))
        painter.setBrush(QColor(5, 8, 15, 240))
        painter.drawRoundedRect(box, 7, 7)
        painter.setPen(QColor(theme.TEXT))
        for n, row in enumerate(rows):
            painter.drawText(QRectF(box.left() + 9, box.top() + 5 + 16 * n, width, 16), Qt.AlignVCenter, row)


class ChartWindow(QWidget):
    range_requested = Signal(str, str)  # symbol, range
    link_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("IGRUS market")
        self.setFixedWidth(620)
        self.report: market.Report | None = None
        self.range = "1y"
        self._drag = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 16)
        header = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("heading")
        self.title.setTextFormat(Qt.PlainText)
        header.addWidget(self.title, 1)
        close = QPushButton("✕")
        close.setObjectName("flat")
        close.clicked.connect(self.hide)
        header.addWidget(close)
        layout.addLayout(header)

        self.price = QLabel()
        self.price.setStyleSheet("font-size: 28px; font-weight: 600;")
        layout.addWidget(self.price)
        self.change = QLabel()
        layout.addWidget(self.change)

        row = QHBoxLayout()
        self.buttons: dict[str, QPushButton] = {}
        for key, text in LABELS.items():
            button = QPushButton(text)
            button.setCheckable(True)
            button.setStyleSheet("QPushButton:checked { background: rgba(53,224,255,120); }")
            button.clicked.connect(lambda _checked=False, k=key: self.select_range(k))
            row.addWidget(button)
            self.buttons[key] = button
        row.addStretch()
        self.legend = QLabel()
        row.addWidget(self.legend)
        layout.addLayout(row)

        self.chart = LineChart()
        layout.addWidget(self.chart)
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)

        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(18)
        layout.addLayout(self.grid)
        self.stat_labels: list[QLabel] = []

        tradingview = QPushButton("Open in TradingView")
        tradingview.clicked.connect(self._open_tradingview)
        layout.addWidget(tradingview)

        self.headlines = QVBoxLayout()
        layout.addLayout(self.headlines)
        disclaimer = QLabel("Past data from Yahoo Finance (unofficial, may be delayed). "
                            "Not a forecast and not financial advice.")
        disclaimer.setObjectName("muted")
        disclaimer.setWordWrap(True)
        layout.addWidget(disclaimer)

    def show_report(self, item: market.Report) -> None:
        self.report = item
        s, stats = item.series, item.stats
        self.title.setText(f"{s.name}  ·  {s.symbol}  ·  {s.exchange}")
        self.price.setText(market.money(s.price, s.currency))
        day = stats["day"]
        arrow, colour = ("▲", theme.GREEN) if (day or 0) >= 0 else ("▼", theme.RED)
        self.change.setText(f"{arrow} {market.percent(day)} on the day   ·   as of "
                            f"{s.as_of.astimezone():%d %b %Y, %H:%M}")
        self.change.setStyleSheet(f"color: {colour if day is not None else theme.MUTED};")

        for label in self.stat_labels:
            label.deleteLater()
        self.stat_labels = []
        values = [
            ("1 week", market.percent(stats["week"])), ("1 month", market.percent(stats["month"])),
            ("6 months", market.percent(stats["half_year"])), ("1 year", market.percent(stats["year"])),
            ("1-year low", f"{stats['low']:,.2f}"), ("1-year high", f"{stats['high']:,.2f}"),
            ("50-day avg", f"{stats['avg50']:,.2f}" if stats["avg50"] else "n/a"),
            ("200-day avg", f"{stats['avg200']:,.2f}" if stats["avg200"] else "n/a"),
            ("Volatility (yearly)", f"{stats['volatility']:.1f}%" if stats["volatility"] else "n/a"),
        ]
        for n, (name, value) in enumerate(values):
            label = QLabel(f"{name}\n{value}")
            self.grid.addWidget(label, n // 5, n % 5)
            self.stat_labels.append(label)

        while self.headlines.count():
            widget = self.headlines.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        for headline in item.headlines[:3]:
            text = f"{headline.publisher}: {headline.title}"
            button = QPushButton(text if len(text) <= 88 else text[:87] + "…")
            button.setToolTip(headline.title)
            button.setStyleSheet("text-align: left;")
            button.clicked.connect(lambda _checked=False, link=headline.link: self.link_requested.emit(link))
            self.headlines.addWidget(button)
        self.select_range("1y")
        self.adjustSize()

    def _open_tradingview(self) -> None:
        if self.report:
            self.link_requested.emit(market.tradingview_url(self.report.series))

    def select_range(self, key: str) -> None:
        if not self.report:
            return
        self.range = key
        for name, button in self.buttons.items():
            button.setChecked(name == key)
        self.note.setText("")
        if key == "1y":
            self.set_series(self.report.series)
        elif key == "1d" and self.report.day:
            self.set_series(self.report.day)
        else:
            self.chart.set_series(None)
            self.legend.clear()
            self.range_requested.emit(self.report.series.symbol, key)

    def set_series(self, series: market.Series) -> None:
        if not self.report or series.symbol != self.report.series.symbol or series.range != self.range:
            return  # a late answer for something no longer selected
        average = None
        if series.range in ("6mo", "1y"):  # daily closes, so a 50-day average is meaningful
            year = self.report.series
            full = market.moving_average([c for _, c in year.points], 50)
            lookup = {t.date(): v for (t, _), v in zip(year.points, full)}
            average = [lookup.get(t.date()) for t, _ in series.points]
        self.legend.setText(
            f'<span style="color:{PRICE}">━</span> Close'
            + (f'&nbsp;&nbsp;<span style="color:{AVERAGE}">━</span> 50-day average' if average else "")
        )
        self.chart.set_series(series, average)

    def set_problem(self, message: str) -> None:
        self.chart.set_series(None)
        self.note.setText(message)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.hide()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and event.position().y() < 90:
            self._drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, event) -> None:
        self._drag = None

    def paintEvent(self, event) -> None:
        theme.paint_glass(self)
