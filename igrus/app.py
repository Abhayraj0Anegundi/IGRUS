"""Application entry point: single instance, wiring, event loop."""

from __future__ import annotations

import argparse
import getpass
import logging
import sqlite3
import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QThread
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from . import APP_NAME, __version__
from .ai.ollama import OllamaClient
from .assist.store import PersonalStore
from .config import data_dir, load_settings
from .controller import Controller
from .logs import setup_logging
from .memory.store import HistoryStore
from .ui import theme
from .ui.cards import Notice
from .voice import models
from .voice.listener import Listener, listener_command, python_executable
from .voice.tts import SpeechEngine, windows_command

log = logging.getLogger(__name__)


def instance_name() -> str:
    return f"{APP_NAME}-{getpass.getuser()}"


def signal_running_instance(name: str, message: bytes) -> bool:
    """Return True if another IGRUS received the message."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(500):
        return False
    socket.write(message)
    socket.waitForBytesWritten(500)
    socket.disconnectFromServer()
    return True


def claim_instance(path: Path) -> QLockFile | None:
    """Only one IGRUS may run. The lock is taken before anything slow, so two quick launches cannot both start."""
    lock = QLockFile(str(path))
    lock.setStaleLockTime(0)  # never "old" while its owner is alive; a dead owner's lock is still reclaimed
    return lock if lock.tryLock(0) else None


class InstanceServer(QObject):
    """Lets a second launch (or --quit) talk to the running application."""

    def __init__(self, name: str, controller: Controller) -> None:
        super().__init__()
        self.controller = controller
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        QLocalServer.removeServer(name)
        if not self.server.listen(name):
            log.warning("Single-instance server failed: %s", self.server.errorString())
        self.server.newConnection.connect(self._accept)

    def _accept(self) -> None:
        socket = self.server.nextPendingConnection()
        if not socket.bytesAvailable():
            socket.waitForReadyRead(500)
        message = bytes(socket.readAll())
        socket.deleteLater()
        if message == b"quit":
            self.controller.quit()
        elif message == b"activate":
            self.controller.activate("second launch")


def voice_commands(settings) -> tuple[list[str] | None, list[str] | None]:
    """The preferred voice process and the one to use if it fails. None means Windows voices."""
    def worker(name: str, *args) -> list[str]:
        return [python_executable(), "-B", str(Path(models.__file__).with_name(name)), *map(str, args)]

    if settings.voice_engine == "kokoro" and models.has_kokoro(settings):
        model, voices = models.kokoro_paths(settings)
        kokoro = worker("kokoro_worker.py", model, voices, settings.kokoro_voice, settings.voice_rate)
        return kokoro, windows_command(settings.voice_name, settings.voice_rate)
    return None, None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="igrus", description="IGRUS desktop assistant")
    parser.add_argument("--background", action="store_true", help="start in the system tray only")
    parser.add_argument("--quit", action="store_true", help="close the running IGRUS")
    args = parser.parse_args(argv)

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(theme.STYLE)
    app.setWindowIcon(theme.app_icon())

    name = instance_name()
    if args.quit:
        signal_running_instance(name, b"quit")
        return 0
    if signal_running_instance(name, b"background" if args.background else b"activate"):
        return 0

    lock = claim_instance(data_dir() / "igrus.lock")
    if lock is None:  # another copy is still starting up: wait for it to answer, then leave
        for _ in range(60):
            QThread.msleep(250)
            if signal_running_instance(name, b"background" if args.background else b"activate"):
                break
        return 0

    setup_logging()
    log.info("Starting IGRUS %s", __version__)
    settings, settings_problem = load_settings()

    store, store_problem = None, None
    try:
        store = HistoryStore(data_dir() / "igrus.db")
    except sqlite3.Error as exc:
        log.exception("Could not open the database")
        store_problem = str(exc)

    personal = None
    try:
        personal = PersonalStore(data_dir() / "igrus.db")
    except sqlite3.Error as exc:
        log.exception("Could not open memory and reminders")
        store_problem = str(exc)

    holder: list[Controller] = []
    natural, fallback = voice_commands(settings)
    speech = SpeechEngine(
        settings.voice_name,
        settings.voice_rate,
        command=natural,
        fallback_command=fallback,
        on_state=lambda speaking: holder and holder[0].speech_state.emit(speaking),
        on_error=lambda message: holder and holder[0].speech_error.emit(message),
    )
    listener = None
    if models.has_whisper(settings):
        listener = Listener(
            listener_command(settings), lambda event: holder and holder[0].voice_event.emit(event)
        )
    controller = Controller(
        settings, store, OllamaClient(settings.ollama_url), speech, listener=listener, personal=personal
    )
    holder.append(controller)
    if settings.voice_enabled:
        speech.warm()  # load the voice now, not during the first greeting
    server = InstanceServer(name, controller)

    app.aboutToQuit.connect(controller.shutdown)
    controller.start(args.background, settings.hotkey)
    if settings_problem:
        controller.cards.show(Notice("Settings problem", settings_problem, kind="warning"))
    if store_problem:
        controller.cards.show(Notice("History unavailable", store_problem, kind="error"))

    code = app.exec()
    server.server.close()
    lock.unlock()
    log.info("Stopped")
    return code
