"""See, edit and delete memories, reminders and permissions."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from . import theme


class ManageWindow(QWidget):
    def __init__(self) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("IGRUS memory and reminders")
        self.resize(480, 520)
        self.store = None
        self.changed = lambda: None
        self._drag = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 16)
        header = QHBoxLayout()
        title = QLabel("MEMORY CORE")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch()
        close = QPushButton("✕")
        close.setObjectName("flat")
        close.clicked.connect(self.hide)
        header.addWidget(close)
        layout.addLayout(header)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll)
        self.delete_all = QPushButton("Delete all memories")
        self.delete_all.clicked.connect(self._delete_all)
        layout.addWidget(self.delete_all, 0, Qt.AlignRight)

    def refresh(self) -> None:
        if self.store is None:
            return
        body = QWidget()
        rows = QVBoxLayout(body)
        rows.setContentsMargins(0, 0, 6, 0)
        self.items: list[str] = []

        def heading(text: str) -> None:
            label = QLabel(text)
            label.setObjectName("heading")
            rows.addWidget(label)

        def row(text: str, buttons: list) -> None:
            line = QHBoxLayout()
            label = QLabel(text)
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            line.addWidget(label, 1)
            for name, action in buttons:
                button = QPushButton(name)
                button.clicked.connect(lambda _checked=False, a=action: a())
                line.addWidget(button, 0, Qt.AlignTop)
            rows.addLayout(line)
            self.items.append(text)

        def empty() -> None:
            label = QLabel("Nothing here.")
            label.setObjectName("muted")
            rows.addWidget(label)

        heading("Things I remember")
        memories = self.store.memories()
        for memory_id, text in memories:
            row(text, [("Edit", lambda i=memory_id, t=text: self._edit(i, t)),
                       ("Delete", lambda i=memory_id: self._do(self.store.forget, i))])
        if not memories:
            empty()
        notes = self.store.project_memories()
        if notes:
            heading("Project notes")
            for memory_id, text, project in notes:
                row(f"{Path(project).name}: {text}",
                    [("Delete", lambda i=memory_id: self._do(self.store.forget, i))])
        heading("Reminders")
        reminders = self.store.reminders()
        for item in reminders:
            repeat = f", {item.repeat}" if item.repeat else ""
            row(f"{item.text}\n{item.due:%a %d %b, %I:%M %p}{repeat}",
                [("Delete", lambda i=item.id: self._do(self.store.delete_reminder, i))])
        if not reminders:
            empty()
        heading("Always allowed")
        permissions = self.store.permissions()
        for target, label in permissions:
            row(label, [("Revoke", lambda t=target: self._do(self.store.revoke, t))])
        if not permissions:
            empty()
        heading("Recent activity")
        for at, action, target, result in self.store.activity(8):
            extra = (f": {target}" if target else "") + (f" ({result})" if result else "")
            line = QLabel(f"{at[5:16].replace('T', ' ')}  {action}{extra}")
            line.setObjectName("muted")
            line.setWordWrap(True)
            line.setTextFormat(Qt.PlainText)
            rows.addWidget(line)
        rows.addStretch()
        self.scroll.setWidget(body)

    def _do(self, action, *args) -> None:
        action(*args)
        self.changed()
        self.refresh()

    def _edit(self, memory_id: int, text: str) -> None:
        new, ok = QInputDialog.getText(self, "IGRUS", "Edit memory:", QLineEdit.Normal, text)
        if ok and new.strip():
            self._do(self.store.edit_memory, memory_id, new.strip()[:300])

    def _delete_all(self) -> None:
        answer = QMessageBox.question(self, "IGRUS", "Delete every memory?",
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            self._do(self.store.forget_all)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and event.position().y() < 48:
            self._drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, event) -> None:
        self._drag = None

    def paintEvent(self, event) -> None:
        theme.paint_glass(self)
