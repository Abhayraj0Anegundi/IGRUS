# Architecture

This describes IGRUS as built, including where it is incomplete. Design decisions and the alternatives that were
rejected are in [docs/decisions](docs/decisions); what is verified is in [docs/TEST_REPORT.md](docs/TEST_REPORT.md).

## How a request flows

```mermaid
flowchart TD
    MIC([Microphone])
    TYPE([Typed text])
    KEY([Hotkey or orb click])

    subgraph listen [Listening process]
        VAD[Voice activity detection<br/>Silero]
        WAKE[Wake-word check<br/>short utterance read by faster-whisper]
        STT[Speech recognition<br/>faster-whisper]
        VAD -- waiting for the phrase --> WAKE
        VAD -- after activation --> STT
        WAKE -- greet, then listen --> STT
    end

    subgraph main [Main process]
        UI[PySide6 interface<br/>orb, panel, cards]
        CTRL[Controller<br/>answers to open questions first]
        RULES[Exact command patterns]
        LLM[Local model via Ollama<br/>picks from fixed lists, drafts plans, writes replies]
        PERM{{Permission layer<br/>allowed folders, yes/no confirmations}}
        REG[Tool registry<br/>input checks, time limits, activity log]
        DIRECT[Direct commands<br/>desktop, file changes, Git, memory, reminders]
    end

    MIC --> VAD
    KEY --> CTRL
    TYPE --> UI --> CTRL
    STT -- text --> CTRL
    CTRL --> RULES
    CTRL -- not an exact command --> LLM
    LLM -- checked choice --> RULES
    LLM -- checked choice --> REG
    RULES --> DIRECT
    RULES --> REG
    DIRECT --> PERM
    REG --> PERM

    PERM --> DESK[Desktop<br/>Win32 calls, PowerShell UI Automation]
    PERM --> FILES[Files and Git<br/>documents, changes, projects]
    REG --> ONLINE[Online<br/>news, weather, search, prices, videos]
    ONLINE <--> NET((Internet))

    DESK --> CTRL
    FILES --> CTRL
    ONLINE --> CTRL
    CTRL --> UI
    CTRL --> QUEUE[Speech queue]

    subgraph speak [Speaking process]
        TTS[Kokoro<br/>Windows voice as fallback]
    end
    QUEUE --> TTS --> SPK([Speaker])
```

How to read it:
- The permission layer is not one gate in front of everything. Folder access is checked where files are read,
  and confirmations where something would change. Online tools need no folder permission; they can be
  switched off in settings.
- Not every action goes through the tool registry. Online (except videos and research), file-search, workspace and
  system tools do. Desktop actions, file changes, Git, memory and reminders are direct commands.
- A choice made by the model is rebuilt as a normal command or a registered tool call, so the same checks and the
  same confirmation apply as if you had said it exactly.

## Processes
| Process | Why it is separate |
|---|---|
| Main (Qt) | Interface and decisions |
| Listening | A crash in native audio or recognition code cannot take the window down; it is restarted a limited number of times |
| Speaking | Same; if Kokoro fails, a Windows voice process replaces it |
| Ollama | Installed and run separately; reached only on this computer |

The main process talks to the other two over pipes, one JSON or base64 line per message.

## How the parts work

### Voice activation and speech recognition (`igrus/voice/listen_worker.py`, `listener.py`)
The listening process opens the microphone only while listening, or continuously if the wake phrase is switched on.
Silero (loaded through faster-whisper) decides which blocks are speech. An endpointer ends a turn after a pause
(longer after a single short word, since a sentence is probably coming). Requests are transcribed by faster-whisper:
`large-v3-turbo` on an NVIDIA card when downloaded, otherwise `small.en` on the processor, which is also the
fallback if the card fails.

The wake phrase is detected by transcription, not by a keyword model: a short utterance (under three seconds) is
read by the same recogniser, told to expect "Rise, IGRUS". In the optional `strict` mode a second pass without the
hint must also hear the name; the default is one pass. This was chosen because a keyword model recognised the
owner's phrase 0 times in 10 ([decision 3](docs/decisions/0003-speech.md)). The cost is some processor use whenever
something short is said nearby while the wake phrase is on. Audio is held in memory and never saved.

