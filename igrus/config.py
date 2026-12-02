"""Settings and data locations.

All private data lives in %LOCALAPPDATA%\\IGRUS (never in the project folder,
which may be synced to a cloud drive). Set IGRUS_HOME to override.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def data_dir() -> Path:
    override = os.environ.get("IGRUS_HOME")
    if override:
        base = Path(override)
    else:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "IGRUS"
    base.mkdir(parents=True, exist_ok=True)
    return base


def is_loopback_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
        return parts.scheme == "http" and parts.hostname in LOOPBACK_HOSTS
    except ValueError:
        return False


@dataclass
class Settings:
    ollama_url: str = "http://127.0.0.1:11434"
    model: str = "llama3.1:8b"
    context_tokens: int = 4096
    max_reply_tokens: int = 512
    temperature: float = 0.6
    keep_alive: str = "10m"
    # "auto": try the GPU, fall back to CPU if the GPU runner crashes. "cpu": never use the GPU.
    compute: str = "auto"
    voice_enabled: bool = True
    voice_name: str = ""  # empty = Windows default voice
    voice_rate: int = 4  # -10 (slow) .. 10 (fast)
    voice_engine: str = "kokoro"  # "kokoro" (most natural) or "windows"
    kokoro_voice: str = "bm_george"  # British male; also bm_lewis, am_michael, bf_emma, af_heart
    speech_recognition: str = "auto"  # "auto" uses the graphics card model if present, "cpu" the small one
    models_dir: str = ""  # empty = D:/IGRUS/models if present, else the data folder
    wake_word_enabled: bool = False  # keeps the microphone open, so the user switches it on
    mic_muted: bool = False
    microphone_name: str = ""  # part of a device name; empty = Windows default
    pause_seconds: float = 3.0  # silence that ends your turn
    max_speech_seconds: float = 90.0
    conversation_mode: bool = True  # after answering a spoken request, listen again
    online_search: bool = True  # look up current questions and weather
    smart_intent: bool = True  # let the local model choose the tool for natural sentences
    home_city: str = ""  # used when you ask for the weather without a city
    hotkey: str = "ctrl+alt+i"
    save_history: bool = True
    system_warnings: bool = True  # warn when disk, memory or battery run low
    research_in_browser: bool = True  # look up what the model does not know in your browser
    ask_before_opening: bool = False  # ask before opening an app or folder you named
    project_folder: str = ""  # the project IGRUS helps with; chosen by you
    quiet_start: str = ""  # "22:00": during quiet hours nothing is spoken unprompted
    quiet_end: str = ""
    wake_sensitivity: str = "normal"  # "strict" (two checks) or "normal" (one: wakes more easily)
    online_news: bool = True  # fetch publishers' feeds when you ask for news
    online_market: bool = True  # fetch prices and charts when you ask about a stock
    market_chart: str = "tradingview"  # "tradingview" (opens your browser) or "igrus" (floating window)
    health_interval_seconds: int = 20

    def validate(self) -> "Settings":
        """Replace unusable values with defaults rather than crashing."""
        default = Settings()
        for f in fields(self):
            value = getattr(self, f.name)
            expected = type(getattr(default, f.name))
            ok = isinstance(value, expected) or (expected is float and isinstance(value, int))
            if expected is int and isinstance(value, bool):
                ok = False
            if not ok:
                log.warning("Setting %s has the wrong type; using the default", f.name)
                setattr(self, f.name, getattr(default, f.name))
        # Conversation text must never leave this machine.
        if not is_loopback_url(self.ollama_url):
            log.warning("ollama_url is not a local address; using the default")
            self.ollama_url = default.ollama_url
        if self.voice_engine not in ("kokoro", "windows"):
            self.voice_engine = default.voice_engine
        if self.speech_recognition not in ("auto", "cpu"):
            self.speech_recognition = default.speech_recognition
        if not re.fullmatch(r"[a-z]{2}_[a-z]+", self.kokoro_voice):
            self.kokoro_voice = default.kokoro_voice
        self.pause_seconds = min(max(float(self.pause_seconds), 0.8), 8.0)
        self.max_speech_seconds = min(max(float(self.max_speech_seconds), 10.0), 180.0)
        if self.market_chart not in ("tradingview", "igrus"):
            self.market_chart = default.market_chart
        if self.wake_sensitivity not in ("strict", "normal"):
            self.wake_sensitivity = default.wake_sensitivity
        if self.compute not in ("auto", "cpu"):
            self.compute = default.compute
        self.context_tokens = min(max(self.context_tokens, 1024), 32768)
        self.max_reply_tokens = min(max(self.max_reply_tokens, 64), self.context_tokens // 2)
        self.temperature = min(max(float(self.temperature), 0.0), 2.0)
        self.voice_rate = min(max(self.voice_rate, -10), 10)
        self.health_interval_seconds = max(self.health_interval_seconds, 5)
        return self


def settings_path() -> Path:
    return data_dir() / "settings.json"


def load_settings() -> tuple[Settings, str | None]:
    """Return (settings, problem). A broken file is kept, not overwritten."""
    path = settings_path()
    if not path.exists():
        settings = Settings()
        save_settings(settings)
        return settings, None
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError("top level is not an object")
    except (OSError, ValueError) as exc:
        log.error("Could not read settings: %s", exc)
        return Settings(), f"settings.json could not be read ({exc}). Defaults are in use."
    known = {f.name for f in fields(Settings)}
    return Settings(**{k: v for k, v in raw.items() if k in known}).validate(), None


def save_settings(settings: Settings) -> None:
    path = settings_path()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
    os.replace(tmp, path)
