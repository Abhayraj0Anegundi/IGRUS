"""Kokoro is the voice, the Windows voice is the fallback, and Piper is gone."""

from __future__ import annotations

from pathlib import Path

import pytest

from igrus import app
from igrus.config import Settings
from igrus.voice import models

ROOT = Path(__file__).resolve().parents[1]


def test_kokoro_falls_back_to_the_windows_voice(monkeypatch):
    monkeypatch.setattr(models, "has_kokoro", lambda settings: True)
    first, fallback = app.voice_commands(Settings())
    assert any("kokoro_worker.py" in part for part in first)
    assert fallback[0] == "powershell.exe" and any("speech_worker.ps1" in part for part in fallback)


def test_without_kokoro_or_when_chosen_the_windows_voice_is_used(monkeypatch):
    monkeypatch.setattr(models, "has_kokoro", lambda settings: False)
    assert app.voice_commands(Settings()) == (None, None)  # the speech engine then uses the Windows voice
    monkeypatch.setattr(models, "has_kokoro", lambda settings: True)
    assert app.voice_commands(Settings(voice_engine="windows")) == (None, None)


@pytest.mark.parametrize(("engine", "installed", "expected"), [
    ("kokoro", True, "Kokoro voice"),
    ("kokoro", False, "Windows voice"),
    ("windows", True, "Windows voice"),
])
def test_status_names_the_voice_really_used(controller, monkeypatch, engine, installed, expected):
    monkeypatch.setattr(models, "has_kokoro", lambda settings: installed)
    controller.settings.voice_engine = engine
    status = next(s for s in controller.all_statuses() if s.component == "Text-to-speech")
    assert status.detail.startswith(expected)
    assert ("not downloaded" in status.detail) == (engine == "kokoro" and not installed)


def test_an_old_piper_setting_becomes_kokoro():
    assert Settings(voice_engine="piper").validate().voice_engine == "kokoro"


def test_nothing_imports_or_requires_piper():
    for path in (ROOT / "igrus").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "import piper" not in text and "from piper" not in text, path
    for name in ("requirements.txt", "requirements.lock"):
        assert "piper" not in (ROOT / name).read_text(encoding="utf-8").lower(), name
