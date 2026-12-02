"""Diagnostics panel: the live status of every component."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import diagnostics
from . import theme

_COLOURS = {
    diagnostics.OK: theme.GREEN,
    diagnostics.WARNING: theme.AMBER,
    diagnostics.ERROR: theme.RED,
    diagnostics.NOT_INSTALLED: theme.MUTED,
}


class DiagnosticsWindow(QWidget):
    refresh_requested = Signal()
    open_logs_requested = Signal()

    def __init__(self) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("IGRUS diagnostics")
        self.setFixedWidth(520)
        self.rows: dict[str, tuple[QLabel, QLabel]] = {}
        self._drag = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 16)
        header = QHBoxLayout()
        title = QLabel("DIAGNOSTICS")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        close = QPushButton("✕")
        close.setObjectName("flat")
        close.clicked.connect(self.hide)
        header.addWidget(close)
        layout.addLayout(header)

        self.grid = QGridLayout()
        self.grid.setColumnStretch(2, 1)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(8)
        layout.addLayout(self.grid)

        buttons = QHBoxLayout()
        buttons.addStretch()
        for text, signal in (("Open log folder", self.open_logs_requested), ("Check again", self.refresh_requested)):
            button = QPushButton(text)
            button.clicked.connect(signal)
            buttons.addWidget(button)
        layout.addLayout(buttons)

    def update_status(self, statuses: list[diagnostics.Status]) -> None:
        for status in statuses:
            if status.component not in self.rows:
                row = len(self.rows)
                name, state, detail = QLabel(status.component), QLabel(), QLabel()
                detail.setObjectName("muted")
                detail.setTextFormat(Qt.PlainText)
                detail.setWordWrap(True)
                name.setObjectName("heading")
                # centred together, so a small detail line sits level with its larger label and status
                self.grid.addWidget(name, row, 0, Qt.AlignVCenter)
                self.grid.addWidget(state, row, 1, Qt.AlignVCenter)
                self.grid.addWidget(detail, row, 2, Qt.AlignVCenter)
                self.rows[status.component] = (state, detail)
            state, detail = self.rows[status.component]
            state.setText(f"● {status.state}")
            state.setStyleSheet(f"color: {_COLOURS[status.state]};")
            detail.setText(status.detail)
        self.adjustSize()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, event) -> None:
        self._drag = None

    def paintEvent(self, event) -> None:
        theme.paint_glass(self)
