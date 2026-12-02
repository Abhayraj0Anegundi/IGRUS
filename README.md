# IGRUS

**A voice assistant for Windows 11 that runs its language model, speech recognition and voice on your own computer, and can act on the laptop without ever letting the model run a command.**

Say "Rise, IGRUS", ask for something, and it answers aloud in a floating panel. It can open apps, move files, set reminders, read documents you allow, check the weather and plan a few steps ahead. It asks before anything that changes something, and shows you its plan before running it.

> **Status: early access (0.15).** Windows 11 only, developed and tried on one computer. Not production-ready. Written with Claude Code; no independent code or security review has taken place. See [verification status](#testing-and-verification-status).

![Conversation panel, notification cards and orb](docs/images/assistant.png)

*Made-up example data.*

## What makes it different
- **The model chooses; fixed code acts.** The language model only picks from fixed lists, its choice is checked, and ordinary Python does the work. No model output is ever executed, and there is no shell.
- **Nothing consequential happens without your yes.** Deleting, typing, clicking, power actions and Git pushes are described first. "Okay" never counts as yes, and an unanswered question expires after 60 seconds.
- **Plans match what you asked.** A plan is checked against your own words, shows every step as required or optional with exact reminder dates, asks instead of guessing a city, a time or an exam subject, and says plainly what it cannot do.
- **Local first.** Chat, speech in and out, memory, reminders and documents never leave the computer. Online features are listed, switchable and labelled.
- **Honest about what is tested.** The reports separate automated checks, scripted real-model checks and things only a person can judge, and list what is still unverified.

![A plan before it runs: required and optional steps, an exact reminder date, and what cannot be done](docs/images/plan-review.png)

*The plan review, rendered offscreen from the real interface widgets with made-up data.*

## What it does
- Talk or type, with spoken replies. Wake phrase, **Ctrl+Alt+I**, or click the orb.
- Chat and study help from a local model.
- Documents, only in folders you allow: find, summarise, question, compare, report duplicates.
- Files: create, move, copy, rename, delete (to the Recycle Bin) and edit plain text, each after your yes.
- Laptop: open apps and websites, browser tabs, media and window keys, typing, clicking a named button, screenshot, lock, shut down and restart.
- Reminders, timers, alarms, and memories you can view and delete.
- Several requests in one sentence, and plans you approve before they run.
- Coding help and Git, with a confirmation before every change.
- Online, when a request needs it: weather, news, web search, share prices, YouTube.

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
Listening and speaking run in their own processes, so a native crash in audio or model code cannot take the window down. The full diagram, and what does and does not pass through the tool registry, is in [ARCHITECTURE.md](ARCHITECTURE.md).

| Part | How it works here | Where |
|---|---|---|
| Voice input | A listening process detects speech with Silero and transcribes it with faster-whisper (`large-v3-turbo` on an NVIDIA card, `small.en` otherwise). The wake phrase is a short utterance read by the same recogniser (an optional strict mode checks it twice). | `igrus/voice/listen_worker.py` |
| Local model | Ollama on this computer, over loopback only. Replies stream and can be cancelled mid-flight. Tool choice is constrained to a JSON schema. A GPU failure retries once on the processor. | `igrus/ai/` |
| Voice output | Sentences go to a speaking process as soon as they exist. Kokoro synthesises the next while the last plays; a Windows voice takes over if Kokoro fails. | `igrus/voice/tts.py`, `playback.py` |
| Planning | The model fills in a form once from a fixed list of actions. Code checks it against your words, you approve it, then steps run one at a time through the normal path. | `igrus/core/planner.py`, `plan_draft.py`, `chains.py` |
| Tools and permissions | A registry validates arguments and enforces time limits for online, document and system tools. Folders must be allowed; changes are confirmed. | `igrus/core/`, `igrus/files/access.py` |
| Memory | SQLite with versioned migrations and secure delete: history, memories, reminders, permissions and an activity list. | `igrus/memory/`, `igrus/assist/` |
| Desktop control | Windows keys, typing and window calls, plus PowerShell scripts using UI Automation to click a named control only when exactly one matches. | `igrus/hands.py`, `igrus/system/` |
| Online and offline | News, weather, search, prices and articles are registered tools with time limits, and each can be switched off in settings. Everything else works without the internet. | `igrus/online/`, [SECURITY.md](SECURITY.md) |

Design decisions and the alternatives that were rejected: [docs/decisions](docs/decisions).

## Technology stack
| Part | Choice |
|---|---|
| Language and interface | Python 3.12, PySide6 (Qt) |
| Language model | Llama 3.1 8B through Ollama |
| Speech detection and recognition | Silero, faster-whisper |
| Speech output | Kokoro (ONNX), with the Windows voice as fallback |
| Storage | SQLite |
| Desktop control | Win32 calls, PowerShell and Windows UI Automation |
| Tests | pytest, with stand-ins for the model, microphone, desktop and browser |

## Offline and online
| Works offline | Needs the internet |
|---|---|
| Chat, wake phrase, speech recognition, spoken replies | Weather, news, articles, web search, research |
| Reminders, memories, documents, file changes | Share prices and charts, YouTube |
| Laptop control, local Git | Websites, GitHub, first-time downloads |

Online features run when a request needs them. One case is worth knowing: **if the local model judges a question to be about current facts, search words are sent without asking first.** Set `"online_search": false` to stop all lookups; plans respect it too. News, weather and price answers come with cards naming the source, but there is no separate "offline" badge on locally written replies.

## Install and run
Requirements: Windows 11, Python 3.12, Git, [Ollama](https://ollama.com) with `llama3.1:8b`, and 16 GB of RAM or more. An NVIDIA card with 8 GB is recommended; without one everything runs on the processor, much more slowly (not tried on such a computer). Developed on a Core i9 with 32 GB and an RTX 4060 Laptop.

In PowerShell:
```powershell
git clone https://github.com/Abhayraj0Anegundi/IGRUS.git
cd IGRUS
ollama pull llama3.1:8b
powershell -ExecutionPolicy Bypass -File .\setup.ps1
& "$env:LOCALAPPDATA\IGRUS\venv\Scripts\python.exe" -m igrus.voice.download --best
powershell -ExecutionPolicy Bypass -File .\run.ps1
```
`--best` (about 4 GB more) brings the Kokoro voice and graphics-card recognition; without it you get the Windows voice and the smaller recognition model. **The wake phrase is off by default**: tick **Wake word** in the tray menu to turn it on (the microphone then stays open); until then use Ctrl+Alt+I, the Talk button, or type. `setup.ps1` also adds Desktop and Start menu shortcuts (Ctrl+Alt+O). Full steps and a checklist: [INSTALLATION.md](INSTALLATION.md). Settings: [CONFIGURATION.md](CONFIGURATION.md).

Things to say: "How is my laptop?", "Set a timer for 5 minutes", "Open YouTube", "Search my documents for resume" (then choose a folder), "Create a file called groceries" (then "yes"), "Check the weather in Pune and then remind me at 7 pm to study", "Make a plan to start a coding project called Demo and remind me tomorrow at 6 pm to work on it". A 3 to 5 minute walkthrough: [docs/DEMO.md](docs/DEMO.md).

## Security and privacy
- No model output is executed. When the model picks an action, the pick is rebuilt as an ordinary command that needs the same checks and the same yes as if you had said it.
- Files are read and changed only inside folders you allow, judged by where a file really is, so a folder shortcut cannot lead outside. Key and password files are refused by name.
- Text from web pages and documents is treated as information. This lowers, but does not remove, the chance of it distorting an answer; no instruction found in it can start an action.
- History, memories and logs stay in `%LOCALAPPDATA%\IGRUS`, **not encrypted**. Conversation text is not logged.
- **Anyone close enough to the microphone can give commands and say "yes".** IGRUS does not recognise voices.

What is sent, what is stored and the remaining risks: [SECURITY.md](SECURITY.md).

## Testing and verification status
| Layer | What it shows | Latest result |
|---|---|---|
| Automated tests (stand-ins for the model, microphone, desktop and browser) | Logic, safety rules and "must not" cases | 946 passed, 0 failed, 0 skipped; coverage 83% |
| End-to-end script (real model and internet, computer-generated voices, off screen) | The controller with real components | 69 of 69 checks (final run, 2 December 2026) |
| Voice and desktop use by a person | Real use | Reported by the owner, without recorded counts, before the latest voice changes |
| Spoken voice after the latest changes, a real-browser research step, another PC, GitHub Actions, independent security review | | **Not verified** |

Run the tests with `powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Dev`, then `python -m pytest` in that environment ([TESTING.md](TESTING.md)). Exact counts, dates and the history of runs: [docs/TEST_REPORT.md](docs/TEST_REPORT.md). What still needs a person: [docs/MANUAL_VERIFICATION.md](docs/MANUAL_VERIFICATION.md).

## Known limitations
- The model is small. It can be wrong, and can misread a news story or a document.
- Voice accuracy has **not been measured**, and nobody but the owner has tried it. [How to measure it](docs/VOICE_TEST.md).
- Plans are fixed before they run: no step is chosen from what an earlier one found, and conditions ("if it rains") are refused. A plan is checked against your words only for weather, reminders, named projects and searches; for finding files, news, laptop readings, comparing, summarising, email, calls, downloads and purchases it only tells you when a request is not covered or cannot be done.
- In a plan, "tomorrow morning" and "at 6" are asked about. Outside a plan, a single reminder with a vague time still gets a default time, spoken aloud, and extra words stay in its text.
- Study material and documentation are not in news headlines or Wikipedia. In a plan they become a "research" step that reads a Google search in your browser, if you allow it; otherwise IGRUS says it found nothing.
- You cannot talk over it. Anyone within hearing can give commands and confirm them.
- Clicking works with controls Windows can press through accessibility. Old-style (WinForms) windows are not supported, clicking inside web pages is not verified, and it refuses when several controls share a name.
- The terminal block is a fixed list of programs and cannot cover everything.
- GitHub features have not been tried with a real account; YouTube video cards not with a real key.
- Share data comes from an unofficial source. Web answers can be wrong or out of date.

## Documentation
[Architecture](ARCHITECTURE.md) · [Security](SECURITY.md) · [Installation](INSTALLATION.md) · [Configuration](CONFIGURATION.md) · [Troubleshooting](TROUBLESHOOTING.md) · [Testing](TESTING.md) · [Changelog](CHANGELOG.md) · [Feature status](docs/FEATURE_STATUS.md) · [Design decisions](docs/decisions) · [Demo](docs/DEMO.md) · [Voice test](docs/VOICE_TEST.md) · [Release checklist](docs/RELEASE_CHECKLIST.md) · [Third-party licences](docs/THIRD_PARTY.md) · [Development guide](docs/DEVELOPMENT_GUIDE.md) · [Debugging guide](docs/DEBUGGING_GUIDE.md)

## Contributing
Contributions cannot be accepted until the owner has chosen a licence (below). After that, start with the [development guide](docs/DEVELOPMENT_GUIDE.md). The rules that matter most: a new phrase that triggers an action needs a test that it triggers **and** tests of similar sentences that must not; nothing the model writes is ever executed; tests use stand-ins and never touch the real desktop. Report problems without including personal data.

## Licence
**No licence has been applied yet, so reuse is not currently permitted.** The intended licence for IGRUS's own source code is GPL-3.0-or-later. It has not been chosen finally: the owner must decide after reading the open questions in [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md) (the FFmpeg build bundled with PyAV, NVIDIA's terms, and any college or employer claim). Dependencies and models keep their own licences, listed there. This repository is source code only; no installer or bundle is provided or cleared for redistribution.

## Built with Llama
The default language model is Meta's Llama 3.1 8B, which Ollama downloads separately. Llama is **not** part of this repository and is **not** covered by IGRUS's licence: it has its own [Llama 3.1 Community License](https://www.llama.com/llama3_1/license/) and use policy, which apply to you. Llama 3.1 is licensed under the Llama 3.1 Community License, Copyright © Meta Platforms, Inc. All Rights Reserved.

![The orb: standing by, listening, thinking, speaking, asking](docs/images/orb.png)