### Local language model (`igrus/ai/`)
`ollama.py` is a small client on the standard library, refusing any address that is not loopback. Replies stream
token by token; a `CancelToken` closes the socket handle so Stop works even while the server is silent. Tool choice
and plan drafting ask for JSON constrained to a schema. Context size, reply length and keep-alive come from settings.
If the GPU fails, the request is retried once on the processor and the session continues in that mode. The system
prompt (`conversation.py`) tells the model what it cannot do, because earlier versions let it claim actions it had
not taken; a guard in the controller also corrects any reply that claims one.

### Speech output (`igrus/voice/tts.py`, `playback.py`, `kokoro_worker.py`)
A `SentenceBuffer` cuts the streaming reply into whole sentences, so speaking starts before the reply ends. A single
dispatcher thread owns the queue and feeds a worker process. In the Kokoro worker one thread synthesises the next
sentence while another plays the current one on a single open audio stream, which removes the gaps between sentences.
If the worker fails to start or stops answering, the engine switches to a Windows voice process
(`speech_worker.ps1`) and tells the user; after three failures speech is paused and text replies carry on. Status
names the voice actually in use.

### Request routing (`igrus/controller.py`)
The controller tries, in order: an answer to a question still open; quit, mute and similar commands; plans; several
requests in one sentence; exact desktop and file commands; Git and project commands; reminders, memories and opening
things; documents, system readings and follow-ups; research and market questions; an action said in other words (the
model picks from a fixed list, and the pick is rebuilt as an ordinary command); finally the model chooses a tool or
simply chats. Exact patterns come first on purpose: they are predictable and testable, and the model is the fallback.
The controller is large (about 1,700 lines); splitting it further is future work.

### Planning and task execution (`igrus/core/planner.py`, `plan_draft.py`, `chains.py`)
1. The model fills in a form once: actions from a fixed list. Code turns each into an ordinary command and drops
   anything doubtful.
2. **Code checks the plan against your own words.** Weather, a reminder at an exact time you gave, a project you named
   and a search you asked for are built from what you said, and added back if the model left them out. Anything the
   model adds on its own is only an optional suggestion, and reminders it makes up are dropped. If something essential
   is missing (no city, no exact time, no project name, no exam subject) or you contradicted yourself, IGRUS asks
   instead of guessing. A negation applies only to the action it directly modifies ("don't set a reminder"), not to
   "don't forget to remind me". Requests it recognises but does not build into steps (finding files, news, laptop
   readings, comparing, summarising, email, calls, downloads, purchases) are named in the review as missing or
   impossible; nothing else is checked. Plan steps that need the internet are refused, and reported as not done, when
   `online_search` or `online_news` is off.
3. You see every step, numbered, marked required or optional, with the exact date of each reminder. "Start" runs the
   required steps; "start all" adds the optional ones; "remove step 2" shows the changed plan again and needs a fresh
   "start"; anything else cancels it.
4. Steps run one at a time through the normal path, so permissions and confirmations apply unchanged.
5. Each step ends as done, nothing found, or stopped. A refusal, denial or failed action stops the task. A lookup that
   finds nothing is noted; one that errors is tried once more first. The closing summary is skipped if every lookup
   came up empty.

Searches are routed by what is wanted: news questions use headlines and Wikipedia; study material and documentation
skip headlines and, in a plan, become a "research" step that reads a Google search in your browser, shown as such
before you approve. With `research_in_browser` off they use Wikipedia only and say so.

There is no replanning loop: results are not fed back to the planner, so text from the web cannot add or change steps.
That limits what a plan can do (no step can depend on what an earlier one found) and is why prompt injection cannot
reach it.

### Tool registry and permissions (`igrus/core/tools.py`, `confirm.py`, `igrus/files/access.py`)
A `Tool` declares its name, argument types, permission class and time limit. The registry checks the arguments, runs
the tool on a thread, enforces the limit, logs the outcome to the activity list and never raises. Online, file-search,
workspace and system tools are registered; desktop actions, file changes, Git, memory and reminders are direct
commands that follow the same rules by hand (see above).

Permissions are enforced where the thing happens. Folders are allowed once or always (stored, revocable) and judged by
the real location of a file, so a junction or `..` cannot lead outside; key and password files are refused by name.
Confirmations share one definition (`confirm.py`): "yes" or "confirm" counts, "okay" never does, destructive actions
need a clear yes, and a question is answered by the very next request or dropped, expiring after 60 seconds. This is
what stops a late "yes" approving something you had moved on from.

