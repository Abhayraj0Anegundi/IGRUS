"""Parent-side handle on the listening process: start, command, restart, stop."""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from ..config import Settings
from . import models

log = logging.getLogger(__name__)

WORKER = Path(__file__).with_name("listen_worker.py")
MAX_RESTARTS = 3


def python_executable() -> str:
    """The console interpreter: pipes are reliable and the window is suppressed anyway."""
    candidate = Path(sys.executable).with_name("python.exe")
    return str(candidate) if candidate.exists() else sys.executable


def listener_command(settings: Settings) -> list[str]:
    accurate = []
    if settings.speech_recognition == "auto" and models.has_accurate_whisper(settings):
        accurate = ["--accurate", str(models.accurate_whisper_path(settings)),
                    "--cuda", str(models.cuda_dir(settings))]
    return [*accurate_free(settings), *accurate]


def accurate_free(settings: Settings) -> list[str]:
    return [
        python_executable(), "-B", str(WORKER),
        "--whisper", str(models.whisper_path(settings)),
        "--microphone", settings.microphone_name,
        "--pause", str(settings.pause_seconds),
        "--max-length", str(settings.max_speech_seconds),
    ]


class Listener:
    """on_event(dict) is called from a background thread."""

    def __init__(self, command: list[str], on_event: Callable[[dict], None]) -> None:
        self._command = command
        self._on_event = on_event
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._closing = False
        self._restarts = 0
        # Desired state, re-applied after a restart.
        self.wake_enabled = False
        self.muted = False
        self.ready = False
        self.sensitivity = "strict"

    def start(self) -> None:
        with self._lock:
            if self._closing or (self._process and self._process.poll() is None):
                return
            try:
                process = subprocess.Popen(
                    self._command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as exc:
                self._on_event({"event": "error", "fatal": True, "message": f"Voice input could not start: {exc}"})
                return
            self._process = process
        threading.Thread(target=self._read, args=(process,), name="listener", daemon=True).start()
        self._send({"cmd": "mute", "muted": self.muted})
        self._send({"cmd": "wake", "enabled": self.wake_enabled})
        self._send({"cmd": "sensitivity", "value": self.sensitivity})

    def listen(self) -> None:
        if not self._process or self._process.poll() is not None:
            self._restarts = 0  # an explicit request earns a fresh try
            self.start()
        self._send({"cmd": "listen"})

    def set_sensitivity(self, value: str) -> None:
        self.sensitivity = value
        self._send({"cmd": "sensitivity", "value": value})

    def meter(self) -> None:
        if not self._process or self._process.poll() is not None:
            self.start()
        self._send({"cmd": "meter"})

    def finish(self) -> None:
        self._send({"cmd": "finish"})

    def cancel(self) -> None:
        self._send({"cmd": "cancel"})

    def set_wake(self, enabled: bool) -> None:
        self.wake_enabled = enabled
        self._send({"cmd": "wake", "enabled": enabled})

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        self._send({"cmd": "mute", "muted": muted})

    def set_paused(self, paused: bool) -> None:
        self._send({"cmd": "pause", "paused": paused})

    def shutdown(self) -> None:
        self._closing = True
        self._send({"cmd": "quit"})
        with self._lock:
            process, self._process = self._process, None
        if process:
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()

    def _send(self, message: dict) -> None:
        with self._lock:
            if not self._process or self._process.poll() is not None:
                return
            try:
                self._process.stdin.write((json.dumps(message) + "\n").encode())
                self._process.stdin.flush()
            except (OSError, ValueError) as exc:
                log.warning("Could not reach the listening process: %s", exc)

    def _read(self, process: subprocess.Popen) -> None:
        fatal = False
        for raw in process.stdout:
            try:
                event = json.loads(raw)
            except ValueError:
                continue
            if event.get("event") == "ready":
                self.ready = True
            fatal = fatal or bool(event.get("fatal"))
            if not self._closing:
                self._on_event(event)
        process.wait()
        self.ready = False
        if self._closing or process is not self._process:
            return
        log.error("Listening process ended with code %s", process.returncode)
        retry = not fatal and self._restarts < MAX_RESTARTS
        self._on_event({"event": "stopped", "restarting": retry})
        if retry:
            self._restarts += 1
            self.start()
