"""The Kokoro voice, run as a child process. Same protocol as the Windows voice worker.

Usage: kokoro_worker.py MODEL VOICES VOICE_NAME RATE
"""

from __future__ import annotations

import sys

from playback import serve  # same folder


def main(model: str, voices: str, name: str, rate: int) -> int:
    def build():
        from kokoro_onnx import Kokoro

        kokoro = Kokoro(model, voices)
        language = "en-gb" if name.startswith("b") else "en-us"
        speed = min(max(1.0 + 0.025 * rate, 0.7), 1.4)  # rate -10..10

        def synthesise(text: str):
            return kokoro.create(text, voice=name, speed=speed, lang=language)

        return synthesise

    return serve(build)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])))
