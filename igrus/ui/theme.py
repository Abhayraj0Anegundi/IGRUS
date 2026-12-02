"""Colours, stylesheet and the shared holographic surface."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QConicalGradient, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

NAVY = "#0a1024"
BLACK = "#04060d"
BLUE = "#3d7bff"
CYAN = "#2ee6ff"
VIOLET = "#9d6bff"
TEXT = "#eaf4ff"
MUTED = "#8ea6cc"
AMBER = "#ffb84d"
RED = "#ff5c7a"
GREEN = "#37f0a4"

ACCENTS = {"info": CYAN, "success": GREEN, "warning": AMBER, "error": RED,
           "permission": BLUE, "reminder": VIOLET}
GLYPHS = {"info": "◆", "success": "✓", "warning": "▲", "error": "✕", "permission": "?", "reminder": "⏰"}

HEADING_FONT = "Bahnschrift"  # part of Windows; falls back to Segoe UI

STYLE = f"""
QWidget {{ color: {TEXT}; font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 13px; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-family: "{HEADING_FONT}"; font-size: 18px; font-weight: 700; letter-spacing: 6px; color: {CYAN}; }}
QLabel#subtitle {{ font-family: "{HEADING_FONT}"; font-size: 9px; letter-spacing: 3px; color: {MUTED}; }}
QLabel#heading {{ font-family: "{HEADING_FONT}"; font-size: 14px; font-weight: 600; letter-spacing: 1px; }}
QLabel#muted {{ color: {MUTED}; font-size: 11px; }}
QLabel#caption {{ font-family: "{HEADING_FONT}"; color: {MUTED}; font-size: 9px; letter-spacing: 2px; }}
QLabel#userBubble {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(61,123,255,150), stop:1 rgba(157,107,255,140));
    border: 1px solid rgba(160,190,255,120); border-radius: 16px; border-top-right-radius: 4px; padding: 9px 13px; }}
QLabel#assistantBubble {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(46,230,255,30), stop:1 rgba(255,255,255,10));
    border: 1px solid rgba(46,230,255,60); border-left: 2px solid {CYAN};
    border-radius: 16px; border-top-left-radius: 4px; padding: 9px 13px; }}
QLabel#errorBubble {{ background: rgba(255,92,122,34); border: 1px solid rgba(255,92,122,120);
    border-left: 2px solid {RED}; border-radius: 16px; border-top-left-radius: 4px; padding: 9px 13px; }}
QPushButton {{ background: rgba(46,230,255,20); border: 1px solid rgba(46,230,255,90);
    border-radius: 10px; padding: 6px 13px; }}
QPushButton:hover {{ background: rgba(46,230,255,60); border-color: {CYAN}; }}
QPushButton:pressed {{ background: rgba(46,230,255,100); }}
QPushButton:disabled {{ color: {MUTED}; border-color: rgba(142,166,204,60); }}
QPushButton#primary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {BLUE}, stop:1 {VIOLET});
    border: none; font-weight: 600; padding: 8px 18px; }}
QPushButton#primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #5a93ff, stop:1 #b48cff); }}
QPushButton#chip {{ background: rgba(255,255,255,10); border: 1px solid rgba(157,107,255,90);
    border-radius: 12px; padding: 4px 11px; font-size: 11px; color: {TEXT}; }}
QPushButton#chip:hover {{ background: rgba(157,107,255,70); border-color: {VIOLET}; }}
QPushButton#flat {{ background: transparent; border: none; color: {MUTED}; padding: 3px 8px; }}
QPushButton#flat:hover {{ color: {TEXT}; background: rgba(255,255,255,26); }}
QLineEdit {{ background: rgba(0,0,0,130); border: 1px solid rgba(46,230,255,70); border-radius: 15px;
    padding: 9px 14px; selection-background-color: {BLUE}; }}
