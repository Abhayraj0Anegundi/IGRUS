"""Record samples of the user's voice to test the wake word.  Run: python -m igrus.voice.calibrate

Recording happens only after Start is pressed. Files stay in %LOCALAPPDATA%\\IGRUS\\calibration
and can be removed with:  python -m igrus.voice.calibrate --delete
"""

from __future__ import annotations

import argparse
import shutil
import sys
import wave
from pathlib import Path

import numpy as np

from ..config import data_dir, load_settings

RATE = 16000

# (file name, what to show, seconds)
PROMPTS = (
    [(f"wake_{i:02d}", "Rise, IGRUS", 3.0) for i in range(1, 11)]
    + [
        ("other_01", "Rise and shine, it is a new day", 4.0),
        ("other_02", "The price of rice is rising", 4.0),
        ("other_03", "What is the weather like today?", 4.0),
        ("other_04", "I agree with what you said", 4.0),
        ("other_05", "Can you explain how this works?", 4.0),
        ("room_01", "Stay quiet. Recording the room.", 6.0),
    ]
)


def folder() -> Path:
    return data_dir() / "calibration"


def save(path: Path, audio: np.ndarray) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())


def load(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as source:
        return np.frombuffer(source.readframes(source.getnframes()), np.int16).astype(np.float32) / 32768


def record_window() -> int:
    import sounddevice as sd
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QVBoxLayout, QWidget

    from ..ui import theme

    settings, _ = load_settings()
    device = None
    if settings.microphone_name:
        for index, info in enumerate(sd.query_devices()):
            if info["max_input_channels"] > 0 and settings.microphone_name.lower() in info["name"].lower():
                device = index
                break
    name = sd.query_devices(device if device is not None else sd.default.device[0])["name"]

    app = QApplication(sys.argv[:1])
    app.setStyleSheet(theme.STYLE + f"QWidget#root {{ background: {theme.NAVY}; }}")
    window = QWidget(objectName="root")
    window.setAttribute(Qt.WA_StyledBackground)
    window.setWindowTitle("IGRUS voice samples")
    window.setWindowFlag(Qt.WindowStaysOnTopHint)
    window.resize(560, 320)
    layout = QVBoxLayout(window)
    heading, prompt, note = QLabel(), QLabel(), QLabel()
    heading.setObjectName("title")
    prompt.setStyleSheet("font-size: 28px; font-weight: 600;")
    for label in (heading, prompt, note):
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
    button = QPushButton("Start recording")
    layout.addWidget(heading)
    layout.addStretch()
    layout.addWidget(prompt)
    layout.addWidget(note)
    layout.addStretch()
    layout.addWidget(button)
    heading.setText("VOICE SAMPLES")
    prompt.setText("16 short recordings, about 1 minute 30 seconds")
    note.setText(f"Microphone: {name}\nSit as you normally would and use your normal voice. "
                 "Say each line once, when it turns green. Nothing is recorded until you press Start.")

    state = {"index": 0, "chunks": []}
    folder().mkdir(parents=True, exist_ok=True)

    def show_next() -> None:
        if state["index"] >= len(PROMPTS):
            heading.setText("FINISHED")
            prompt.setStyleSheet("font-size: 28px; font-weight: 600;")
            prompt.setText("Thank you")
            note.setText("The microphone is closed. Go back to the chat and type: done")
            button.setText("Close")
            button.setEnabled(True)
            button.clicked.disconnect()
            button.clicked.connect(window.close)
            return
        _, text, _ = PROMPTS[state["index"]]
        heading.setText(f"{state['index'] + 1} of {len(PROMPTS)}  ·  get ready")
        prompt.setStyleSheet(f"font-size: 28px; font-weight: 600; color: {theme.MUTED};")
        prompt.setText(text)
        QTimer.singleShot(1300, record)

    def record() -> None:
        key, text, seconds = PROMPTS[state["index"]]
        state["chunks"] = []
        try:
            stream = sd.InputStream(
                samplerate=RATE, channels=1, dtype="float32", device=device,
                callback=lambda data, *_: state["chunks"].append(data[:, 0].copy()),
            )
            stream.start()
        except Exception as exc:
            heading.setText("MICROPHONE PROBLEM")
            note.setText(str(exc))
            return
        heading.setText(f"{state['index'] + 1} of {len(PROMPTS)}  ·  ● RECORDING")
        prompt.setStyleSheet(f"font-size: 28px; font-weight: 600; color: {theme.GREEN};")

        def finish() -> None:
            stream.stop()
            stream.close()
            audio = np.concatenate(state["chunks"]) if state["chunks"] else np.zeros(1, np.float32)
            save(folder() / f"{key}.wav", audio)
            peak = float(np.max(np.abs(audio)))
            note.setText(f"Last recording level: {peak:.2f}" + ("  (very quiet)" if peak < 0.05 else ""))
            state["index"] += 1
            show_next()

        QTimer.singleShot(int(seconds * 1000), finish)

    def start() -> None:
        button.setEnabled(False)
        button.setText("Recording in progress")
        show_next()

    button.clicked.connect(start)
    window.show()
    window.raise_()
    window.activateWindow()
    return app.exec()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="igrus.voice.calibrate")
    parser.add_argument("--delete", action="store_true", help="delete the recordings")
    args = parser.parse_args(argv)
    if args.delete:
        shutil.rmtree(folder(), ignore_errors=True)
        print("Recordings deleted." if not folder().exists() else "Some recordings could not be deleted.")
        return 0
    return record_window()


if __name__ == "__main__":
    sys.exit(main())
