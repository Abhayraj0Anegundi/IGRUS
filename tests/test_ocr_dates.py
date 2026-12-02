"""Scanned pages, images and date filters. The recognition test uses Windows' real engine."""

from __future__ import annotations

import os
from datetime import datetime, timedelta

import pytest

from igrus.core.tools import ToolError
from igrus.files import documents, ocr
from igrus.files.access import Access


def draw(path, text):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter

    image = QImage(1200, 300, QImage.Format_RGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    painter.setPen(QColor("black"))
    painter.setFont(QFont("Arial", 48))
    painter.drawText(image.rect(), Qt.AlignCenter, text)
    painter.end()
    assert image.save(str(path))


@pytest.fixture
def real_font(qapp):
    from PySide6.QtGui import QFontDatabase

    # The offscreen platform used in tests has no fonts of its own.
    for name in ("arial.ttf", "segoeui.ttf"):
        QFontDatabase.addApplicationFont(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", name))


def test_text_is_read_from_a_real_image(real_font, tmp_path):
    path = tmp_path / "notice.png"
    draw(path, "Submission deadline is Friday")
    try:
        document = documents.extract(Access(lambda: [str(tmp_path)]), path)
    except ToolError as exc:
        pytest.skip(f"Windows text recognition is not available here: {exc}")
    assert "deadline" in document.text.lower() and "friday" in document.text.lower()
    assert "not understood" in document.note


def test_a_scanned_pdf_falls_back_to_recognition(tmp_path, monkeypatch):
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    path = tmp_path / "scan.pdf"
    with open(path, "wb") as handle:
        writer.write(handle)
    monkeypatch.setattr(ocr, "recognise", lambda p: "Recognised words")
    document = documents.extract(Access(lambda: [str(tmp_path)]), path)
    assert document.text == "Recognised words" and "scanned" in document.note


def test_recognition_needs_permission_too(tmp_path):
    path = tmp_path / "x.png"
    path.write_bytes(b"x")
    with pytest.raises(ToolError, match="permission"):
        documents.extract(Access(lambda: []), path)


NOW = datetime(2026, 11, 29, 15, 0)  # a Sunday


@pytest.mark.parametrize("text,start,end", [
    ("files from today", datetime(2026, 11, 29), NOW),
    ("what i worked on yesterday", datetime(2026, 11, 28), datetime(2026, 11, 29)),
    ("documents from last week", datetime(2026, 11, 16), datetime(2026, 11, 23)),
    ("reports from last month", datetime(2026, 10, 1), datetime(2026, 11, 1)),
])
def test_date_words(text, start, end):
    assert documents.date_range(text, NOW) == (start, end)


def test_search_by_date(tmp_path):
    new, old = tmp_path / "report_new.txt", tmp_path / "report_old.txt"
    new.write_text("a", encoding="utf-8")
    old.write_text("b", encoding="utf-8")
    then = (datetime.now() - timedelta(days=90)).timestamp()
    os.utime(old, (then, then))
    access = Access(lambda: [str(tmp_path)])
    assert [m.path.name for m in documents.search(access, "find my report from today")[0]] == ["report_new.txt"]
    assert [m.path.name for m in documents.search(access, "find my files from today")[0]] == ["report_new.txt"]
