"""Memories, reminders, permissions and the activity log (SQLite, this laptop only)."""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..memory.schema import migrate


@dataclass(frozen=True)
class Reminder:
    id: int
    text: str
    due: datetime  # local time
    repeat: str  # "", "daily" or "weekly"


class PersonalStore:
    def __init__(self, path: Path | str) -> None:
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, timeout=5)
        with self._lock, self._db:
            self._db.execute("PRAGMA secure_delete=ON")
        with self._lock:
            migrate(self._db)

    def _run(self, sql: str, *args):
        with self._lock, self._db:
            return self._db.execute(sql, args).lastrowid

    def _rows(self, sql: str, *args) -> list:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    # memories
    def remember(self, text: str, project: str = "") -> int:
        return self._run("INSERT INTO memories (created, text, project) VALUES (?,?,?)",
                         datetime.now().isoformat(timespec="seconds"), text, project)

    def memories(self, project: str = "") -> list[tuple[int, str]]:
        """General memories, or the notes of one project."""
        return self._rows("SELECT id, text FROM memories WHERE project=? ORDER BY id", project)

    def project_memories(self) -> list[tuple[int, str, str]]:
        return self._rows("SELECT id, text, project FROM memories WHERE project<>'' ORDER BY project, id")

    def edit_memory(self, memory_id: int, text: str) -> None:
        self._run("UPDATE memories SET text=? WHERE id=?", text, memory_id)

    def forget(self, memory_id: int) -> None:
        self._run("DELETE FROM memories WHERE id=?", memory_id)

    def forget_all(self) -> None:
        self._run("DELETE FROM memories")

    # reminders
    def add_reminder(self, text: str, due: datetime, repeat: str = "") -> int:
        return self._run("INSERT INTO reminders (text, due, repeat) VALUES (?,?,?)",
                         text, due.isoformat(timespec="seconds"), repeat)

    def reminders(self) -> list[Reminder]:
        return [Reminder(i, t, datetime.fromisoformat(d), r)
                for i, t, d, r in self._rows("SELECT id, text, due, repeat FROM reminders ORDER BY due")]

    def reschedule(self, reminder_id: int, due: datetime) -> None:
        self._run("UPDATE reminders SET due=? WHERE id=?", due.isoformat(timespec="seconds"), reminder_id)

    def delete_reminder(self, reminder_id: int) -> None:
        self._run("DELETE FROM reminders WHERE id=?", reminder_id)

    # permissions ("Always allow" only; "once" is never stored)
    def allowed(self, target: str) -> bool:
        return bool(self._rows("SELECT 1 FROM permissions WHERE target=?", target))

    def allow(self, target: str, label: str) -> None:
        self._run("INSERT OR REPLACE INTO permissions VALUES (?,?,?)",
                  target, label, datetime.now().isoformat(timespec="seconds"))

    def permissions(self) -> list[tuple[str, str]]:
        return self._rows("SELECT target, label FROM permissions ORDER BY label")

    def revoke(self, target: str) -> None:
        self._run("DELETE FROM permissions WHERE target=?", target)

    # activity
    def log(self, action: str, target: str, result: str) -> None:
        self._run("INSERT INTO activity (at, action, target, result) VALUES (?,?,?,?)",
                  datetime.now().isoformat(timespec="seconds"), action, target, result)

    def scrub_activity(self) -> None:
        """Keep when and what kind of thing happened; remove every copied word."""
        self._run("UPDATE activity SET target='', result=''")

    def activity(self, limit: int = 20) -> list[tuple[str, str, str, str]]:
        return self._rows("SELECT at, action, target, result FROM activity ORDER BY id DESC LIMIT ?", limit)

    def close(self) -> None:
        with self._lock:
            self._db.close()
