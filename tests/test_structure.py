"""Online tools in the registry, database versioning and orb states."""

from __future__ import annotations

import sqlite3

import pytest

from igrus.memory import schema
from igrus.memory.store import HistoryStore
from igrus.online import web
from igrus.ui.orb import State


def test_online_tools_are_registered_and_logged(controller, wait_for):
    names = set(controller.registry.tools)
    assert {"online.weather", "online.market", "online.news", "online.search", "files.read",
            "workspace.create", "system.read"} <= names
    controller.fetch_weather = lambda city: f"Fine in {city}."
    controller.send("weather in Pune")
    wait_for(lambda: controller.cancel is None)
    assert controller.assistant.store.activity()[0][1:] == ("tool", "online.weather", "ok")
    wait_for(lambda: controller.cards.get("weather") is not None)
    assert "Open-Meteo" in controller.cards.get("weather").notice.message


def test_a_tool_failure_keeps_its_message_and_shows_the_error_state(controller, wait_for):
    def broken(city):
        raise web.LookupFailed("I could not reach the weather service.")

    controller.fetch_weather = broken
    controller.send("weather in Pune")
    wait_for(lambda: controller.cancel is None)
    assert "could not reach the weather service" in controller.cards.get("request").notice.message
    assert controller.current_state() is State.ERROR


def test_orb_shows_that_an_answer_is_awaited(controller):
    controller.send("create a new project called Demo")
    assert controller.current_state() is State.PERMISSION
    controller.send("cancel")
    assert controller.current_state() is not State.PERMISSION


def test_database_is_versioned_and_old_data_survives(tmp_path):
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)  # as written by 0.12, without a version
    db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,"
               " role TEXT NOT NULL, content TEXT NOT NULL)")
    db.execute("INSERT INTO messages (created_at, role, content) VALUES ('x','user','hello')")
    db.commit()
    db.close()
    store = HistoryStore(path)
    assert store.recent()[0]["content"] == "hello"
    store.close()
    db = sqlite3.connect(path)
    assert db.execute("PRAGMA user_version").fetchone()[0] == schema.VERSION
    db.execute("PRAGMA user_version = 99")
    db.commit()
    with pytest.raises(sqlite3.DatabaseError, match="newer"):
        schema.migrate(db)
    db.close()
