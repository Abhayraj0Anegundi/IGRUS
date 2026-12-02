"""The guided voice test records only codes and numbers. It does not judge any voice."""

from __future__ import annotations

import importlib.util
from datetime import datetime
from pathlib import Path

spec = importlib.util.spec_from_file_location("voice_check", Path(__file__).parents[1] / "tools" / "voice_check.py")
voice_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(voice_check)


def test_the_log_is_counted_from_the_start_time():
    lines = [
        "2026-12-01 10:00:00,100 INFO igrus.controller: Wake check: matched (0.9s of audio, 0.5s to check)",
        "2026-12-01 10:05:00,100 INFO igrus.controller: Wake check: no match (1.0s of audio, 0.7s to check)",
        "2026-12-01 10:06:00,100 INFO igrus.controller: Wake check: matched (1.0s of audio, 0.3s to check)",
        "2026-12-01 10:06:01,000 INFO igrus.controller: Activated by wake word",
        "Traceback (most recent call last):",
    ]
    assert voice_check.wake_events(lines, datetime(2026, 12, 1, 10, 1)) == (1, 2, [0.7, 0.3])


def test_only_codes_and_numbers_are_saved(tmp_path):
    def ask(prompt):
        if "[y/n/s]" in prompt:
            return "y"
        if "[p/w/n/s]" in prompt:
            return "p"
        return "4" if "[1/2/3/4/5/s]" in prompt else "my private words"

    rows = voice_check.run(ask=ask, say=lambda text: None, log=lambda: [])
    assert sum(r["test"] == "wake" and r["condition"] == "quiet" for r in rows) == 20
    assert sum(r["test"] == "request" and r["condition"] == "quiet" for r in rows) == 20
    text = voice_check.save(rows, tmp_path).read_text(encoding="utf-8")
    assert "my private words" not in text
    assert "wake       quiet  20 of 20" in voice_check.summary(rows)


def test_nothing_suggested_can_destroy_anything():
    said = " ".join(words.lower() for words, _ in voice_check.REQUESTS + voice_check.PHRASINGS)
    for risky in ("delete", "shut down", "restart", "close", "type ", "send", "press enter"):
        assert risky not in said
