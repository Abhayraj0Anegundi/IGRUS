# IGRUS

[![tests](https://github.com/Abhayraj0Anegundi/IGRUS/actions/workflows/tests.yml/badge.svg)](https://github.com/Abhayraj0Anegundi/IGRUS/actions/workflows/tests.yml)

**An offline-first voice assistant for Windows 11. The language model, speech recognition and voice run on your own computer, and the model can choose actions but can never run a command.**

Say "Rise, IGRUS" (or press Ctrl+Alt+I), ask for something, and it answers aloud in a floating panel. It can open apps, move files, set reminders, read documents you allow, check the weather and plan a few steps ahead. It asks before anything that changes something, and shows you its plan before running it.

> **Status: early access (0.15).** Windows 11 only, developed and tried on one computer. Not production-ready. Written with Claude Code; no independent code or security review has taken place. See [Testing and verification](#testing-and-verification).

![Conversation panel, notification cards and orb](docs/images/assistant.png)

*Made-up example data.*

## Highlights
- **The model chooses; fixed code acts.** The model only picks from fixed lists, its pick is checked, and ordinary Python does the work. No model output is executed, and there is no shell.
- **Confirmation by design.** Deleting, typing, clicking, power actions and Git pushes are described first. "Okay" never counts as yes, and an unanswered question expires after 60 seconds.
- **Plans checked against your words.** A plan shows every step as required or optional with exact reminder dates, asks instead of guessing a city, a time or an exam subject, and says what it cannot do.
- **Local first.** Chat, speech in and out, memory, reminders and documents stay on the computer. Online features are listed, switchable and labelled.
- **Crash isolation.** Listening and speaking run in their own processes, so a native crash in audio or model code cannot take the window down.
- **Evidence over claims.** 946 automated tests, a scripted end-to-end run against the real model, and a written list of what is still unverified.

## What it can do
- Talk or type, with spoken replies: wake phrase (off by default), **Ctrl+Alt+I**, or click the orb.
- Chat and study help from a local model.
- Documents, only in folders you allow: find, summarise, question, compare, report duplicates.
- Files: create, move, copy, rename, delete (to the Recycle Bin) and edit plain text, each after your yes.
- Laptop: open apps and websites, browser tabs, media and window keys, typing, clicking a named button, screenshot, lock, shut down and restart.
- Reminders, timers, alarms, and memories you can view and delete.
- Several requests in one sentence, and multi-step plans you approve before they run.
- Coding help and Git, with a confirmation before every change.
- Online, when a request needs it: weather, news, web search, share prices, YouTube.

Example requests: "How is my laptop?", "Set a timer for 5 minutes", "Search my documents for resume" (then choose a folder), "Create a file called groceries" (then "yes"), "Check the weather in Pune and then remind me at 7 pm to study". A 3 to 5 minute walkthrough: [docs/DEMO.md](docs/DEMO.md).

## Screenshots
Both screenshots were rendered offscreen from the real interface widgets with made-up data. There is no video or recorded demonstration yet.

![A plan before it runs: required and optional steps, an exact reminder date, and what cannot be done](docs/images/plan-review.png)

![The orb: standing by, listening, thinking, speaking, asking](docs/images/orb.png)

## Architecture
```mermaid
flowchart LR
    MIC([Microphone]) --> VAD[Silero<br/>voice detection] --> WAKE[Wake-word check] --> STT[faster-whisper]
    VAD -- after activation --> STT
    STT --> CTRL[Controller<br/>exact commands first]
    CTRL <--> LLM[Llama 3.1 8B<br/>via Ollama]
    CTRL --> PERM{{Permissions and<br/>confirmations}}
    CTRL --> REG[Tool registry]
    REG --> PERM
    PERM --> LOCAL[Desktop, files, Git]
    REG --> NET[Online tools]
    CTRL --> UI[PySide6<br/>orb, panel, cards]
    CTRL --> TTS[Kokoro<br/>or Windows voice]
```
The full diagram, and what does and does not pass through the tool registry, is in [ARCHITECTURE.md](ARCHITECTURE.md). Design decisions and the alternatives that were rejected: [docs/decisions](docs/decisions).

| Part | How it works here | Where |
|---|---|---|
| Voice input | A listening process detects speech with Silero and transcribes it with faster-whisper (`large-v3-turbo` on an NVIDIA card, `small.en` otherwise). The wake phrase is a short utterance read by the same recogniser (an optional strict mode checks it twice). | `igrus/voice/listen_worker.py` |
| Local model | Ollama on this computer, over loopback only. Replies stream and can be cancelled mid-flight. Tool choice is constrained to a JSON schema. A GPU failure retries once on the processor. | `igrus/ai/` |
| Voice output | Sentences go to a speaking process as soon as they exist. Kokoro synthesises the next while the last plays; a Windows voice takes over if Kokoro fails. | `igrus/voice/tts.py`, `playback.py` |
| Planning | The model fills in a form once from a fixed list of actions. Code checks it against your words, you approve it, then steps run one at a time through the normal path. | `igrus/core/planner.py`, `plan_draft.py`, `chains.py` |
| Tools and permissions | A registry validates arguments and enforces time limits for online, document and system tools. Folders must be allowed; changes are confirmed. | `igrus/core/`, `igrus/files/access.py` |
| Memory | SQLite with versioned migrations and secure delete: history, memories, reminders, permissions and an activity list. | `igrus/memory/`, `igrus/assist/` |
| Desktop control | Windows keys, typing and window calls, plus PowerShell scripts using UI Automation to click a named control only when exactly one matches. | `igrus/hands.py`, `igrus/system/` |
| Online and offline | News, weather, search, prices and articles are registered tools with time limits, each switchable in settings. | `igrus/online/` |

## How a request flows
1. **Voice in.** The listening process detects speech and transcribes it locally. Typing and the hotkey skip the wake check.
2. **Exact commands first.** The controller matches fixed commands ("set a timer for 5 minutes") before involving the model.
3. **Reasoning.** Otherwise the local model streams a reply or picks an action from a fixed, schema-constrained list. For multi-step requests it fills in a plan form once.
4. **Checking.** Code rebuilds the pick as an ordinary command and checks it against your words, folder permissions and the confirmation rules. Nothing the model writes is executed.
5. **Action.** Approved steps run one at a time through the tool registry, desktop calls or online tools. Plans retry a failed step once.
6. **Voice and screen out.** Text appears in the panel and cards as it is written, and sentences are spoken as soon as they exist.

## Technology stack
| Purpose | Choice |
|---|---|
| Language and interface | Python 3.12, PySide6 (Qt) |
| Language model | Llama 3.1 8B through Ollama |
| Speech detection and recognition | Silero VAD, faster-whisper |
| Speech output | Kokoro (ONNX), with the Windows voice as fallback |
| Storage | SQLite |
| Documents | pypdf, python-docx, openpyxl |
| Desktop control | Win32 calls, PowerShell, Windows UI Automation |
| Tests and CI | pytest; GitHub Actions on Windows |

## Offline and online
| Works offline | Needs the internet |
|---|---|
| Chat, wake phrase, speech recognition, spoken replies | Weather, news, articles, web search, research |
| Reminders, memories, documents, file changes | Share prices and charts, YouTube |
| Laptop control, local Git | Websites, GitHub, first-time downloads |

If the local model judges a question to be about current facts, search words are sent without asking first. Set `"online_search": false` to stop all lookups; plans respect it too. News, weather and price answers come with cards naming the source.

## Install and run
**Requirements:** Windows 11, Python 3.12, Git, [Ollama](https://ollama.com) with `llama3.1:8b`, and 16 GB of RAM or more. An NVIDIA card with 8 GB is recommended; without one everything runs on the processor, much more slowly (not tried on such a computer). Developed on a Core i9 with 32 GB and an RTX 4060 Laptop.

In PowerShell:
```powershell
git clone https://github.com/Abhayraj0Anegundi/IGRUS.git
cd IGRUS
ollama pull llama3.1:8b
powershell -ExecutionPolicy Bypass -File .\setup.ps1
& "$env:LOCALAPPDATA\IGRUS\venv\Scripts\python.exe" -m igrus.voice.download --best
powershell -ExecutionPolicy Bypass -File .\run.ps1
```
`--best` (about 4 GB more) brings the Kokoro voice and graphics-card recognition; without it you get the Windows voice and the smaller recognition model. **The wake phrase is off by default**: tick **Wake word** in the tray menu to turn it on (the microphone then stays open); until then use Ctrl+Alt+I, the Talk button, or type. `setup.ps1` also adds Desktop and Start menu shortcuts (Ctrl+Alt+O).

Full steps and a checklist: [INSTALLATION.md](INSTALLATION.md). Settings: [CONFIGURATION.md](CONFIGURATION.md). Problems: [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## Testing and verification
| Layer | What it shows | Latest result |
|---|---|---|
| Local automated tests (stand-ins for the model, microphone, desktop and browser) | Logic, safety rules and "must not" cases | 946 passed, 0 failed, 0 skipped; coverage 83% (2 December 2026, also on a fresh clone with a fresh environment) |
| End-to-end script (real model and internet, computer-generated voices, off screen) | The controller with real components | 69 of 69 checks (2 December 2026) |
| GitHub Actions `tests` workflow (Windows, Python 3.12, from `requirements.lock`) | The same test suite on a clean machine | Succeeded on the published commit |
| Voice and desktop use by a person | Real use | Reported by the owner, without recorded counts, before the latest voice changes |
| Spoken voice after the latest changes, a real-browser research step, another physical computer, independent security review | | **Not verified** |

The automated tests do not exercise the real microphone, speakers, desktop or optional integrations (GitHub with a real account, YouTube with a key). To run them locally: `powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Dev`, then `python -m pytest` in that environment ([TESTING.md](TESTING.md)). Exact counts and the history of runs: [docs/TEST_REPORT.md](docs/TEST_REPORT.md). What still needs a person: [docs/MANUAL_VERIFICATION.md](docs/MANUAL_VERIFICATION.md).

## Security and privacy
- No model output is executed. When the model picks an action, the pick is rebuilt as an ordinary command that needs the same checks and the same yes as if you had said it.
- Files are read and changed only inside folders you allow, judged by where a file really is, so a folder shortcut cannot lead outside. Key and password files are refused by name.
- Text from web pages and documents is treated as information. This lowers, but does not remove, the chance of it distorting an answer; no instruction found in it can start an action.
- History, memories and logs stay in `%LOCALAPPDATA%\IGRUS`, **not encrypted**. Conversation text is not logged.
- **Anyone close enough to the microphone can give commands and say "yes".** IGRUS does not recognise voices.

What is sent, what is stored and the remaining risks: [SECURITY.md](SECURITY.md).

## Project structure
About 13,400 lines of Python in `igrus/` and 6,300 in `tests/`; 167 files are published.
```text
igrus/
  app.py, controller.py   start-up and the central controller
  ai/                     Ollama client, intent, conversation, action schema
  core/                   tool registry, confirmations, planner, plan checks, chains
  voice/                  listening, speech recognition, Kokoro, playback, downloads
  files/                  folder permissions, documents, file changes, OCR
  memory/                 SQLite store and migrations
  assist/                 reminders, apps, sites, time parsing
  online/                 news, weather, search, prices, videos, articles
  system/                 desktop, browsers, monitoring, UI Automation scripts
  ui/                     orb, panel, cards, charts, diagnostics
tests/                    pytest suite and the end-to-end script (system_check.py)
tools/                    voice accuracy measurement script
docs/                     decisions, demo, test report, licensing, guides
.github/workflows/        GitHub Actions test workflow
```

## Known limitations
- The model is small. It can be wrong, and can misread a news story or a document.
- Voice accuracy has **not been measured**, and nobody but the owner has tried it. [How to measure it](docs/VOICE_TEST.md).
- Tested on one computer only; it has not been tried on another physical computer or without an NVIDIA card.
- Plans are fixed before they run: no step is chosen from what an earlier one found, and conditions ("if it rains") are refused. A plan is checked against your words only for weather, reminders, named projects and searches; for finding files, news, laptop readings, comparing, summarising, email, calls, downloads and purchases it only tells you when a request is not covered or cannot be done.
- In a plan, "tomorrow morning" and "at 6" are asked about. Outside a plan, a single reminder with a vague time still gets a default time, spoken aloud, and extra words stay in its text.
- Study material and documentation are not in news headlines or Wikipedia. In a plan they become a "research" step that reads a Google search in your browser, if you allow it; otherwise IGRUS says it found nothing.
- You cannot talk over it. Anyone within hearing can give commands and confirm them.
- Clicking works with controls Windows can press through accessibility. Old-style (WinForms) windows are not supported, clicking inside web pages is not verified, and it refuses when several controls share a name.
- The terminal block is a fixed list of programs and cannot cover everything.
- GitHub features have not been tried with a real account; YouTube video cards not with a real key.
- Share data comes from an unofficial source. Web answers can be wrong or out of date.

## Third-party components and licensing
**This repository currently has no LICENSE file, so reuse is not permitted.** The intended licence for IGRUS's own source code is GPL-3.0-or-later; it has not been chosen finally. Open questions (the FFmpeg build bundled with PyAV, NVIDIA's terms, and any college or employer claim) and the licence of every dependency and model are in [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md). This repository is source code only; no installer or bundle is provided or cleared for redistribution. Contributions cannot be accepted until a licence is chosen; after that, start with the [development guide](docs/DEVELOPMENT_GUIDE.md).

**Built with Llama.** The default language model is Meta's Llama 3.1 8B, which Ollama downloads separately. Llama is **not** part of this repository and is **not** covered by IGRUS's licence: it has its own [Llama 3.1 Community License](https://www.llama.com/llama3_1/license/) and use policy, which apply to you. Llama 3.1 is licensed under the Llama 3.1 Community License, Copyright © Meta Platforms, Inc. All Rights Reserved.

## Documentation
[Architecture](ARCHITECTURE.md) · [Installation](INSTALLATION.md) · [Configuration](CONFIGURATION.md) · [Security](SECURITY.md) · [Troubleshooting](TROUBLESHOOTING.md) · [Testing](TESTING.md) · [Changelog](CHANGELOG.md) · [Feature status](docs/FEATURE_STATUS.md) · [Design decisions](docs/decisions) · [Demo](docs/DEMO.md) · [Voice test](docs/VOICE_TEST.md) · [Test report](docs/TEST_REPORT.md) · [Release checklist](docs/RELEASE_CHECKLIST.md) · [Third-party licences](docs/THIRD_PARTY.md) · [Development guide](docs/DEVELOPMENT_GUIDE.md) · [Debugging guide](docs/DEBUGGING_GUIDE.md)

## Author
Abhayraj Anegundi · [github.com/Abhayraj0Anegundi/IGRUS](https://github.com/Abhayraj0Anegundi/IGRUS)