QLineEdit:focus {{ border-color: {CYAN}; background: rgba(46,230,255,16); }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 7px; margin: 0; }}
QScrollBar::handle:vertical {{ background: rgba(46,230,255,80); border-radius: 3px; min-height: 28px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QMenu {{ background: {NAVY}; border: 1px solid rgba(46,230,255,90); border-radius: 8px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px; border-radius: 6px; }}
QMenu::item:selected {{ background: rgba(61,123,255,130); }}
QMenu::item:disabled {{ color: {MUTED}; }}
QMenu::separator {{ height: 1px; background: rgba(46,230,255,50); margin: 5px 8px; }}
QToolTip {{ background: {NAVY}; color: {TEXT}; border: 1px solid {CYAN}; padding: 4px 8px; }}
QMessageBox, QInputDialog {{ background: {NAVY}; }}
"""


def _colour(value: str, alpha: int) -> QColor:
    colour = QColor(value)
    colour.setAlpha(alpha)
    return colour


def paint_glass(widget: QWidget, accent: str = CYAN, radius: float = 18.0, edge_bar: bool = False) -> None:
    """Deep translucent surface with a faint grid, coloured light, a gradient frame and corner brackets."""
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.Antialiasing)
    rect = QRectF(widget.rect()).adjusted(2.5, 2.5, -2.5, -2.5)
    shape = QPainterPath()
    shape.addRoundedRect(rect, radius, radius)

    fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
    for stop, value, alpha in ((0.0, "#121c3c", 247), (0.5, NAVY, 248), (1.0, BLACK, 252)):
        fill.setColorAt(stop, _colour(value, alpha))
    painter.fillPath(shape, fill)

    painter.save()
    painter.setClipPath(shape)
    painter.setPen(QPen(_colour(CYAN, 11), 1))
    step = 26
    for x in range(int(rect.left()), int(rect.right()), step):
        painter.drawLine(x, int(rect.top()), x, int(rect.bottom()))
    for y in range(int(rect.top()), int(rect.bottom()), step):
        painter.drawLine(int(rect.left()), y, int(rect.right()), y)
    for centre, value, alpha, reach in ((rect.topLeft(), accent, 58, 0.85), (rect.bottomRight(), VIOLET, 48, 0.8)):
        light = QRadialGradient(centre, max(rect.width() * reach, 120))
        light.setColorAt(0.0, _colour(value, alpha))
        light.setColorAt(1.0, _colour(value, 0))
        painter.fillPath(shape, light)
    painter.restore()

    # soft glow just inside the frame
    painter.setBrush(Qt.NoBrush)
    for inset, alpha in ((2.5, 16), (1.2, 30)):
        painter.setPen(QPen(_colour(accent, alpha), 2.4))
        painter.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), radius - inset, radius - inset)
    frame = QConicalGradient(rect.center(), 130)
    for stop, value, alpha in ((0.0, accent, 235), (0.25, accent, 45), (0.5, VIOLET, 210), (0.75, accent, 45),
                               (1.0, accent, 235)):
        frame.setColorAt(stop, _colour(value, alpha))
    painter.setPen(QPen(QBrush(frame), 1.4))
    painter.drawRoundedRect(rect, radius, radius)

    # corner brackets
    painter.setPen(QPen(_colour(accent, 240), 2.2, Qt.SolidLine, Qt.RoundCap))
    size = radius * 1.7
    for box, start in ((QRectF(rect.left(), rect.top(), size, size), 100),
                       (QRectF(rect.right() - size, rect.bottom() - size, size, size), 280)):
        painter.drawArc(box, start * 16, 70 * 16)
    painter.drawLine(QPointF(rect.left() + radius + 8, rect.top()), QPointF(rect.left() + radius + 54, rect.top()))
    painter.setPen(QPen(_colour(VIOLET, 230), 2.2, Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(rect.right() - radius - 54, rect.bottom()),
                     QPointF(rect.right() - radius - 8, rect.bottom()))

    if edge_bar:
        bar = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        bar.setColorAt(0.0, _colour(accent, 255))
        bar.setColorAt(1.0, _colour(accent, 40))
        painter.setPen(Qt.NoPen)
        painter.setBrush(bar)
        painter.drawRoundedRect(QRectF(rect.left() + 4, rect.top() + 15, 3, max(rect.height() - 30, 6)), 1.5, 1.5)


def app_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    centre = QPointF(32, 32)
    glow = QRadialGradient(centre, 31)
    glow.setColorAt(0.0, QColor("#f2feff"))
    glow.setColorAt(0.25, QColor(CYAN))
    glow.setColorAt(0.6, QColor(BLUE))
    glow.setColorAt(1.0, QColor(NAVY))
    painter.setPen(Qt.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(centre, 30, 30)
    painter.setBrush(Qt.NoBrush)
    for value, start in ((CYAN, 20), (VIOLET, 200)):
        painter.setPen(QPen(QColor(value), 4, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(QRectF(4, 4, 56, 56), start * 16, 130 * 16)
    painter.end()
    return QIcon(pixmap)
