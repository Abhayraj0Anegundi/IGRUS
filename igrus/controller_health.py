"""Health checks, recovery and the diagnostics panel.

Part of Controller, split out by subject. Widgets are touched only on the main thread.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import threading
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QNetworkInformation
from . import WAKE_PHRASE, diagnostics, platform_win
from .logs import log_path
from .ui.cards import Notice
from .voice import models

log = logging.getLogger("igrus.controller")


class HealthMixin:
    def check_health(self) -> None:
        if self._checking or self._quitting:
            return
        self._checking = True
        threading.Thread(target=self._health_worker, args=(self.settings.model,), name="health", daemon=True).start()

    def _health_worker(self, model: str) -> None:
        statuses, models = [], []
        try:
            statuses = diagnostics.check_ai(self.client, model)
            if statuses[0].state == diagnostics.OK:
                models = self.client.list_models()
        except Exception:
            log.exception("Health check failed")
            statuses = [diagnostics.Status("Local AI runtime", diagnostics.ERROR, "The health check failed.")]
        self.health_ready.emit(statuses, models)

    def _on_health(self, statuses: list[diagnostics.Status], models: list[str]) -> None:
        self._checking = False
        self.statuses = statuses
        if models != self.models:
            self.models = models
            self._fill_model_menu()
        elif not self.model_menu.actions():
            self._fill_model_menu()

        problem = next((s for s in statuses if s.state == diagnostics.ERROR), None)
        was_ok, self.ai_ok = self.ai_ok, problem is None
        if problem and was_ok is not False:
            actions = [("Check again", self.check_health)]
            runtime_down = statuses[0].state == diagnostics.ERROR
            if runtime_down and shutil.which("ollama"):
                actions.insert(0, ("Start Ollama", self.start_ollama))
            self.cards.show(Notice(
                "Local AI unavailable", problem.detail, kind="error", actions=actions,
                details="The interface keeps working. I will notice automatically when the AI returns.",
                key="ai",
            ))
        elif not problem and was_ok is False:
            self.cards.dismiss("ai")
            self.cards.show(Notice("Local AI restored", "I can answer again.", kind="success", key="ai"))
        self.refresh_state()
        if self.diagnostics_window.isVisible():
            self.diagnostics_window.update_status(self.all_statuses())

    def start_ollama(self) -> None:
        """Fixed command, run only when the user presses the button."""
        executable = shutil.which("ollama")
        if not executable:
            self.cards.show(Notice("Ollama not found", "Install Ollama, then check again.", kind="error"))
            return
        try:
            subprocess.Popen(
                [executable, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            self.cards.show(Notice("Could not start Ollama", str(exc), kind="error"))
            return
        # ai_ok stays False, so success is announced only once a health check confirms it.
        QTimer.singleShot(4000, self.check_health)

    def _on_cpu_fallback(self, reason: str) -> None:
        self.cards.show(Notice(
            "Running on the processor", "The GPU failed, so replies will be much slower.", kind="warning",
            details=f"{reason}\nUpdate the NVIDIA driver, then restart Ollama and IGRUS. "
                    "See TROUBLESHOOTING.md.",
            key="gpu",
        ))
        self.refresh_state()

    def all_statuses(self) -> list[diagnostics.Status]:
        Status = diagnostics.Status
        result = list(self.statuses) or [Status("Local AI runtime", diagnostics.WARNING, "Checking…")]
        if self.gpu_broken:
            result.append(Status("Acceleration", diagnostics.WARNING, "GPU failed; using the CPU."))
        else:
            mode = "CPU only (settings)" if self.settings.compute == "cpu" else "Automatic"
            result.append(Status("Acceleration", diagnostics.OK, mode))

        def microphone() -> diagnostics.Status:
            count = platform_win.microphone_count()
            if count == 0:
                return Status("Microphone", diagnostics.WARNING, "No recording device found.")
            if self.settings.mic_muted:
                return Status("Microphone", diagnostics.WARNING, "Muted.")
            use = f"In use: {self.mic_device}" if self.mic_open else "Not being used."
            return Status("Microphone", diagnostics.OK, f"{count} device(s) detected. {use}")

        missing = "Voice models are not installed. See INSTALLATION.md."

        def wake() -> diagnostics.Status:
            name = "Wake-word engine"
            if self.listener is None or self.wake_problem or self.voice_problem:
                return Status(name, diagnostics.ERROR, self.wake_problem or self.voice_problem or missing)
            if not self.settings.wake_word_enabled:
                return Status(name, diagnostics.WARNING, "Off. Switch it on from the tray menu.")
            if self.settings.mic_muted:
                return Status(name, diagnostics.WARNING, "Microphone muted.")
            if self.mic_open:
                return Status(name, diagnostics.OK, f"Listening for “{WAKE_PHRASE}”")
            return Status(name, diagnostics.WARNING, "Waiting for the microphone.")

        def recognition() -> diagnostics.Status:
            name = "Speech recognition"
            if self.listener is None or self.voice_problem:
                return Status(name, diagnostics.ERROR, self.voice_problem or missing)
            if not self.listener.ready:
                return Status(name, diagnostics.WARNING, "Loading…")
            return Status(name, diagnostics.OK, f"{self.recogniser_name}, on this computer")

        def speech() -> diagnostics.Status:
            if not self.settings.voice_enabled:
                return Status("Text-to-speech", diagnostics.WARNING, "Voice replies are turned off.")
            if self.speech.last_error:
                return Status("Text-to-speech", diagnostics.ERROR, self.speech.last_error)
            # Name the voice that will really be used: without its files, Kokoro is never started.
            wanted = self.settings.voice_engine == "kokoro"
            installed = wanted and models.has_kokoro(self.settings)
            name = "Kokoro voice" if installed else "Windows voice"
            if getattr(self.speech, "using_fallback", False):
                name = "Backup voice (Windows)"
            detail = f"{name} ready" if self.speech.ready else f"{name}, starts on first use"
            if wanted and not installed:
                detail += " (Kokoro is not downloaded)"
            return Status("Text-to-speech", diagnostics.OK, detail)

        def memory() -> diagnostics.Status:
            if self.store is None:
                return Status("Memory database", diagnostics.ERROR, "Could not be opened; history is not saved.")
            self.store.check()
            return Status("Memory database", diagnostics.OK, f"{self.store.count()} saved messages")

        def internet() -> diagnostics.Status:
            info = QNetworkInformation.instance()
            if info is None:
                return Status("Internet", diagnostics.WARNING, "Windows did not report connectivity.")
            online = info.reachability() == QNetworkInformation.Reachability.Online
            detail = "Windows reports online" if online else "Offline. Local features are unaffected."
            return Status("Internet", diagnostics.OK if online else diagnostics.WARNING, detail)

        def hotkey() -> diagnostics.Status:
            if self.hotkey and self.hotkey.registered:
                return Status("Activation hotkey", diagnostics.OK, self.settings.hotkey)
            return Status("Activation hotkey", diagnostics.WARNING, "Not registered. Use the orb or tray icon.")

        def headlines() -> diagnostics.Status:
            if not self.settings.online_news:
                return Status("Online news", diagnostics.WARNING, "Turned off in settings.")
            return Status("Online news", diagnostics.OK, self.news_status or "Fetched only when you ask")

        for name, check in (("Online news", headlines), ("Wake-word engine", wake), ("Speech recognition", recognition),
                            ("Microphone", microphone), ("Text-to-speech", speech), ("Memory database", memory),
                            ("Internet", internet), ("Activation hotkey", hotkey)):
            result.append(diagnostics.safe_check(name, check))
        return result + diagnostics.not_installed_components()

    def show_diagnostics(self) -> None:
        self.diagnostics_window.update_status(self.all_statuses())
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.diagnostics_window.adjustSize()
        self.diagnostics_window.move(area.center() - self.diagnostics_window.rect().center())
        self.diagnostics_window.show()
        self.diagnostics_window.raise_()
        self.check_health()

    def refresh_diagnostics(self) -> None:
        self.speech.reset()
        self.diagnostics_window.update_status(self.all_statuses())
        self.check_health()

    def open_logs(self) -> None:
        try:
            os.startfile(log_path().parent)  # noqa: S606 - fixed folder, user initiated
        except OSError as exc:
            self.cards.show(Notice("Could not open the log folder", str(exc), kind="error"))

    def check_system(self) -> None:
        try:
            new, gone = self.monitor.check()
        except OSError:
            log.exception("System check failed")
            return
        for key in gone:
            self.cards.dismiss(f"system-{key}")
        for key, (title, message) in new.items():
            self.cards.show(Notice(title, message, kind="warning", key=f"system-{key}"))
