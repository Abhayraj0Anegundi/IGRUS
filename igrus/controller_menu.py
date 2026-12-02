"""The tray menu and the settings it changes.

Part of Controller, split out by subject. Widgets are touched only on the main thread.
"""

from __future__ import annotations

import sqlite3
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMessageBox
from . import WAKE_PHRASE, platform_win
from .ui.cards import Notice


class MenuMixin:
    def _build_menu(self) -> None:
        def action(text: str, slot, checkable: bool = False, checked: bool = False) -> QAction:
            item = QAction(text, self.menu)
            item.setCheckable(checkable)
            item.setChecked(checked)
            item.triggered.connect(slot)
            self.menu.addAction(item)
            return item

        action("Activate", lambda: self.activate("menu"))
        action("Show or hide orb", self.toggle_orb)
        action("Stop speaking / replying", self.user_stop)
        self.menu.addSeparator()
        if self.listener is not None:
            action("Talk now", self.talk)
            self.wake_action = action(
                f"Wake word “{WAKE_PHRASE.rstrip('.')}”", self.set_wake_word, True,
                self.settings.wake_word_enabled,
            )
            self.mute_action = action("Mute microphone", self.set_mic_muted, True, self.settings.mic_muted)
            action("Test microphone level", self.test_microphone)
            self.easy_wake_action = action(
                "Wake more easily (more false wake-ups)", self.set_easy_wake, True,
                self.settings.wake_sensitivity == "normal")
        self.voice_action = action("Voice replies", self.set_voice, True, self.settings.voice_enabled)
        self.autostart_action = action("Start with Windows", self.set_autostart, True)
        try:
            self.autostart_action.setChecked(platform_win.autostart_enabled())
        except (OSError, ImportError):
            self.autostart_action.setEnabled(False)
        self.model_menu = self.menu.addMenu("Model")
        self.model_group = QActionGroup(self.model_menu)
        self.menu.addSeparator()
        if self.assistant is not None:
            action("Memory and reminders", self.show_manager)
        action("Diagnostics", self.show_diagnostics)
        action("Delete conversation history…", self.delete_history)
        self.menu.addSeparator()
        action("Quit IGRUS", self.quit)
        self.tray.setContextMenu(self.menu)

    def set_autostart(self, enabled: bool) -> None:
        try:
            platform_win.set_autostart(enabled)
        except OSError as exc:
            self.autostart_action.setChecked(not enabled)
            self.cards.show(Notice("Could not change startup setting", str(exc), kind="error"))
            return
        self.cards.show(Notice(
            "Startup updated",
            "IGRUS will start with Windows." if enabled else "IGRUS will no longer start with Windows.",
            kind="success", key="autostart",
        ))

    def set_model(self, name: str) -> None:
        self.settings.model = name
        self._save_settings()
        self.check_health()
        self.refresh_state()

    def _fill_model_menu(self) -> None:
        self.model_menu.clear()
        for action in self.model_group.actions():
            self.model_group.removeAction(action)
        for name in self.models:
            action = QAction(name, self.model_menu)
            action.setCheckable(True)
            action.setChecked(name == self.settings.model)
            action.triggered.connect(lambda _checked, n=name: self.set_model(n))
            self.model_group.addAction(action)
            self.model_menu.addAction(action)
        if not self.models:
            self.model_menu.addAction("No models found").setEnabled(False)

    def delete_history(self) -> None:
        answer = QMessageBox.question(
            None, "IGRUS", "Permanently delete all saved conversation history, and the words copied into "
                           "the activity list?\n\nKept: memories, reminders, permissions, technical logs and "
                           "backups of files you edited.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            self.erase_history()

    def erase_history(self) -> None:
        self.stop()
        try:
            if self.store is None:
                raise sqlite3.Error("The history database is not available.")
            if self.assistant is not None:
                self.assistant.store.scrub_activity()
            self.store.clear()  # also empties the database's write-ahead file
        except sqlite3.Error as exc:
            self.cards.show(Notice("History not deleted", str(exc), kind="error", key="history"))
            return
        self.new_conversation()
        self.refresh_manager()
        self.cards.show(Notice("History deleted", "Saved conversation history was erased. Memories, reminders, "
                               "logs and file backups were kept.", kind="success"))

    def set_wake_word(self, enabled: bool) -> None:
        self.settings.wake_word_enabled = enabled
        self.wake_action.setChecked(enabled)
        self.listener.set_wake(enabled)
        self._save_settings()
        if enabled:
            self.cards.show(Notice(
                "Wake word on", f'Say "{WAKE_PHRASE}"', key="wake",
                details="The microphone now stays open and is processed only on this laptop. "
                        "Recognising an invented word is imperfect; Ctrl+Alt+I always works.",
            ))
        self.refresh_state()

    def set_easy_wake(self, easy: bool) -> None:
        self.settings.wake_sensitivity = "normal" if easy else "strict"
        self.listener.set_sensitivity(self.settings.wake_sensitivity)
        self._save_settings()

    def set_mic_muted(self, muted: bool) -> None:
        self.settings.mic_muted = muted
        self.mute_action.setChecked(muted)
        if muted:
            self.cancel_listening()
        self.listener.set_muted(muted)
        self._save_settings()
        self.refresh_state()

    def set_voice(self, enabled: bool) -> None:
        self.settings.voice_enabled = enabled
        if enabled:
            self.speech.reset()
        else:
            self.speech.stop()
            self._on_speech_state(False)
        self.voice_action.setChecked(enabled)
        self._save_settings()
        self.refresh_state()

    def test_microphone(self) -> None:
        if self.listener is None:
            return
        if self.settings.mic_muted:
            self.cards.show(Notice("Microphone muted", "Unmute it to test the level.", kind="warning", key="meter"))
            return
        self.stop()
        self.cards.show(Notice(
            "Microphone test", "Speak normally for five seconds.", key="meter", persistent=True,
            details="Only the loudness is measured. Nothing is recorded or recognised.",
        ))
        self.listener.meter()

    def _show_level(self, peak: float) -> None:
        if peak >= 0.15:
            verdict, kind = "Good level.", "success"
        elif peak >= 0.06:
            verdict, kind = "Usable, but on the quiet side.", "info"
        else:
            verdict, kind = "Too quiet: words will be misheard.", "warning"
        self.cards.show(Notice(
            "Microphone level", f"Loudest point {peak:.2f} of 1.00. {verdict}", kind=kind, key="meter",
            details="Windows Settings > System > Sound > Input: choose Microphone Array and raise the input volume.",
        ))

    def _watch_level(self, peak: float, speech: float) -> None:
        """Tell the user once if the microphone is repeatedly too quiet to hear them well."""
        if speech < 0.3 or self.quiet_turns < 0:
            return
        self.quiet_turns = self.quiet_turns + 1 if peak < 0.06 else 0
        if self.quiet_turns >= 3:
            self.quiet_turns = -1  # once per session
            self.cards.show(Notice(
                "Your microphone is very quiet", "This causes words to be misheard.", kind="warning", key="level",
                details="Windows Settings > System > Sound > Input: choose Microphone Array and raise the input "
                        "volume to 90 or more.",
            ))
