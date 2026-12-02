"""Where the local voice models live, and which are present."""

from __future__ import annotations

from pathlib import Path

from ..config import Settings, data_dir

WHISPER_DIR = "whisper-small.en"


def models_dir(settings: Settings) -> Path:
    if settings.models_dir:
        return Path(settings.models_dir)
    preferred = Path("D:/IGRUS/models")
    return preferred if preferred.is_dir() else data_dir() / "models"


def whisper_path(settings: Settings) -> Path:
    return models_dir(settings) / WHISPER_DIR


def has_whisper(settings: Settings) -> bool:
    return (whisper_path(settings) / "model.bin").is_file()


def kokoro_paths(settings: Settings) -> tuple[Path, Path]:
    folder = models_dir(settings) / "kokoro"
    return folder / "kokoro-v1.0.onnx", folder / "voices-v1.0.bin"


def has_kokoro(settings: Settings) -> bool:
    return all(path.is_file() for path in kokoro_paths(settings))


def accurate_whisper_path(settings: Settings) -> Path:
    return models_dir(settings) / "whisper-large-v3-turbo"


def cuda_dir(settings: Settings) -> Path:
    return models_dir(settings).parent / "cuda"


def has_accurate_whisper(settings: Settings) -> bool:
    return (accurate_whisper_path(settings) / "model.bin").is_file() and (cuda_dir(settings) / "nvidia").is_dir()
