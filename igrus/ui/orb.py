"""The floating IGRUS reactor.

The animation reflects the assistant's state. While listening the waveform follows the microphone
level; the speaking animation is not driven by the audio.
"""

from __future__ import annotations

import math
import time
from enum import Enum

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import theme


class State(str, Enum):
    IDLE = "Standing by"
    AWAITING = "Awaiting your instruction"
    LISTENING = "Listening"
    TRANSCRIBING = "Working out what you said"
    THINKING = "Thinking"
    SPEAKING = "Speaking"
    EXECUTING = "Working on a task"
    PERMISSION = "Waiting for your answer"
    ERROR = "Something went wrong"
    OFFLINE = "Local AI unavailable"


_COLOURS = {
    State.IDLE: theme.BLUE,
    State.AWAITING: theme.CYAN,
    State.LISTENING: theme.GREEN,
    State.TRANSCRIBING: theme.VIOLET,
    State.THINKING: theme.VIOLET,
    State.SPEAKING: theme.CYAN,
    State.EXECUTING: theme.BLUE,
    State.PERMISSION: theme.AMBER,
    State.ERROR: theme.RED,
    State.OFFLINE: theme.MUTED,
}
_QUIET = (State.IDLE, State.OFFLINE)
_BUSY = (State.THINKING, State.TRANSCRIBING, State.EXECUTING)


def _faded(colour: QColor, alpha: float) -> QColor:
    result = QColor(colour)
    result.setAlpha(max(0, min(255, int(alpha))))
    return result


def draw_reactor(painter: QPainter, centre: QPointF, scale: float, colour: QColor, turn: float, t: float,
                 state: State, level: float = 0.0) -> None:
    """Everything is drawn for a 75-pixel radius, then scaled."""
    painter.save()
    painter.translate(centre)
    painter.scale(scale, scale)
    origin = QPointF(0, 0)
    busy, quiet = state in _BUSY, state in _QUIET
    breath = (math.sin(t * (1.4 if quiet else 4.0)) + 1) / 2
    second = QColor(theme.VIOLET if colour.name() != QColor(theme.VIOLET).name() else theme.CYAN)

    halo = QRadialGradient(origin, 74)
    halo.setColorAt(0.2, _faded(colour, 95 + 55 * breath))
    halo.setColorAt(0.62, _faded(colour, 30 + 20 * breath))
    halo.setColorAt(1.0, _faded(colour, 0))
    painter.setPen(Qt.NoPen)
    painter.setBrush(halo)
    painter.drawEllipse(origin, 74, 74)
    plate = QRadialGradient(origin, 62)
    plate.setColorAt(0.0, QColor(8, 14, 32, 235))
    plate.setColorAt(1.0, QColor(6, 10, 24, 170))
    painter.setBrush(plate)
    painter.drawEllipse(origin, 60, 60)
    painter.setBrush(Qt.NoBrush)

    # fine outer dial with a bright sweep
    for i in range(72):
        angle = i * math.tau / 72
        sweep = max(0.0, math.cos(angle - turn)) ** 6
        long = i % 6 == 0
        painter.setPen(QPen(_faded(colour, 40 + 190 * sweep), 1.4 if long else 0.9, Qt.SolidLine, Qt.RoundCap))
        inner = 63 if long else 65.5
        painter.drawLine(QPointF(inner * math.cos(angle), inner * math.sin(angle)),
                         QPointF(69 * math.cos(angle), 69 * math.sin(angle)))

    # segmented rings turning against each other
    degrees = math.degrees(turn)
    for radius, width, spans, direction, tone, alpha in (
            (57, 3.2, ((0, 70), (130, 40), (200, 95)), 1.0, colour, 225),
            (51, 1.2, ((40, 130), (220, 60)), -1.6, second, 210),
            (45, 5.0, tuple((i * 45, 22) for i in range(8)), 0.55, colour, 70),
    ):
        painter.setPen(QPen(_faded(tone, alpha), width, Qt.SolidLine, Qt.FlatCap))
        box = QRectF(-radius, -radius, 2 * radius, 2 * radius)
        for start, span in spans:
            painter.drawArc(box, int((start - direction * degrees) * 16), span * 16)

    # waveform around the core
    bars = 56
    for i in range(bars):
        angle = i * math.tau / bars
        if state is State.LISTENING:
            amount = (0.25 + level) * abs(math.sin(t * 11 + i * 0.9) * math.sin(i * 0.37 + t * 3))
        elif state is State.SPEAKING:
            amount = 0.9 * abs(math.sin(t * 7 + i * 0.55) * math.sin(t * 2.3 + i * 0.21))
        elif busy:
            amount = 0.75 * max(0.0, math.cos(angle - turn * 2.2)) ** 8
        elif state is State.AWAITING:
            amount = 0.3 * breath
        else:
            amount = 0.07
        length = 2 + 11 * min(amount, 1.0)
        painter.setPen(QPen(_faded(colour, 110 + 145 * min(amount * 1.4, 1.0)), 1.7, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(QPointF(29 * math.cos(angle), 29 * math.sin(angle)),
                         QPointF((29 + length) * math.cos(angle), (29 + length) * math.sin(angle)))

    # orbiting sparks
    painter.setPen(Qt.NoPen)
    for i, (radius, speed, size) in enumerate(((54, 1.7, 2.4), (48, -2.3, 1.8), (62, 1.1, 1.6), (41, -1.3, 1.4))):
        angle = turn * speed + i * 1.9
        for trail in range(6):
            behind = angle - math.copysign(trail * 0.075, speed)
            painter.setBrush(_faded(QColor("#ffffff") if trail == 0 else colour, 235 - 38 * trail))
            painter.drawEllipse(QPointF(radius * math.cos(behind), radius * math.sin(behind)),
                                size * (1 - trail * 0.12), size * (1 - trail * 0.12))

    # core
    radius = 21 + 2.5 * breath + (7 * level if state is State.LISTENING else 0)
    core = QRadialGradient(QPointF(-radius * 0.25, -radius * 0.3), radius * 1.35)
    core.setColorAt(0.0, QColor(255, 255, 255, 250))
    core.setColorAt(0.28, _faded(colour.lighter(150), 250))
    core.setColorAt(0.68, _faded(colour, 245))
    core.setColorAt(1.0, QColor(10, 14, 40, 245))
    painter.setBrush(core)
    painter.drawEllipse(origin, radius, radius)

    hexagon = QPainterPath()
    for i in range(7):
        angle = i * math.tau / 6 - turn * 0.8
        point = QPointF(13 * math.cos(angle), 13 * math.sin(angle))
        hexagon.moveTo(point) if i == 0 else hexagon.lineTo(point)
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, 175), 1.3))
    painter.drawPath(hexagon)
    painter.restore()


