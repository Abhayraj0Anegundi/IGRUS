"""The compact floating conversation panel."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QPropertyAnimation, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from . import theme
from .orb import State, draw_reactor

# One tap asks the same thing as typing it.
SHORTCUTS = (("World news", "What is going on in the world right now?"),
             ("Markets", "What is going on in the share market?"),
             ("My laptop", "How is my laptop?"),
             ("Reminders", "What are my reminders?"))


class MiniReactor(QWidget):
    """The small turning emblem in the header. Animates only while the panel is open."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(46, 46)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.colour = QColor(theme.CYAN)
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self.update)

    def showEvent(self, event) -> None:
        self.timer.start()

    def hideEvent(self, event) -> None:
        self.timer.stop()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        t = time.monotonic()
        draw_reactor(painter, QPointF(23, 23), 23 / 72, self.colour, (t * 1.1) % (math.tau * 40), t, State.IDLE)


class Panel(QWidget):
    submitted = Signal(str)
    stop_requested = Signal()
    talk_requested = Signal()
    new_conversation_requested = Signal()
    diagnostics_requested = Signal()
    visibility_changed = Signal()

    WIDTH, HEIGHT = 468, 660
    HEADER = 78  # the part that drags the window

    def __init__(self) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("IGRUS")
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(self.WIDTH, min(self.HEIGHT, screen.height() - 40))
        self.busy = False
        self._streaming: QLabel | None = None
        self._drag = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(10)
        self.emblem = MiniReactor()
        header.addWidget(self.emblem)
        names = QVBoxLayout()
        names.setSpacing(0)
        title = QLabel("IGRUS")
        title.setObjectName("title")
        names.addWidget(title)
        subtitle = QLabel("PERSONAL AI  ·  ON YOUR LAPTOP")
        subtitle.setObjectName("subtitle")
        names.addWidget(subtitle)
        header.addLayout(names)
        header.addStretch()
        for text, tip, signal in (
            ("New", "Start a new conversation (saved history is kept)", self.new_conversation_requested),
            ("Status", "Open diagnostics", self.diagnostics_requested),
        ):
            button = QPushButton(text)
            button.setObjectName("flat")
            button.setToolTip(tip)
            button.clicked.connect(signal)
            header.addWidget(button)
        close = QPushButton("✕")
        close.setObjectName("flat")
        close.setToolTip("Hide (IGRUS keeps running)")
        close.clicked.connect(self.hide)
        header.addWidget(close)
        layout.addLayout(header)

        state = QHBoxLayout()
        state.setSpacing(7)
        self.dot = QLabel("●")
        state.addWidget(self.dot, 0, Qt.AlignTop)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        state.addWidget(self.status, 1)
        layout.addLayout(state)
        self.set_status("", theme.BLUE)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.shortcuts: list[QPushButton] = []
        for label, request in SHORTCUTS:
            chip = QPushButton(label)
            chip.setObjectName("chip")
            chip.setToolTip(request)
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda _checked=False, words=request: self.submitted.emit(words))
            chips.addWidget(chip)
            self.shortcuts.append(chip)
        chips.addStretch()
        layout.addLayout(chips)

        self._thinking = QTimer(self)
        self._thinking.setInterval(220)
        self._thinking.timeout.connect(self._pulse)
        self._pulses = 0

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.messages = QVBoxLayout(body)
        self.messages.setContentsMargins(0, 4, 8, 0)
        self.messages.setSpacing(10)
        self.messages.addStretch()
        self.empty_hint = QLabel("Nothing said yet. Type a request below, or pick a quick button above.")
        self.empty_hint.setObjectName("muted")
        self.empty_hint.setAlignment(Qt.AlignCenter)
        self.empty_hint.setWordWrap(True)
        self.messages.addWidget(self.empty_hint)  # item 1; messages follow it
        self.scroll.setWidget(body)
        self.scroll.verticalScrollBar().rangeChanged.connect(self._follow)
        layout.addWidget(self.scroll, 1)

        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Ask or tell me anything…")
        self.input.setMaxLength(8000)
        self.input.returnPressed.connect(self._submit)
        row.addWidget(self.input, 1)
        self.talk = QPushButton("Talk")
        self.talk.setToolTip("Speak your instruction. Press again to cancel.")
        self.talk.clicked.connect(self.talk_requested)
        self.talk.hide()  # shown only when voice input is available
        row.addWidget(self.talk)
        self.button = QPushButton("Send")
        self.button.setObjectName("primary")
        self.button.clicked.connect(self._button)
        row.addWidget(self.button)
        layout.addLayout(row)

    def set_status(self, text: str, colour: str = theme.BLUE) -> None:
        self.status.setText(text)
        self.dot.setStyleSheet(f"color: {colour}; font-size: 12px;")
        if hasattr(self, "emblem"):
            self.emblem.colour = QColor(colour)

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.button.setText("Stop" if busy else "Send")

    def add_message(self, role: str, text: str) -> QLabel:
        """role: user, assistant or error. Text is shown as plain text, never as markup."""
        self.empty_hint.hide()
        label = QLabel(text)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setObjectName(f"{role}Bubble")
        label.setMaximumWidth(self.width() - 90)
        self._fit(label)
        side = Qt.AlignRight if role == "user" else Qt.AlignLeft
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(3)
        who = {"user": "YOU", "assistant": "IGRUS", "error": "NOTICE"}.get(role, "IGRUS")
        caption = QLabel(f"{who}  ·  {time.strftime('%H:%M')}")
        caption.setObjectName("caption")
        column.addWidget(caption, 0, side)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if role == "user":
            row.addStretch()
        row.addWidget(label)
        if role != "user":
            row.addStretch()
        column.addLayout(row)
        self.messages.addWidget(holder)
        return label

    def begin_reply(self) -> None:
        self._streaming = self.add_message("assistant", "…")
        self._streaming.setProperty("empty", True)
        self._pulses = 0
        self._thinking.start()

    def _pulse(self) -> None:
        """Moving dots until the first words arrive."""
        if self._streaming is None or not self._streaming.property("empty"):
            self._thinking.stop()
            return
        self._pulses += 1
        self._streaming.setText("●" * (1 + self._pulses % 3))
        self._fit(self._streaming)

    def append_reply(self, piece: str) -> None:
        if self._streaming is None:
            return
        previous = "" if self._streaming.property("empty") else self._streaming.text()
        self._streaming.setProperty("empty", False)
        self._streaming.setText(previous + piece)
        self._fit(self._streaming)

    @staticmethod
    def _fit(label: QLabel) -> None:
        """Word-wrapped labels default to a narrow column; widen to the longest line."""
        label.ensurePolished()
        metrics = label.fontMetrics()
        longest = max((metrics.horizontalAdvance(line) for line in label.text().split("\n")), default=0)
        label.setMinimumWidth(min(longest + 34, label.maximumWidth()))

    def end_reply(self) -> None:
        self._thinking.stop()
        if self._streaming is not None and self._streaming.property("empty"):
            self._streaming.parentWidget().deleteLater()
        self._streaming = None

    def clear_messages(self) -> None:
        self._thinking.stop()
        self._streaming = None
        while self.messages.count() > 2:  # keep the stretch and the empty-conversation hint
            item = self.messages.takeAt(2)
            if item.widget():
                item.widget().deleteLater()
        self.empty_hint.show()

    def place_near(self, anchor: QRect) -> None:
        screen = QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = anchor.left() - self.width() - 8
        if x < area.left():
            x = anchor.right() + 8
        y = min(max(anchor.bottom() - self.height(), area.top() + 8), area.bottom() - self.height() - 8)
        self.move(max(area.left() + 8, min(x, area.right() - self.width() - 8)), y)

    def present(self) -> None:
        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self._fade = QPropertyAnimation(self, b"windowOpacity", self)
            self._fade.setDuration(160)
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._fade.start()
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def _follow(self, _minimum: int, maximum: int) -> None:
        self.scroll.verticalScrollBar().setValue(maximum)

    def _submit(self) -> None:
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.submitted.emit(text)

    def _button(self) -> None:
        if self.busy:
            self.stop_requested.emit()
        else:
            self._submit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self.visibility_changed.emit)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.visibility_changed.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and event.position().y() < self.HEADER:
            self._drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, event) -> None:
        self._drag = None

    def paintEvent(self, event) -> None:
        theme.paint_glass(self, radius=22)
