"""Small Windows integrations: global hotkey, start-with-Windows, microphone count."""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)

_MODIFIERS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
_MOD_NOREPEAT = 0x4000
_WM_HOTKEY = 0x0312
_WM_QUIT = 0x0012
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_VALUE = "IGRUS"


def parse_hotkey(spec: str) -> tuple[int, int]:
    """'ctrl+alt+i' -> (modifiers, virtual key). Requires at least one modifier."""
    *mods, key = [p.strip().lower() for p in spec.split("+")]
    if not mods or any(m not in _MODIFIERS for m in mods):
        raise ValueError(f"Invalid hotkey: {spec!r}")
    modifiers = 0
    for m in mods:
        modifiers |= _MODIFIERS[m]
    if len(key) == 1 and key.isascii() and key.isalnum():
        return modifiers, ord(key.upper())
    if key == "space":
        return modifiers, 0x20
    raise ValueError(f"Invalid hotkey: {spec!r}")


class GlobalHotkey(QObject):
    """System-wide hotkey served by its own message-loop thread."""

    pressed = Signal()
    failed = Signal(str)

    def __init__(self, spec: str) -> None:
        super().__init__()
        self.spec = spec
        self.registered = False
        self._thread_id = 0
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="hotkey", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread and self._thread.is_alive() and self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)
            self._thread.join(timeout=2)

    def _run(self) -> None:
        try:
            modifiers, key = parse_hotkey(self.spec)
        except ValueError as exc:
            self.failed.emit(str(exc))
            return
        user32 = ctypes.windll.user32
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, 1, modifiers | _MOD_NOREPEAT, key):
            self.failed.emit(f"The hotkey {self.spec} is already used by another program.")
            return
        self.registered = True
        message = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == _WM_HOTKEY:
                    self.pressed.emit()
        finally:
            user32.UnregisterHotKey(None, 1)
            self.registered = False


def autostart_command() -> str:
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    launcher = Path(__file__).resolve().parent.parent / "igrus_launcher.pyw"
    return f'"{pythonw if pythonw.exists() else python}" "{launcher}" --background'


def autostart_enabled() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            winreg.QueryValueEx(key, _RUN_VALUE)
        return True
    except OSError:
        return False


def set_autostart(enabled: bool) -> None:
    """Per-user only; no administrator rights. Raises OSError on failure."""
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, _RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(key, _RUN_VALUE)
            except FileNotFoundError:
                pass


def microphone_count() -> int:
    """Number of recording devices Windows reports. Does not open any of them."""
    return int(ctypes.windll.winmm.waveInGetNumDevs())
