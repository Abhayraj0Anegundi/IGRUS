# 3. Speech: faster-whisper, Silero and Kokoro

**Decision:** faster-whisper (large-v3-turbo on the GPU for requests and the wake phrase; small.en on the CPU
without a graphics card and as backup), Silero to detect speech, Kokoro to speak with the Windows voice as backup. (Piper was a second backup until 1 December 2026; it was
removed because of its voice's licensing.)
**Alternatives:** Vosk; Windows speech; a keyword-spotting wake model; loudness-based endpointing.
**Reasons (measured here):** recognition 0.33 s on the GPU against 1.45 s; a keyword model detected the
owner's phrase 0 of 10 times; a loudness rule cut quiet speech off.
**Trade-offs:** The wake check costs CPU whenever something short is said and takes about 1.5 s; about
3.8 GB of downloads.
