"""Database version and upgrades. Add a step here whenever a table changes; never edit an old step."""

from __future__ import annotations

import sqlite3

STEPS = [
    # 1: the tables as they existed up to version 0.12
    [
        "CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,"
        " role TEXT NOT NULL CHECK (role IN ('user','assistant')), content TEXT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY, created TEXT, text TEXT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS reminders (id INTEGER PRIMARY KEY, text TEXT NOT NULL, due TEXT NOT NULL,"
        " repeat TEXT NOT NULL DEFAULT '')",
        "CREATE TABLE IF NOT EXISTS permissions (target TEXT PRIMARY KEY, label TEXT, granted TEXT)",
        "CREATE TABLE IF NOT EXISTS activity (id INTEGER PRIMARY KEY, at TEXT, action TEXT, target TEXT,"
        " result TEXT)",
    ],
    # 2: notes that belong to one project
    ["ALTER TABLE memories ADD COLUMN project TEXT NOT NULL DEFAULT ''"],
]
VERSION = len(STEPS)


def migrate(db: sqlite3.Connection) -> int:
    """Bring a database up to date. Each step is one transaction. Refuses a newer database."""
    current = db.execute("PRAGMA user_version").fetchone()[0]
    if current > VERSION:
        raise sqlite3.DatabaseError("This database was written by a newer version of IGRUS.")
    for number in range(current, VERSION):
        with db:
            for statement in STEPS[number]:
                db.execute(statement)
            db.execute(f"PRAGMA user_version = {number + 1}")
    return VERSION
