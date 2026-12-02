"""Acting on other windows: keys, typing, clicking a named control, closing, and the Recycle Bin.

Only fixed keys and the user's own words are ever sent. Nothing is typed into a terminal, and no
program is force-closed.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import time
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

import psutil

from ..core.tools import ToolError

# Editors with a terminal inside them: typing is allowed, but never Enter or paste.
_EDITORS = {"code.exe", "code - insiders.exe", "cursor.exe", "windsurf.exe", "devenv.exe", "pycharm64.exe",
            "idea64.exe", "webstorm64.exe", "clion64.exe", "rider64.exe", "studio64.exe"}
# Typing into these would be the same as running commands.
_TERMINALS = {"powershell_ise.exe", "python.exe", "py.exe", "putty.exe", "kitty.exe", "ssh.exe",
              "ubuntu.exe", "ubuntu2204.exe", "ubuntu2404.exe", "debian.exe", "kali.exe", "alacritty.exe",
              "wezterm-gui.exe", "conemu.exe", "conemu64.exe", "cmder.exe", "tabby.exe", "hyper.exe", "git-bash.exe",
              "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "openconsole.exe", "conhost.exe",
              "wsl.exe", "bash.exe", "mintty.exe", "regedit.exe", "mmc.exe", "taskmgr.exe",
              "pythonw.exe", "node.exe", "wscript.exe", "cscript.exe", "mshta.exe", "wt.exe"}
_SHELL_CLASSES = {"Shell_TrayWnd", "Progman", "WorkerW", "Shell_SecondaryTrayWnd"}

KEYS = {  # name: virtual key codes held together
    "enter": (0x0D,), "scroll down": (0x22,), "scroll up": (0x21,), "play": (0xB3,), "next track": (0xB0,),
    "previous track": (0xB1,), "volume up": (0xAF,), "volume down": (0xAE,), "mute": (0xAD,),
    "back": (0x12, 0x25), "forward": (0x12, 0x27), "new tab": (0x11, 0x54), "close tab": (0x11, 0x57),
    "show desktop": (0x5B, 0x44), "switch window": (0x12, 0x09), "screenshot": (0x5B, 0x2C),
    "top": (0x11, 0x24), "bottom": (0x11, 0x23), "refresh": (0x74,), "full screen": (0x7A,),
    "zoom in": (0x11, 0xBB), "zoom out": (0x11, 0xBD), "zoom reset": (0x11, 0x30), "copy": (0x11, 0x43),
    "paste": (0x11, 0x56), "undo": (0x11, 0x5A), "save": (0x11, 0x53), "select all": (0x11, 0x41),
    "print": (0x11, 0x50), "bookmark": (0x11, 0x44), "incognito": (0x11, 0x10, 0x4E),
}
_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x27, 0x2C, 0x5B, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB3}


@dataclass(frozen=True)
class Window:
    handle: int
    title: str
    program: str  # for example "chrome.exe"

    @property
    def label(self) -> str:
        return f"{self.title[:60]} ({self.program.removesuffix('.exe')})"

    @property
    def has_terminal_panel(self) -> bool:
        return self.program.lower() in _EDITORS

    @property
    def is_terminal(self) -> bool:
        name = self.program.lower()
        # any Python interpreter (python3.12.exe, pythonw.exe, ...), the Run box, or a program on the list
        return name in _TERMINALS or name.startswith("python") or (name == "explorer.exe" and self.title == "Run")


def _user32():
    library = ctypes.WinDLL("user32", use_last_error=True)
    library.GetForegroundWindow.restype = wintypes.HWND
    return library


def _describe(user32, handle) -> Window | None:
    if not handle or not user32.IsWindowVisible(handle):
        return None
    title = ctypes.create_unicode_buffer(300)
    kind = ctypes.create_unicode_buffer(100)
    user32.GetWindowTextW(handle, title, 300)
    user32.GetClassNameW(handle, kind, 100)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    if not title.value or kind.value in _SHELL_CLASSES or pid.value == os.getpid():
        return None
    try:
        program = psutil.Process(pid.value).name()
    except (psutil.Error, OSError):
        return None
    return Window(int(handle), title.value, program)


def foreground() -> Window | None:
    """The window in front, unless it is IGRUS or the taskbar."""
    user32 = _user32()
    return _describe(user32, user32.GetForegroundWindow())


def windows() -> list[Window]:
    user32 = _user32()
    found: list[Window] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _):
        if not user32.GetWindow(handle, 4):  # skip dialogs owned by another window
            window = _describe(user32, handle)
            if window:
                found.append(window)
        return True

    user32.EnumWindows(visit, 0)
    return found


def focus(window: Window) -> None:
    """Bring the window forward, and refuse to go on if Windows will not."""
    user32 = _user32()
    handle = wintypes.HWND(window.handle)
    if not user32.IsWindow(handle):
        raise ToolError("That window has gone.")
    if user32.GetForegroundWindow() != window.handle:
        if user32.IsIconic(handle):
            user32.ShowWindow(handle, 9)
        user32.keybd_event(0x12, 0, 0, 0)  # an Alt tap lets another process take the foreground
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(handle)
        for _ in range(20):
            time.sleep(0.03)
            if user32.GetForegroundWindow() == window.handle:
                break
        else:
            raise ToolError("Windows would not switch to that window, so I did nothing. Click on it and ask again.")
    time.sleep(0.05)


class _Keyboard(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    class _Union(ctypes.Union):
        _fields_ = [("ki", _Keyboard), ("padding", ctypes.c_byte * 32)]

    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _Union)]


def _send(events: list[tuple[int, int, int]]) -> None:
    array = (_Input * len(events))()
    for item, (key, scan, flags) in zip(array, events):
        item.type = 1
        item.ki = _Keyboard(key, scan, flags, 0, 0)
    if _user32().SendInput(len(events), array, ctypes.sizeof(_Input)) != len(events):
        raise ToolError("Windows blocked the keys. The program may be running as administrator.")


def press(name: str) -> None:
    codes = KEYS[name]
    down = [(code, 0, 1 if code in _EXTENDED else 0) for code in codes]
    _send(down + [(code, 0, flags | 2) for code, _, flags in reversed(down)])


def printable(text: str) -> str:
    """Line breaks and tabs would act as keys, so they become spaces."""
    return "".join(ch if ch.isprintable() else " " for ch in text)


def type_text(text: str) -> None:
    for character in printable(text):
        raw = character.encode("utf-16-le")
        units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
        # Both halves of a two-unit character go down before either comes up.
        _send([(0, unit, 4) for unit in units] + [(0, unit, 6) for unit in units])
        time.sleep(0.004)


@dataclass(frozen=True)
class Control:
    name: str
    kind: str  # "Button", "Hyperlink", ...
    automation_id: str
    id: str  # Windows' own identity for this very control
    context: str  # the nearest named thing it sits in


def _click_script(window: Window, name: str, **values: str) -> str:
    try:
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
             str(Path(__file__).with_name("click.ps1"))],
            capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env={**os.environ, "IGRUS_CLICK_WINDOW": str(window.handle), "IGRUS_CLICK_NAME": name,
                 "IGRUS_CLICK_MODE": "find", **{f"IGRUS_CLICK_{k.upper()}": v for k, v in values.items()}},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError("Looking for that button took too long.") from exc
    if done.returncode:
        raise ToolError(f"I could not read the controls in {window.label}.")
    return done.stdout.decode("utf-8", errors="replace").strip()


def same_window(window: Window) -> bool:
    """Still the window, program and page the user was asked about."""
    return _describe(_user32(), window.handle) == window


def find_controls(window: Window, name: str) -> list[Control]:
    """Clickable controls matching the name: exact names if there are any, else names containing it."""
    if not same_window(window):
        raise ToolError("That window has changed or gone. Nothing was clicked.")
    try:
        found = json.loads(_click_script(window, name) or "[]")
        return [Control(i["name"], i["kind"], i["automationId"], i["id"], i["context"]) for i in found]
    except (ValueError, KeyError, TypeError) as exc:
        raise ToolError(f"I could not read the controls in {window.label}.") from exc


def click(window: Window, name: str, control: Control) -> str:
    """Press exactly the control that was shown, or nothing."""
    if not same_window(window):
        raise ToolError("The window changed after I asked, so I clicked nothing. Ask again.")
    answer = _click_script(window, name, mode="press", id=control.id, found=control.name)
    if answer == "CANNOT":
        raise ToolError(f"{control.name} cannot be pressed this way. Nothing was clicked.")
    if answer != "OK":
        raise ToolError("That control changed after I asked, so I clicked nothing. Ask again.")
    return control.name


def close(window: Window) -> None:
    """The same as pressing the window's X, so the program can still ask to save."""
    _user32().PostMessageW(wintypes.HWND(window.handle), 0x0010, 0, 0)