class Orb(QWidget):
    clicked = Signal()
    context_requested = Signal(QPoint)
    moved = Signal()

    SIZE = 150

    def __init__(self) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.PointingHandCursor)
        self.state = State.IDLE
        self.level = 0.0  # microphone loudness 0..1 while listening
        self._level = 0.0  # smoothed
        self._shown = QColor(theme.BLUE)  # eases towards the state's colour
        self._turn = 0.0
        self._last = time.monotonic()
        self._press: QPoint | None = None
        self._dragged = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)
        self.set_state(State.IDLE)
        self.move_home()

    def move_home(self) -> None:
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - self.SIZE - 10, area.bottom() - self.SIZE - 10)

    def present(self) -> None:
        """Show it on top, and bring it home if it was left where no screen can show all of it."""
        if not any(s.availableGeometry().contains(self.frameGeometry()) for s in QGuiApplication.screens()):
            self.move_home()
        self.show()
        self.raise_()

    def colour(self) -> str:
        return _COLOURS[self.state]

    def set_state(self, state: State) -> None:
        self.state = state
        self.setToolTip(f"IGRUS: {state.value}")
        # Slower frame rate while idle to save battery.
        self._timer.setInterval(125 if state in _QUIET else 30)
        self.update()

    def showEvent(self, event) -> None:
        self._last = time.monotonic()
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        now = time.monotonic()
        step = min(now - self._last, 0.1)
        self._last = now
        self._turn += step * (0.45 if self.state in _QUIET else 2.1 if self.state in _BUSY else 1.1)
        self._level += (self.level - self._level) * min(1.0, step * 14)
        target = QColor(_COLOURS[self.state])
        ease = min(1.0, step * 8) if step else 1.0
        self._shown = QColor(*(int(a + (b - a) * ease) for a, b in zip(self._shown.getRgb()[:3],
                                                                       target.getRgb()[:3])))
        draw_reactor(painter, QPointF(self.width() / 2, self.height() / 2), self.SIZE / 150, self._shown,
                     self._turn, now, self.state, self._level)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._press = event.globalPosition().toPoint() - self.pos()
            self._dragged = False

    def mouseMoveEvent(self, event) -> None:
        if self._press is None:
            return
        target = event.globalPosition().toPoint() - self._press
        if self._dragged or (target - self.pos()).manhattanLength() > 5:
            self._dragged = True
            self.move(target)
            self.moved.emit()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._press is not None:
            self._press = None
            if not self._dragged:
                self.clicked.emit()

    def contextMenuEvent(self, event) -> None:
        self.context_requested.emit(event.globalPos())
