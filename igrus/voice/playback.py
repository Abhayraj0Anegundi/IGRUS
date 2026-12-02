"""Gap-free playback for a voice process.

Protocol (shared with speech_worker.ps1): prints READY, then reads one base64 sentence per
line and answers OK or ERR for each, in order. Here the next sentence is synthesised while
the current one plays, on a single audio stream, so there is no dead air between them.
"""

from __future__ import annotations

import base64
import os
import queue
import sys
import threading

import numpy as np

LEAD = 0.12  # silence when the device opens, so the first syllable is not clipped
GAP = 0.18  # natural pause between sentences
IDLE_CLOSE = 90.0  # opening the speaker costs about 1.4 s, so keep it during a conversation


def trim(audio: np.ndarray, rate: int, keep: float = 0.03) -> np.ndarray:
    """Remove the silence the voice puts around each sentence."""
    loud = np.flatnonzero(np.abs(audio) > 0.01)
    if not len(loud):
        return audio[:0]
    margin = int(rate * keep)
    return audio[max(loud[0] - margin, 0): loud[-1] + margin]


def synthesise_loop(synthesise, texts: queue.Queue, clips: queue.Queue) -> None:
    """synthesise(text) -> (float audio, sample rate)."""
    while (text := texts.get()) is not None:
        try:
            audio, rate = synthesise(text)
            clips.put((trim(np.asarray(audio, dtype=np.float32), rate), rate, None))
        except Exception as exc:
            clips.put((None, 0, str(exc).replace("\n", " ")))
    clips.put(None)


def play_loop(clips: queue.Queue, waiting, reply, sd) -> None:
    """waiting() says whether another sentence is on its way."""
    stream = None
    while True:
        try:
            item = clips.get(timeout=IDLE_CLOSE if stream else None)
        except queue.Empty:
            stream.close()
            stream = None
            continue
        if item is None:
            break
        audio, rate, problem = item
        if problem:
            reply("ERR " + problem)
            continue
        try:
            if stream is None or stream.samplerate != rate:
                if stream is not None:
                    stream.close()
                sd._terminate()  # pick up a newly connected headset
                sd._initialize()
                stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32")
                stream.start()
                stream.write(np.zeros(int(rate * LEAD), np.float32))
            stream.write(np.concatenate([audio, np.zeros(int(rate * GAP), np.float32)]))
            if not waiting():
                sd.sleep(int(stream.latency * 1000))  # let the last sentence be heard
            reply("OK")
        except Exception as exc:
            stream = None
            reply("ERR " + str(exc).replace("\n", " "))
    if stream is not None:
        stream.close()


def serve(build) -> int:
    """Run the protocol. build() loads a voice and returns synthesise(text) -> (audio, rate)."""
    # Keep the protocol channel clean: anything libraries print goes to stderr.
    protocol = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)
    try:
        import sounddevice as sd

        synthesise = build()
        synthesise("Ready.")  # the first synthesis is the slow one
    except Exception as exc:
        protocol.write("FAIL " + str(exc).replace("\n", " ") + "\n")
        return 1
    protocol.write("READY\n")

    texts: queue.Queue = queue.Queue()
    clips: queue.Queue = queue.Queue(maxsize=3)
    outstanding = [0]
    lock = threading.Lock()

    def reply(line: str) -> None:
        with lock:
            outstanding[0] -= 1
        protocol.write(line + "\n")

    threading.Thread(target=synthesise_loop, args=(synthesise, texts, clips), daemon=True).start()
    player = threading.Thread(target=play_loop, args=(clips, lambda: outstanding[0] > 1, reply, sd), daemon=True)
    player.start()
    for line in sys.stdin:
        try:
            text = base64.b64decode(line.strip()).decode("utf-8")
        except ValueError:
            text = ""
        with lock:
            outstanding[0] += 1
        texts.put(text or " ")
    texts.put(None)
    player.join(timeout=60)
    return 0
