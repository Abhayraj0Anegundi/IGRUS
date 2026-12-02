"""Microphone, wake word and speech recognition, run as a child process.

Everything stays on this computer: no network access is used and audio is never written
to disk. The microphone is open only while listening or while the wake word is enabled.

Commands (JSON lines on stdin): listen, cancel, wake {enabled}, mute {muted},
pause {paused}, quit.
Events (JSON lines on stdout): ready, mic, wake, listening, level, transcribing,
transcript, no_speech, cancelled, error.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import sys
import threading
import time
from collections import deque

import numpy as np

RATE = 16000
BLOCK = 1600  # 100 ms

# How speech-to-text writes the name, and the word before it, when the wake phrase is said.
_NAME = re.compile(r"^(?:i|e|ee|ai|ei|y)g+l?h?r(?:i|u|e|ee|oo|a)s{1,2}h?$")
_CALL = {"rise", "arise", "rice", "raise", "rais", "ryze", "rize"}


def is_wake_phrase(text: str) -> bool:
    """A short utterance with "Rise" directly followed by the name."""
    words = re.findall(r"[a-z]+", text.lower().replace("'", ""))
    if len(words) > 4:
        return False  # a sentence that merely mentions these words
    return any(first in _CALL and _NAME.match(second) for first, second in zip(words, words[1:]))


# Heard without any hint, the name comes out as "Igris", "egress" or "big gris".
_NAME_SOUND = re.compile(r"^[a-z]{0,2}g{1,2}r(?:i|u|e|ee|oo)s{1,2}h?$")
# Also "Iglis", "Igrid" and "Igrat": a vowel, then g with r or l.
_NAME_VARIANT = re.compile(r"^[aei]y?g{1,2}[rl](?:i|e|a|u|ee)[a-z]{0,3}$")
_ORDINARY = {"agrees", "agres", "agree", "agreed", "degrees", "digress", "ogres", "eglet"}


def sounds_like_name(text: str) -> bool:
    """The second opinion, on a transcript made without being told what to expect."""
    words = re.findall(r"[a-z]+", text.lower().replace("'", ""))
    return len(words) <= 5 and any(
        (_NAME_SOUND.match(w) or _NAME_VARIANT.match(w)) and w not in _ORDINARY for w in words)


class VoiceDetector:
    """Is this block human speech? Uses the Silero model, so quiet voices still count."""

    FRAME = 512

    def __init__(self) -> None:
        from faster_whisper.vad import get_vad_model

        self.model = get_vad_model()
        self.recent = np.zeros(self.FRAME * 32, np.float32)  # about one second of context

    def __call__(self, block: np.ndarray, speaking: bool) -> bool:
        self.recent = np.concatenate([self.recent, block])[-len(self.recent):]
        peak = float(np.max(np.abs(self.recent)))
        # Lift very quiet microphones, but not so far that silence becomes noise.
        gain = min(0.5 / peak, 8.0) if 0 < peak < 0.5 else 1.0
        probabilities = np.asarray(self.model((self.recent * gain).astype(np.float32))).reshape(-1)
        newest = probabilities[-(len(block) // self.FRAME + 1):]
        return float(newest.max()) > (0.2 if speaking else 0.4)


class Endpointer:
    """Decide when someone has started and finished speaking.

    is_speech(block, speaking) normally comes from VoiceDetector; without it, loudness is used.
    """

    SHORT_UTTERANCE = 1.2  # after only a word or two, wait longer: the sentence is probably coming
    SHORT_PAUSE = 4.5

    def __init__(self, start_timeout=8.0, end_silence=3.0, max_length=90.0, is_speech=None) -> None:
        self.is_speech = is_speech
        self.voiced = 0.0
        self.start_timeout = start_timeout
        self.end_silence = end_silence
        self.max_length = max_length
        self.noise = 0.004
        self.elapsed = 0.0
        self.silence = 0.0
        self.spoken = 0.0  # time since speech began; the length limit counts from here
        self.loud_blocks = 0
        self.speaking = False
        self.preroll: deque = deque(maxlen=6)
        self.blocks: list = []

    def feed(self, block: np.ndarray) -> str | None:
        """Returns None to keep going, 'done' for an utterance, 'timeout' for silence."""
        seconds = len(block) / RATE
        self.elapsed += seconds
        if self.is_speech is not None:
            loud = self.is_speech(block, self.speaking)
        else:
            level = float(np.sqrt(np.mean(np.square(block)))) if len(block) else 0.0
            threshold = min(max(self.noise * 3.0, 0.008), 0.06)
            # Once someone is talking, softer syllables still count as talking.
            loud = level > (threshold * 0.6 if self.speaking else threshold)
            if not loud:
                self.noise = 0.9 * self.noise + 0.1 * level
        if loud:
            self.voiced += seconds
        if not self.speaking:
            self.preroll.append(block)
            self.loud_blocks = self.loud_blocks + 1 if loud else 0
            if self.loud_blocks >= 2:
                self.speaking = True
                self.blocks = list(self.preroll)
            elif self.elapsed >= self.start_timeout:
                return "timeout"
            return None
        self.blocks.append(block)
        self.spoken += seconds
        self.silence = 0.0 if loud else self.silence + seconds
        pause = self.end_silence if self.voiced >= self.SHORT_UTTERANCE else max(self.end_silence, self.SHORT_PAUSE)
        if self.silence >= pause - 1e-6 or self.spoken >= self.max_length:
            return "done"
        return None

    def audio(self) -> np.ndarray:
        return np.concatenate(self.blocks) if self.blocks else np.zeros(0, dtype=np.float32)


class PhraseWake:
    """Wake word by listening for a short utterance and reading it with speech-to-text.

    A small keyword model was tried first and heard the owner's "Rise, IGRUS" 0 times in 10.
    The recogniser costs processor time only when something short is actually said.
    """

    END_SILENCE = 0.5
    MIN_SPEECH = 0.3
    MAX_LENGTH = 3.0  # anything longer is conversation or television

    def __init__(self, detector, recogniser, report=lambda matched, seconds, took: None, strict=True) -> None:
        self.strict = strict
        self.detector = detector
        self.recogniser = recogniser
        self.report = report
        self.preroll: deque = deque(maxlen=4)
        self.reset()

    def reset(self) -> None:
        self.preroll.clear()
        self.blocks: list = []
        self.active = False
        self.voiced = self.silence = self.length = 0.0

    def feed(self, block: np.ndarray) -> bool:
        seconds = len(block) / RATE
        speech = self.detector(block, self.active)
        if not self.active:
            self.preroll.append(block)
            if speech:
                self.active = True
                self.blocks = list(self.preroll)
                self.voiced = self.length = seconds
            return False
        self.length += seconds
        if self.length <= self.MAX_LENGTH:
            self.blocks.append(block)
        if speech:
            self.voiced += seconds
            self.silence = 0.0
            return False
        self.silence += seconds
        if self.silence < self.END_SILENCE - 1e-6:
            return False
        short = self.length - self.silence <= self.MAX_LENGTH and self.voiced >= self.MIN_SPEECH - 1e-6
        audio = np.concatenate(self.blocks)
        length = self.length
        self.reset()
        if not short:
            return False
        started = time.monotonic()
        # Told to expect the phrase, the recogniser sometimes hears it in other sounds. So a match
        # must be confirmed by listening again without the hint.
        matched = is_wake_phrase(self.recogniser.transcribe_wake(audio))
        if matched and self.strict:
            matched = sounds_like_name(self.recogniser.transcribe_plain(audio))
        self.report(matched, length, time.monotonic() - started)
        return matched


def add_cuda_libraries(folder: str) -> None:
    """Make the NVIDIA libraries installed in a separate folder loadable."""
    root = os.path.join(folder, "nvidia")
    if not os.path.isdir(root):
        return
    for name in os.listdir(root):
        binaries = os.path.join(root, name, "bin")
        if os.path.isdir(binaries):
            os.add_dll_directory(binaries)
            os.environ["PATH"] = binaries + os.pathsep + os.environ.get("PATH", "")


class Recogniser:
    """The small model reads the wake phrase when there is no graphics card.
    A larger model on the graphics card reads requests, with the small one as fallback."""

    accurate = None
    accurate_problem = ""

    def load_accurate(self, folder: str, cuda: str) -> None:
        try:
            add_cuda_libraries(cuda)
            from faster_whisper import WhisperModel

            model = WhisperModel(folder, device="cuda", compute_type="int8_float16", local_files_only=True)
            list(model.transcribe(np.zeros(RATE, np.float32), language="en")[0])  # fail now, not later
            self.accurate = model
        except Exception as exc:
            self.accurate_problem = str(exc).replace("\n", " ")[:200]

    @property
    def description(self) -> str:
        return "large-v3-turbo on the graphics card" if self.accurate else "small.en on the processor"

    def __init__(self, folder: str) -> None:
        self.lock = threading.Lock()
        from faster_whisper import WhisperModel

        # CPU int8 leaves the graphics memory to the language model.
        self.model = WhisperModel(folder, device="cpu", compute_type="int8", cpu_threads=6, local_files_only=True)

    def transcribe_wake(self, audio: np.ndarray) -> str:
        """Short clip, told to expect the wake phrase."""
        return self._for_wake(audio, "Rise, IGRUS")

    def transcribe_plain(self, audio: np.ndarray) -> str:
        """The same clip with no expectation given."""
        return self._for_wake(audio, None)

    def _for_wake(self, audio: np.ndarray, hotwords: str | None) -> str:
        """The graphics-card model if loaded: it woke far more often and much sooner than the small one."""
        with self.lock:
            if self.accurate is not None:
                try:
                    return self._transcribe(self.accurate, audio, hotwords=hotwords, temperature=0.0)
                except Exception as exc:  # for example out of graphics memory
                    self.accurate, self.accurate_problem = None, str(exc)[:200]
            return self._transcribe(self.model, audio, hotwords=hotwords, temperature=0.0)

    def transcribe(self, audio: np.ndarray) -> str:
        with self.lock:
            if self.accurate is not None:
                try:
                    return self._transcribe(self.accurate, audio)
                except Exception as exc:  # for example out of graphics memory
                    self.accurate, self.accurate_problem = None, str(exc)[:200]
            return self._transcribe(self.model, audio)

    HINTS = "IGRUS stock, share price, Reliance stock, TCS, Infosys, Nifty, Sensex, Tesla"

    def _transcribe(self, model, audio: np.ndarray, hotwords=HINTS, **extra) -> str:
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        if 0.001 < peak < 0.7:
            audio = audio * min(0.7 / peak, 15.0)
        segments, _ = model.transcribe(
            audio, language="en", beam_size=3, vad_filter=True, condition_on_previous_text=False,
            # Names to favour. A long example prompt made the model "hear" those phrases in noise.
            hotwords=hotwords, **extra,
        )
        return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.7).strip()


class Draft:
    """Transcribe while still waiting to be sure the speaker has finished."""

    AFTER_SILENCE = 0.5
    QUESTION_PAUSE = 1.8  # a clear question may end sooner than other speech

    def __init__(self, recogniser, turn: Endpointer) -> None:
        self.voiced = turn.voiced  # unchanged voiced time means nothing more was said
        self.text: str | None = None
        audio = turn.audio()
        self.thread = threading.Thread(target=self._work, args=(recogniser, audio), daemon=True)
        self.thread.start()

    def _work(self, recogniser, audio) -> None:
        try:
            self.text = recogniser.transcribe(audio)
        except Exception:
            self.text = None  # the final transcription will try again and report

    def is_finished_question(self, turn: Endpointer) -> bool:
        return (
            self.voiced == turn.voiced
            and turn.silence >= self.QUESTION_PAUSE
            and turn.voiced >= Endpointer.SHORT_UTTERANCE
            and bool(self.text)
            and self.text.rstrip().endswith("?")
            and len(self.text.split()) >= 4
        )


class Worker:
    def __init__(self, args, emit) -> None:
        self.args = args
        self.emit = emit
        self.commands: queue.Queue = queue.Queue()
        self.audio: queue.Queue = queue.Queue(maxsize=100)
        self.stream = None
        self.sd = None
        self.recogniser = None
        self.detector = None
        self.wake = None
        self.wake_enabled = False
        self.muted = False
        self.paused = False
        self.endpointer: Endpointer | None = None
        self.draft: Draft | None = None
        self.last_audio = 0.0
        self.mic_failures = 0
        self.retry_at = 0.0
        self.running = True
        self.meter_left = 0.0  # seconds of level measurement still wanted
        self.meter_peak = 0.0

    def run(self) -> None:
        try:
            import sounddevice

            self.sd = sounddevice
            self.recogniser = Recogniser(self.args.whisper)
            if self.args.accurate:
                self.recogniser.load_accurate(self.args.accurate, self.args.cuda)
                if self.recogniser.accurate_problem:
                    self.emit(event="warning",
                              message=f"Graphics card recognition unavailable: {self.recogniser.accurate_problem}")
        except Exception as exc:
            self.emit(event="error", fatal=True, message=f"Speech recognition could not start: {exc}")
            return
        try:
            self.detector = VoiceDetector()
        except Exception as exc:  # loudness detection still works
            self.emit(event="warning", message=f"Speech detector unavailable: {exc}")
        wake_problem = ""
        if self.detector is not None:
            self.wake = PhraseWake(
                self.detector, self.recogniser,
                lambda matched, seconds, took: self.emit(
                    event="wake_checked", matched=matched, seconds=round(seconds, 1), took=round(took, 1)),
            )
        else:
            wake_problem = "The speech detector is unavailable."
        self.emit(event="ready", wake_available=self.wake is not None, wake_problem=wake_problem,
                  recogniser=self.recogniser.description)
        threading.Thread(target=self._read_commands, daemon=True).start()
        while self.running:
            try:
                self._step()
            except Exception as exc:
                self.endpointer = None
                self._close()
                self.emit(event="error", message=str(exc))
                time.sleep(0.5)
        self._close()

    def _read_commands(self) -> None:
        for line in sys.stdin:
            try:
                self.commands.put(json.loads(line))
            except ValueError:
                continue
        self.commands.put({"cmd": "quit"})  # the application went away

    def _handle(self, command: dict) -> None:
        name = command.get("cmd")
        if name == "quit":
            self.running = False
        elif name == "listen":
            self.mic_failures = 0
            self.retry_at = 0.0
            if self.muted:
                self.emit(event="error", message="The microphone is muted.")
                return
            self._drain()
            self.draft = None
            self.endpointer = Endpointer(
                end_silence=self.args.pause, max_length=self.args.max_length, is_speech=self.detector
            )
            self.emit(event="listening")
        elif name == "sensitivity":
            if self.wake is not None:
                self.wake.strict = command.get("value") != "normal"
        elif name == "meter":  # loudness only: nothing is kept or recognised
            if not self.muted:
                self.mic_failures, self.retry_at = 0, 0.0
                self._drain()
                self.meter_left, self.meter_peak = 5.0, 0.0
        elif name == "finish":  # "I am done talking"
            if self.endpointer is not None:
                if self.endpointer.speaking:
                    self._finish("done", "button")
                else:
                    self.endpointer = None
                    self.emit(event="cancelled")
        elif name == "cancel":
            if self.endpointer is not None:
                self.endpointer = None
                self.emit(event="cancelled")
        elif name == "wake":
            self.wake_enabled = bool(command.get("enabled"))
            self.mic_failures = 0
            self.retry_at = 0.0
            if self.wake:
                self.wake.reset()
        elif name == "mute":
            self.muted = bool(command.get("muted"))
            if self.muted and self.endpointer is not None:
                self.endpointer = None
                self.emit(event="cancelled")
        elif name == "pause":
            paused = bool(command.get("paused"))
            if self.paused and not paused:
                self._drain()  # do not react to IGRUS's own voice
                if self.wake:
                    self.wake.reset()
            self.paused = paused

    def _wants_microphone(self) -> bool:
        if self.muted:
            return False
        if self.endpointer is not None or self.meter_left > 0:
            return True
        return self.wake_enabled and self.wake is not None and self.mic_failures < 3

    def _step(self) -> None:
        wanted = self._wants_microphone() and time.monotonic() >= self.retry_at
        try:
            command = self.commands.get(block=not wanted, timeout=None if wanted else 0.2)
            self._handle(command)
            return
        except queue.Empty:
            pass
        if not wanted:
            if self.stream is not None and not self._wants_microphone():
                self._close()
            return
        if self.stream is None and not self._open():
            return
        try:
            block = self.audio.get(timeout=0.1)
        except queue.Empty:
            if time.monotonic() - self.last_audio > 3:
                self._microphone_failed("The microphone stopped sending audio.")
            return
        self.mic_failures = 0
        self.last_audio = time.monotonic()
        if self.meter_left > 0:
            self.meter_peak = max(self.meter_peak, float(np.max(np.abs(block))))
            self.meter_left -= len(block) / RATE
            if self.meter_left <= 1e-6:
                self.meter_left = 0.0
                self.emit(event="meter", peak=round(self.meter_peak, 3))
        elif self.endpointer is not None:
            self._listen(block)
        elif not self.paused and self.wake and self.wake.feed(block):
            self.emit(event="wake")

    def _listen(self, block: np.ndarray) -> None:
        result = self.endpointer.feed(block)
        self.emit(event="level", value=round(min(float(np.sqrt(np.mean(np.square(block)))) * 12, 1.0), 2))
        if result is not None:
            self._finish(result)
            return
        turn = self.endpointer
        if turn.speaking and turn.silence >= Draft.AFTER_SILENCE:
            stale = self.draft is None or self.draft.voiced != turn.voiced
            if stale and (self.draft is None or not self.draft.thread.is_alive()):
                self.draft = Draft(self.recogniser, turn)
            elif self.draft.is_finished_question(turn):
                self._finish("done", "question")

    def _finish(self, result: str, reason: str = "pause") -> None:
        turn = self.endpointer
        audio = turn.audio()
        draft, self.draft = self.draft, None
        self.endpointer = None
        if turn.spoken >= turn.max_length:
            reason = "length limit"
        elif result == "timeout":
            reason = "nothing heard"
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        # Timing and level only: what was said is never logged.
        self.emit(event="turn", seconds=round(turn.spoken, 1), speech=round(turn.voiced, 1),
                  peak=round(peak, 3), reason=reason)
        if not self.wake_enabled:
            self._close()
        # A click or hiss is not a request, and a recogniser asked to read it will invent one.
        if result == "timeout" or turn.voiced < 0.3 - 1e-6 or peak < 0.01:
            self.emit(event="no_speech")
            return
        self.emit(event="transcribing")
        text = None
        if draft is not None and draft.voiced == turn.voiced:
            draft.thread.join()
            text = draft.text
        if text is None:
            text = self.recogniser.transcribe(audio)
        self._drain()
        self.emit(**({"event": "transcript", "text": text} if text else {"event": "no_speech"}))

    def _device(self):
        wanted = self.args.microphone.lower()
        if wanted:
            for index, device in enumerate(self.sd.query_devices()):
                if device["max_input_channels"] > 0 and wanted in device["name"].lower():
                    return index
        return None

    def _open(self) -> bool:
        def callback(data, frames, timing, status):
            try:
                self.audio.put_nowait(data[:, 0].copy())
            except queue.Full:
                pass

        try:
            self.sd._terminate()  # refresh the device list after plug/unplug
            self.sd._initialize()
            device = self._device()
            self.stream = self.sd.InputStream(
                samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK, device=device, callback=callback
            )
            self.stream.start()
        except Exception as exc:
            self._microphone_failed(f"The microphone could not be opened: {exc}")
            return False
        self.last_audio = time.monotonic() + 1
        name = self.sd.query_devices(device if device is not None else self.sd.default.device[0])["name"]
        self.emit(event="mic", open=True, device=name)
        return True

    def _microphone_failed(self, message: str) -> None:
        """At most three attempts, spaced out; then wait for the user."""
        self._close()
        self.mic_failures += 1
        self.retry_at = time.monotonic() + 3 * self.mic_failures
        listening = self.endpointer is not None
        self.endpointer = None
        if listening or self.mic_failures >= 3:
            self.emit(event="error", message=message)

    def _close(self) -> None:
        if self.stream is None:
            return
        stream, self.stream = self.stream, None
        try:
            stream.abort()
            stream.close()
        finally:
            self._drain()
            self.emit(event="mic", open=False, device="")

    def _drain(self) -> None:
        while not self.audio.empty():
            try:
                self.audio.get_nowait()
            except queue.Empty:
                break
        self.last_audio = time.monotonic()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--whisper", required=True)
    parser.add_argument("--microphone", default="")
    parser.add_argument("--accurate", default="")
    parser.add_argument("--cuda", default="")
    parser.add_argument("--pause", type=float, default=3.0)
    parser.add_argument("--max-length", type=float, default=90.0)
    args = parser.parse_args()

    protocol = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)

    def emit(**message) -> None:
        protocol.write(json.dumps(message) + "\n")

    Worker(args, emit).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
