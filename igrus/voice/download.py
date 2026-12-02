"""Download the voice models (about 470 MB).  Run: python -m igrus.voice.download

--best     also the natural voice, graphics-card recognition and NVIDIA libraries (about 3.8 GB)
--verify   only check the files already downloaded

Downloads are pinned to fixed versions and checked against checksums.json. This is the only part of
IGRUS's voice features that uses the internet. The language model is downloaded and checked by Ollama,
not here.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

from ..config import load_settings
from . import models

KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
CHECKSUMS = Path(__file__).with_name("checksums.json")
# The versions this was tested with. pip fetches them from the package index.
NVIDIA = ["nvidia-cublas-cu12==12.9.2.10", "nvidia-cudnn-cu12==9.28.1.4", "nvidia-cuda-nvrtc-cu12==12.9.86"]


def manifest() -> dict:
    return json.loads(CHECKSUMS.read_text(encoding="utf-8"))


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            result.update(block)
    return result.hexdigest()


def verify(root: Path, files: dict) -> list[str]:
    """Names of downloaded files that are not what was expected. Absent files are not reported."""
    return [name for name, expected in files.items()
            if (root / name).is_file() and digest(root / name) != expected["sha256"]]


def best(settings, revisions: dict, files: dict) -> None:
    """The natural voice and graphics-card recognition. Needs an NVIDIA card."""
    from huggingface_hub import snapshot_download

    if not models.has_kokoro(settings):
        print("Natural voice (about 340 MB)...")
        for path in models.kokoro_paths(settings):
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(path.name + ".part")
            urllib.request.urlretrieve(KOKORO + path.name, part)
            if digest(part) != files[f"kokoro/{path.name}"]["sha256"]:
                raise SystemExit(f"{path.name} is not the expected file. It was left as {part} and not used.")
            part.replace(path)
    if not (models.accurate_whisper_path(settings) / "model.bin").is_file():
        print("Larger recognition model (about 1.5 GB)...")
        repo = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
        snapshot_download(
            repo, revision=revisions[repo], local_dir=models.accurate_whisper_path(settings),
            allow_patterns=["config.json", "model.bin", "tokenizer.json", "preprocessor_config.json", "vocabulary.*"],
        )
    if not (models.cuda_dir(settings) / "nvidia").is_dir():
        print("NVIDIA libraries (about 1.9 GB)...")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--no-cache-dir", "--target", str(models.cuda_dir(settings)),
             *NVIDIA],
            check=True,
        )


def check(root: Path, files: dict) -> int:
    present = sum((root / name).is_file() for name in files)
    wrong = verify(root, files)
    if wrong:
        print("These files are not what was expected:", ", ".join(wrong))
        print("Delete them and run this again. Do not use them if you did not change them yourself.")
        return 1
    print(f"Checked {present} downloaded files: all as expected.")
    return 0


def main() -> int:
    settings, _ = load_settings()
    root = models.models_dir(settings)
    data = manifest()
    revisions, files = data["revisions"], data["files"]
    if "--verify" in sys.argv[1:]:
        return check(root, files)
    root.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(root.parent / "hf-cache"))
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    from huggingface_hub import snapshot_download

    print(f"Models folder: {root}")
    if not models.has_whisper(settings):
        print("Speech recognition (about 470 MB)...")
        repo = "Systran/faster-whisper-small.en"
        snapshot_download(
            repo, revision=revisions[repo], local_dir=models.whisper_path(settings),
            allow_patterns=["config.json", "model.bin", "tokenizer.json", "vocabulary.*"],
        )
    if "--best" in sys.argv[1:]:
        best(settings, revisions, files)
    result = check(root, files)
    if not result:
        print("Voice models are ready.")
    return result


if __name__ == "__main__":
    sys.exit(main())
