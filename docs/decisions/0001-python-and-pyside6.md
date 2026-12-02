# 1. Python and PySide6

**Decision:** Python 3.12 with PySide6-Essentials.
**Alternatives:** Electron; C# with WPF; Tauri.
**Reasons:** The speech and model libraries are Python; Qt gives translucent, frameless, always-on-top
native windows without a browser engine.
**Trade-offs:** Windows packaging is harder; the global interpreter lock means heavy work needs threads
that release it, or separate processes. Python 3.14 was avoided because audio packages lagged.
