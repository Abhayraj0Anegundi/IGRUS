"""Offline text-to-speech (Kokoro, or Windows voices), isolated in a child process.

Sentences are handed to the process as soon as they exist, so it can prepare the next
one while the current one plays. If speech crashes or hangs, only the child dies.
"""

from __future__ import annotations

import base64
import logging
import queue
import re
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

WORKER = Path(__file__).with_name("speech_worker.ps1")

# A full stop after these does not end a sentence.
_ABBREVIATIONS = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "fig", "approx", "inc", "ltd", "co",
    "rs", "no", "gen", "col", "lt", "sgt", "e.g", "i.e", "a.m", "p.m", "u.s", "u.k", "u.n",
}
_BOUNDARY = re.compile(r"[.!?]+[\"')\]”’]*(?=\s)|\n+")
_MINIMUM = 8  # shorter fragments ("Yes.") are joined to what follows


def speakable(text: str) -> str:
    """Strip markdown that would otherwise be read aloud."""
    text = re.sub(r"```.*?(```|\Z)", " Code shown on screen. ", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "link", text)
    text = re.sub(r"[*_`#>|]+", "", text)
    return " ".join(text.split())


def _ends_sentence(text: str, match: re.Match) -> bool:
    before = text[: match.start()]
    last_line = before.rsplit("\n", 1)[-1].strip()
    if match.group().startswith("\n"):
        return bool(before.strip())
    if not match.group().startswith("."):
        return True
    words = before.split()
    word = words[-1].lstrip("(\"'“‘").lower() if words else ""
    if word in _ABBREVIATIONS or (len(word) == 1 and word.isalpha() and word != "i"):
        return False  # "Dr." or an initial
    if re.fullmatch(r"(?:[a-z]\.)+[a-z]", word):
        return False  # dotted letters such as "a.i"
    return not re.fullmatch(r"\d{1,2}\.?", last_line)  # a list number such as "2."


class SentenceBuffer:
    """Turn a token stream into whole sentences so speech can start early."""

    def __init__(self) -> None:
        self._text = ""

    def feed(self, piece: str) -> list[str]:
        self._text += piece
        if "```" in self._text:  # hold code until the reply ends
            return []
        done, start = [], 0
        for match in _BOUNDARY.finditer(self._text):
            sentence = self._text[start: match.end()].strip()
            if len(sentence) >= _MINIMUM and _ends_sentence(self._text, match):
                done.append(sentence)
                start = match.end()
        self._text = self._text[start:].lstrip()
        return done

    def flush(self) -> list[str]:
        rest, self._text = self._text.strip(), ""
        return [rest] if rest else []


def windows_command(voice_name: str = "", rate: int = 0) -> list[str]:
    return [
        "powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", str(WORKER), "-VoiceName", voice_name, "-Rate", str(int(rate)),
    ]


