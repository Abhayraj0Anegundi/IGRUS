"""Contextual floating notification cards and their layout manager."""

from __future__ import annotations

import itertools
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import theme

_ids = itertools.count(1)


@dataclass
class Notice:
    title: str
    message: str
    kind: str = "info"  # info, success, warning, error, permission, reminder
    details: str = ""
    actions: list[tuple[str, Callable[[], None]]] = field(default_factory=list)
    # None: errors, warnings, permission requests and reminders stay until acknowledged.
    persistent: bool | None = None
    timeout_ms: int = 7000
    key: str = ""  # a new notice with the same key replaces the old one

    def __post_init__(self) -> None:
        if self.persistent is None:
            self.persistent = self.kind in ("error", "warning", "permission", "reminder")
        if not self.key:
            self.key = f"notice-{next(_ids)}"


class Card(QWidget):
    closed = Signal(str)
    resized = Signal()

    WIDTH = 360

    def __init__(self, notice: Notice) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)  # never steal keyboard focus
        self.setFixedWidth(self.WIDTH)
        self.notice = notice
        self.accent = theme.ACCENTS.get(notice.kind, theme.CYAN)
        self._closing = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 14, 14, 15)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(10)
        glyph = QLabel(theme.GLYPHS.get(notice.kind, "◆"))
        tint = QColor(self.accent)
        rgb = f"{tint.red()},{tint.green()},{tint.blue()}"
        glyph.setFixedSize(28, 28)
        glyph.setAlignment(Qt.AlignCenter)
        glyph.setStyleSheet(f"color: {self.accent}; font-weight: 700; background: rgba({rgb},36);"
                            f"border: 1px solid rgba({rgb},150); border-radius: 14px;")
        glyph.setAccessibleName(notice.kind)
        header.addWidget(glyph, 0, Qt.AlignTop)
        title = QLabel(notice.title)
        title.setObjectName("heading")
        title.setTextFormat(Qt.PlainText)
        title.setStyleSheet(f"color: {self.accent};")
        title.setWordWrap(True)
        header.addWidget(title, 1)
        self.close_button = QPushButton("✕")
        self.close_button.setObjectName("flat")
        self.close_button.setToolTip("Dismiss")
        self.close_button.clicked.connect(self.dismiss)
        header.addWidget(self.close_button, 0, Qt.AlignTop)
        layout.addLayout(header)

        message = QLabel(notice.message)
        message.setTextFormat(Qt.PlainText)
        message.setWordWrap(True)
        layout.addWidget(message)

        self.picture = QLabel()
        self.picture.hide()
        layout.addWidget(self.picture)

        self.details = QLabel(notice.details)
        self.details.setObjectName("muted")
        self.details.setTextFormat(Qt.PlainText)
        self.details.setWordWrap(True)
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.details.hide()
        layout.addWidget(self.details)

        self.expand_button: QPushButton | None = None
        self.action_buttons: list[QPushButton] = []
        if notice.actions or notice.details:
            row = QHBoxLayout()
            if notice.details:
                self.expand_button = QPushButton("More")
                self.expand_button.setObjectName("flat")
                self.expand_button.clicked.connect(self.toggle_details)
                row.addWidget(self.expand_button)
            row.addStretch()
            # Four or more buttons do not fit beside "More" in a card this narrow, so they get a row of their own.
            separate = len(notice.actions) > 3
            buttons = QHBoxLayout() if separate else row
            if separate:
                buttons.addStretch()
            for label, callback in notice.actions:
                button = QPushButton(label)
                button.clicked.connect(self._runner(callback))
                buttons.addWidget(button)
                self.action_buttons.append(button)
            if notice.details or not separate:
                layout.addLayout(row)
            if separate:
                layout.addLayout(buttons)

        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dismiss)
        self.countdown = QTimer(self)  # redraws the bar that shows how long the card stays
        self.countdown.timeout.connect(self.update)
        self._slide = QPropertyAnimation(self, b"pos", self)
        self._slide.setDuration(260)
        self._slide.setEasingCurve(QEasingCurve.OutCubic)
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(180)
        self._fade.finished.connect(self._faded)
        self.fit()

    def set_image(self, data: bytes) -> bool:
        """Show a downloaded picture. Returns False if it is not a readable image."""
        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            return False
        pixmap = pixmap.scaled(self.WIDTH - 36, 132, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        cropped = pixmap.copy(0, 0, self.WIDTH - 36, 132)
        rounded = QPixmap(cropped.size())
        rounded.fill(Qt.transparent)
        painter = QPainter(rounded)
        painter.setRenderHint(QPainter.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(rounded.rect()), 10, 10)
        painter.setClipPath(shape)
        painter.drawPixmap(QPointF(0, 0), cropped)
        painter.end()
        self.picture.setPixmap(rounded)
        self.picture.show()
        self.fit()
        self.resized.emit()
        return True

    def _runner(self, callback: Callable[[], None]):
        def run(_checked: bool = False) -> None:
            self.dismiss()
            callback()

        return run

    def fit(self) -> None:
        self.layout().activate()
        height = self.layout().totalHeightForWidth(self.WIDTH)
        self.setFixedHeight(height if height > 0 else self.layout().sizeHint().height())

    def toggle_details(self) -> None:
        expanding = self.details.isHidden()
        self.details.setVisible(expanding)
        self.expand_button.setText("Less" if expanding else "More")
        if expanding:
            self.timer.stop()  # the user is reading
        elif not self.notice.persistent:
            self.timer.start(self.notice.timeout_ms)
        self.fit()
        self.resized.emit()

    def appear(self) -> None:
        self.setWindowOpacity(0.0)
        self.show()
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()
        if not self.notice.persistent:
            self.timer.start(self.notice.timeout_ms)
            self.countdown.start(80)
        home = self.pos()
        self._slide.setStartValue(home + QPoint(46, 0))
        self._slide.setEndValue(home)
        self.move(home + QPoint(46, 0))
        self._slide.start()

    def move_to(self, point: QPoint) -> None:
        """Place the card, redirecting the slide if it is still arriving."""
        if self._slide.state() == QPropertyAnimation.Running:
            self._slide.setEndValue(point)
        else:
            self.move(point)

    def dismiss(self) -> None:
        if self._closing:
            return
        self._closing = True
        self.timer.stop()
        self.countdown.stop()
        self.closed.emit(self.notice.key)
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _faded(self) -> None:
        if self._closing:
            self.hide()
            self.deleteLater()

    def enterEvent(self, event) -> None:
        self.timer.stop()

    def leaveEvent(self, event) -> None:
        if not self.notice.persistent and self.details.isHidden() and not self._closing:
            self.timer.start(self.notice.timeout_ms)

    def paintEvent(self, event) -> None:
        theme.paint_glass(self, self.accent, 16, edge_bar=True)
        if self.notice.persistent:
            return
        left = self.timer.remainingTime() / self.notice.timeout_ms if self.timer.isActive() else 1.0
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        colour = QColor(self.accent)
        colour.setAlpha(200)
        painter.setBrush(colour)
        painter.drawRoundedRect(QRectF(20, self.height() - 7, (self.width() - 40) * max(0.0, min(left, 1.0)), 2.5),
                                1.2, 1.2)


class NotificationCenter:
    """Stacks cards down the top-right corner and queues any that do not fit."""

    MARGIN = 14
    GAP = 8
    MAX_VISIBLE = 4

    def __init__(self, avoid: Callable[[], QRect | None] = lambda: None) -> None:
        self.avoid = avoid
        self.visible: list[Card] = []
        self.waiting: list[Notice] = []

    def show(self, notice: Notice) -> None:
        self.dismiss(notice.key)
        self.waiting.append(notice)
        self._make_room()
        self._fill()

    def dismiss(self, key: str) -> None:
        self.waiting = [n for n in self.waiting if n.key != key]
        for card in list(self.visible):
            if card.notice.key == key:
                card.dismiss()

    def get(self, key: str) -> Card | None:
        return next((c for c in self.visible if c.notice.key == key), None)

    def clear(self) -> None:
        self.waiting.clear()
        for card in list(self.visible):
            card.dismiss()

    # Notices that may give way. Results (stories, sources, reminders, questions) never do.
    PASSING = {"weather", "reply", "autostart", "market", "wake"}

    def _make_room(self) -> None:
        """A new result must not wait behind older passing information."""
        if len(self.visible) < self.MAX_VISIBLE or not self.waiting:
            return
        incoming = self.waiting[-1].key
        if incoming in self.PASSING:
            return  # minor news waits its turn
        for card in self.visible:  # oldest first
            if card.notice.key in self.PASSING and not card.notice.persistent:
                card.dismiss()
                return

    def _fill(self) -> None:
        while self.waiting and len(self.visible) < self.MAX_VISIBLE:
            # Important notices jump the queue.
            index = next((i for i, n in enumerate(self.waiting) if n.persistent), 0)
            card = Card(self.waiting.pop(index))
            card.closed.connect(lambda _key, c=card: self._closed(c))
            card.resized.connect(self.arrange)
            self.visible.append(card)
            self.arrange()
            card.appear()

    def _closed(self, card: Card) -> None:
        if card in self.visible:
            self.visible.remove(card)
            self._fill()
            self.arrange()

    def arrange(self) -> None:
        area = QGuiApplication.primaryScreen().availableGeometry()
        x = area.right() - Card.WIDTH - self.MARGIN
        blocked = self.avoid()
        if blocked is not None and blocked.right() > x and blocked.left() < area.right():
            beside = blocked.left() - Card.WIDTH - self.GAP
            if beside >= area.left():
                x = beside
        y = area.top() + self.MARGIN
        for card in self.visible:
            card.move_to(QPoint(x, min(y, area.bottom() - card.height() - self.MARGIN)))
            y += card.height() + self.GAP