### Memory and local storage (`igrus/memory/`, `igrus/assist/store.py`, `igrus/config.py`)
One SQLite file in `%LOCALAPPDATA%\IGRUS` holds messages, memories, reminders, permissions and an activity list. It
runs in WAL mode with secure delete, and `schema.py` upgrades it in numbered steps and refuses a database written by a
newer version. Settings are a JSON file that is validated on load. History saving can be switched off; dictated words,
file-edit words and common secret formats are kept out of it, and logs never contain conversation text
([SECURITY.md](SECURITY.md)). Nothing is encrypted; the reasoning is in SECURITY.md. Old versions of edited files are
copied to a backups folder first.

### Desktop interaction (`igrus/hands.py`, `igrus/system/`)
Exact command patterns map to fixed actions: media keys, typing through `SendInput`, closing a window by posting the
same message as its X button, moving a file to the Recycle Bin, and `shutdown.exe` with fixed arguments. Clicking a
named control uses a PowerShell UI Automation script and only proceeds when exactly one control matches; the card
shows the control's real name and the click is refused if the window or its title changed. Typing and Enter are never
sent to a fixed list of terminals, and editors with a built-in terminal accept typing but never Enter or paste. The
list cannot cover every program; this is stated as a limit.

### Online integrations and offline behaviour (`igrus/online/`)
News comes from five publishers' feeds, weather from Open-Meteo, headline search from Google News and Wikipedia,
prices from an unofficial Yahoo Finance endpoint, and articles only from the same publishers. Each of these is a
registered tool with a time limit, and each can be switched off. YouTube and "research" open the user's own browser.
Everything else (chat, speech, memory, reminders, documents, file changes, local Git) works with no network, which is
why the first-time model downloads are the only step that needs one. What is sent where is listed in
[SECURITY.md](SECURITY.md).

## Reliability techniques
- Only the Qt thread touches widgets. Slow work runs on daemon threads or the job runner and reports back through
  signals; a stopped or newer request drops the older result by request number.
- External calls have time limits. Work already handed to Git or Windows cannot be taken back, and this is stated.
- A multi-step task stops on a refusal or a failed action, and says which steps were skipped.
- Only one copy of IGRUS runs; opening it again brings the orb forward.
- Tests are written both ways: that a phrase triggers an action, and that similar sentences must not.

## Modules
| Path | Responsibility |
|---|---|
| `igrus/app.py` | Entry point, single instance, wiring |
| `igrus/controller*.py` | Routing a request, state, results, menu, health |
| `igrus/core/` | Tool registry, background jobs, confirmations, plans and multi-step tasks |
| `igrus/hands.py`, `everyday.py` | Actions on the laptop and files |
| `igrus/system/` | Windows calls, tabs, clicking, readings |
| `igrus/skills.py`, `files/`, `dev/` | Documents, file changes, projects and Git |
| `igrus/assist/` | Reminders, memory, opening, the personal database |
| `igrus/ai/` | Model client, instructions, tool choice |
| `igrus/online/` | News, weather, search, prices, YouTube, research |
| `igrus/voice/` | Listening and speaking processes, model download |
| `igrus/ui/` | Orb, panel, cards, windows |

## Design decisions
| # | Decision | Why, in one line |
|---|---|---|
| [1](docs/decisions/0001-python-and-pyside6.md) | Python and PySide6 | The speech and model libraries are Python; Qt gives frameless, translucent native windows without a browser engine (Electron, WPF and Tauri were rejected) |
| [2](docs/decisions/0002-ollama-and-llama31.md) | Ollama with Llama 3.1 8B | Private and offline, a separate process, simple local HTTP with streaming and JSON-schema output, fits 8 GB of graphics memory |
| [3](docs/decisions/0003-speech.md) | faster-whisper, Silero, Kokoro | Measured: 0.33 s recognition on the GPU against 1.45 s; the keyword wake model failed |
| [4](docs/decisions/0004-sqlite.md) | One SQLite file | Built into Python, transactional, no service, easy to delete; not encrypted |
| [5](docs/decisions/0005-registered-tools.md) | Registered tools, not model commands | Model output is unreliable and can be steered by text it reads; a small registry is easy to explain and test |
| [6](docs/decisions/0006-offline-first.md) | Offline first, online by request | Privacy and reliability; each online source can be switched off |

## Known gaps
- The controller is large and mixes routing with some behaviour.
- The tool registry covers only part of the actions (see above).
- Plans cannot depend on earlier results and are checked against your words only for some request types.
- Voice accuracy is unmeasured and the system is tried on one computer.