class SpeechEngine:
    """Ordered queue of sentences spoken by the worker process.

    One dispatcher thread owns all state. Other threads only post events to it.
    on_state(speaking) and on_error(message) are called from that thread.
    """

    IDLE_GRACE = 0.4  # stay "speaking" across the brief wait for the next streamed sentence

    def __init__(
        self,
        voice_name: str = "",
        rate: int = 0,
        on_state: Callable[[bool], None] = lambda speaking: None,
        on_error: Callable[[str], None] = lambda message: None,
        command: list[str] | None = None,
        timeout: float = 90.0,
        fallback_command: list[str] | None = None,
    ) -> None:
        """command: the preferred voice worker. If it fails, fallback_command takes over."""
        self._command = command or windows_command(voice_name, rate)
        self._fallback = fallback_command
        self.using_fallback = False
        self._on_state = on_state
        self._on_error = on_error
        self._timeout = timeout
        self._events: queue.Queue = queue.Queue()
        self._pending: deque = deque()  # (text, done); empty text is a "when finished" marker
        self._lock = threading.Lock()
        self._process: subprocess.Popen | None = None
        self._generation = 0
        self._unspoken = 0  # sentences posted but not yet finished
        self._failures = 0
        self._speaking = False
        self._idle_since = 0.0
        self._progress = 0.0
        self.last_error: str | None = None
        self.ready = False
        self._thread = threading.Thread(target=self._run, name="speech", daemon=True)
        self._thread.start()

    # ---- called from other threads ---------------------------------------

    @property
    def available(self) -> bool:
        return self._failures < 3

    def warm(self) -> None:
        """Load the voice before it is first needed."""
        self._events.put(("warm",))

    def say(self, text: str, done: Callable[[], None] | None = None) -> bool:
        """Queue text. done() runs after the attempt, unless speech was interrupted.

        Returns False if nothing will be spoken, in which case done() is never called.
        """
        text = speakable(text)
        if not text or not self.available:
            return False
        with self._lock:
            self._unspoken += 1
            self._events.put(("say", self._generation, text, done))
        return True

    def when_done(self, done: Callable[[], None]) -> bool:
        """Run done() after everything queued so far (not if interrupted)."""
        if not self.available:
            return False
        with self._lock:
            self._events.put(("say", self._generation, "", done))
        return True

    def stop(self) -> None:
        """Interrupt current speech and drop anything queued."""
        with self._lock:
            self._generation += 1
            busy, self._unspoken = self._unspoken > 0, 0
            if busy:  # keep an idle worker: reloading a voice is slow
                self._kill_locked()
            self._events.put(("stop", busy))

    def reset(self) -> None:
        """Allow retrying after repeated failures."""
        self._failures = 0
        self.last_error = None

    def shutdown(self) -> None:
        self.stop()
        self._events.put(("quit",))
        self._thread.join(timeout=3)
        with self._lock:
            self._kill_locked()

    # ---- the dispatcher thread -------------------------------------------

    def _kill_locked(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process = None
            self.ready = False

    def _ensure_process(self) -> subprocess.Popen | None:
        with self._lock:
            if self._process is not None:
                return self._process
            try:
                process = subprocess.Popen(
                    self._command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as exc:
                self._events.put(("start_failed", str(exc)))
                return None
            self._process = process
        self._progress = time.monotonic()
        threading.Thread(target=self._read, args=(process,), name="speech-reader", daemon=True).start()
        return process

    def _read(self, process: subprocess.Popen) -> None:
        for line in process.stdout:
            self._events.put(("line", process, line.decode(errors="replace").strip()))
        self._events.put(("line", process, None))

    def _write(self, text: str) -> None:
        process = self._ensure_process()
        if process is None:
            return
        try:
            process.stdin.write(base64.b64encode(text.encode("utf-8")) + b"\n")
            process.stdin.flush()
        except (OSError, ValueError):
            pass  # the reader reports the dead process

    def _set_speaking(self, speaking: bool) -> None:
        if speaking != self._speaking:
            self._speaking = speaking
            self._on_state(speaking)

    def _run_markers(self) -> None:
        while self._pending and not self._pending[0][0]:
            _, done = self._pending.popleft()
            if done:
                done()

    def _finish_head(self) -> None:
        _, done = self._pending.popleft()
        with self._lock:
            self._unspoken = max(self._unspoken - 1, 0)
        if done:
            done()
        self._run_markers()
        if not self._pending:
            self._idle_since = time.monotonic()

    def _waiting(self) -> bool:
        return any(text for text, _ in self._pending)

    def _failed(self, reason: str) -> None:
        with self._lock:
            self._kill_locked()
        if not self._waiting():
            log.warning("The voice process ended while idle: %s", reason)
            return
        if self._fallback:
            log.error("Preferred voice failed, switching to the Windows voice: %s", reason)
            self._command, self._fallback = self._fallback, None
            self.using_fallback = True
            self._on_error("The natural voice failed, so I switched to the Windows voice.")
        else:
            self._failures += 1
            self.last_error = reason
            log.error("Speech failed (%d): %s", self._failures, reason)
            self._on_error(
                "Speech output failed." if self.available
                else "Speech output failed three times and has been paused. Text replies still work."
            )
            if self.available:
                self._finish_head()  # give up on this sentence only
            else:
                self._pending.clear()
                with self._lock:
                    self._unspoken = 0
                self._idle_since = time.monotonic()
        for text, _ in self._pending:
            if text:
                self._write(text)
        self._progress = time.monotonic()

    def _run(self) -> None:
        while True:
            try:
                event = self._events.get(timeout=0.1)
            except queue.Empty:
                now = time.monotonic()
                if self._speaking and not self._pending and now - self._idle_since >= self.IDLE_GRACE:
                    self._set_speaking(False)
                if self._waiting() and now - self._progress > self._timeout:
                    self._failed("the speech process stopped responding")
                continue
            kind = event[0]
            if kind == "quit":
                return
            if kind == "warm":
                self._ensure_process()
            elif kind == "stop":
                self._pending.clear()
                self._set_speaking(False)
                if event[1] and self.available:
                    self._ensure_process()  # have a loaded voice ready for the next reply
            elif kind == "say":
                _, generation, text, done = event
                if generation != self._generation or not self.available:
                    continue
                self._pending.append((text, done))
                if text:
                    if sum(1 for t, _ in self._pending if t) == 1:
                        self._progress = time.monotonic()
                    self._set_speaking(True)
                    self._write(text)
                self._run_markers()
            elif kind == "start_failed":
                self._failed(event[1])
            elif kind == "line":
                _, process, line = event
                if process is not self._process:
                    continue  # deliberately replaced
                self._progress = time.monotonic()
                if line == "READY":
                    self.ready = True
                elif line == "OK" and self._waiting():
                    self._failures = 0
                    self.last_error = None
                    self._finish_head()
                else:
                    self._failed(line or "the speech process stopped")
