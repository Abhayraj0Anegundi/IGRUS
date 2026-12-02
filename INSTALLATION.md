# Installation

Developed on one computer: Windows 11, Intel Core i9, 32 GB RAM, NVIDIA RTX 4060 Laptop (8 GB).
**Not installed on any other physical computer.** What was checked is listed at the end.

## What you need
| Need | How | Notes |
|---|---|---|
| Windows 11 | | |
| Python 3.12 | `winget install Python.Python.3.12` | The `py` launcher must find 3.12 |
| Git | `winget install Git.Git` | To download the project and for coding help |
| Ollama | `winget install Ollama.Ollama` | Runs the AI model on your computer |
| Model | `ollama pull llama3.1:8b` | About 4.9 GB |
| Disk space | | About 0.7 GB packages, 0.5 GB voice models, 3.8 GB more for the better ones |
| Memory | | 16 GB or more |
| NVIDIA card (optional) | Current driver | Driver 546.18 failed on the test laptop; 621.40 worked |

`gh` (GitHub CLI) is needed only for the GitHub features.

## Get the code
Clone the repository with Git, or download it as a ZIP from GitHub and unpack it:
```powershell
git clone https://github.com/Abhayraj0Anegundi/IGRUS.git
cd IGRUS
```

## Install
Open PowerShell in the project folder (in File Explorer, right-click the folder, **Open in Terminal**).

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```
This creates a private Python environment in `%LOCALAPPDATA%\IGRUS\venv`, installs the packages, and
**adds IGRUS shortcuts to your Desktop and Start menu** (Ctrl+Alt+O). `-ExecutionPolicy Bypass` applies to
that run only.

## Voice models (once)
```powershell
& "$env:LOCALAPPDATA\IGRUS\venv\Scripts\python.exe" -m igrus.voice.download          # basic, about 470 MB
& "$env:LOCALAPPDATA\IGRUS\venv\Scripts\python.exe" -m igrus.voice.download --best   # NVIDIA card, 3.8 GB more
```
| Model | Used for |
|---|---|
| faster-whisper `small.en` | Speech to text on the processor |
| Kokoro (`--best`) | The main voice; without it the Windows voice is used |
| faster-whisper `large-v3-turbo` and NVIDIA libraries (`--best`) | Faster, more accurate speech to text |

Models go to `D:\IGRUS\models` if that folder already exists, otherwise to `%LOCALAPPDATA%\IGRUS\models`.
`models_dir` in the settings overrides this.

**The basic download does not include Kokoro**: with it, replies are spoken by the Windows voice. `--best`
adds Kokoro together with the graphics-card recognition model and NVIDIA libraries. Kokoro itself runs on the
processor, but there is no option yet to download it alone.

**Without the voice models** you can still type. **Without an NVIDIA card** speech and the AI model run on
the processor, much more slowly.

## Check the voice by ear
Follow the five-minute check in [docs/VOICE_TEST.md](docs/VOICE_TEST.md#check-the-spoken-voice-5-minutes).
No automated test can hear the loudspeaker.

## First launch
**Observed on 2 December 2026**, starting from a fresh clone with a fresh environment and an empty data folder
(`run.ps1 -Background` equivalent), on the development computer only:
- IGRUS created its data folder with `igrus.db`, `settings.json`, `igrus.lock` and `logs\igrus.log`.
- Speech recognition took about 37 seconds to load the first time (`large-v3-turbo` on the graphics card).
- Starting a second copy did nothing: only one runs. Quitting closed every IGRUS process and logged no errors.
- Defaults written to `settings.json`: wake phrase off, microphone not muted, Kokoro voice `bm_george`, model
  `llama3.1:8b`, online lookups on, no home city and no project folder.

**From the code and the automated tests, not observed in that run:** `run.ps1` opens the orb and the panel;
`-Background` shows only the tray icon and a small card. If Ollama is not running, a card says "Local AI unavailable"
with a **Start Ollama** button, and the interface keeps working. Without the voice models you can still type.

## Microphone
In **Settings > Privacy & security > Microphone**, allow desktop apps. The wake phrase is off until you tick
it in the tray menu; while on, the microphone stays open. See [SECURITY.md](SECURITY.md).

## Checklist
- [ ] `py -3.12 --version` prints a version
- [ ] `ollama list` shows `llama3.1:8b`
- [ ] `setup.ps1` ends with "Setup complete"
- [ ] The voice download ends with "Voice models are ready"
- [ ] IGRUS opens, and **Status** in the panel shows the AI as working
- [ ] Typing "what time is it" gets an answer
- [ ] **Ctrl+Alt+I**, then speaking, produces your words
- [ ] `ollama ps` shows GPU (or CPU, if you have no NVIDIA card)
- [ ] `run.ps1 -Quit` closes it

No environment variables are required. `IGRUS_HOME` (data folder) and `IGRUS_YOUTUBE_API_KEY` are optional.
The scripts are run with `-ExecutionPolicy Bypass` for that run only; you do not need to change your policy.

## Without a graphics card
Ollama and speech recognition use the processor by themselves. Expect several times slower replies. Setting
`"compute": "cpu"` skips a failing graphics card.

## How far installation has been checked
| Level | Status |
|---|---|
| On the development computer | Verified |
| Fresh environment on the same computer (new folder, new packages, empty data) | Verified, see [docs/TEST_REPORT.md](docs/TEST_REPORT.md) |
| Fresh clone of the repository with a new environment built from the lock file (2 December 2026) | Verified: 946 tests passed, `pip check` clean, a real first launch and quit worked (same computer) |
| Another physical computer | **NOT VERIFIED** |
| Computer without an NVIDIA card | **NOT VERIFIED** |
| Without Ollama or the model already installed | **NOT VERIFIED** |

## Start and stop
```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1               # start
powershell -ExecutionPolicy Bypass -File .\run.ps1 -Background   # tray only
powershell -ExecutionPolicy Bypass -File .\run.ps1 -Quit         # stop
```
Only one copy runs. Settings are described in [CONFIGURATION.md](CONFIGURATION.md).

## Uninstall
1. Untick **Start with Windows** in the tray menu, then quit.
2. Delete the IGRUS shortcuts from the Desktop and Start menu.
3. Delete `%LOCALAPPDATA%\IGRUS` (settings, history, logs, backups) and the model folder.
4. Delete the project folder. Ollama and its models stay installed.