def show(window: Window, how: str) -> None:
    """Minimise or maximise."""
    _user32().ShowWindow(wintypes.HWND(window.handle), 6 if how == "minimise" else 3)


def set_volume(percent: int) -> None:
    """There is no "set" key, so go to silent and step up. Each step is 2 percent."""
    for _ in range(50):
        press("volume down")
    for _ in range(max(0, min(percent, 100)) // 2):
        press("volume up")


def lock() -> None:
    if not _user32().LockWorkStation():
        raise ToolError("Windows would not lock the screen.")


_POWER = {"shutdown": ["/s", "/t", "30"], "restart": ["/r", "/t", "30"], "cancel": ["/a"]}


def power(action: str) -> None:
    """Fixed system commands only: nothing from the user or the model goes into them."""
    if action == "sleep":
        ctypes.WinDLL("powrprof").SetSuspendState(0, 0, 0)
        return
    program = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "shutdown.exe"
    done = subprocess.run([str(program), *_POWER[action]], capture_output=True, timeout=20,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        raise ToolError("There was no shutdown to cancel." if action == "cancel" else "Windows refused to do that.")


def settings_page(page: str) -> None:
    os.startfile(page)  # noqa: S606 - one of the fixed ms-settings: addresses


class _FileOperation(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", wintypes.WORD), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


def recycle(path: Path) -> None:
    """Move one file to the Recycle Bin. Windows warns first if it could not be recovered."""
    names = ctypes.create_unicode_buffer(str(path.resolve()) + "\0")
    operation = _FileOperation(None, 3, ctypes.cast(names, wintypes.LPCWSTR), None,
                               0x0040 | 0x0010 | 0x0004 | 0x4000, False, None, None)
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
    if result or operation.fAnyOperationsAborted or path.exists():
        raise ToolError(f"Windows did not delete {path.name}. It may be open in another program.")
