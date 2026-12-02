# Configuration

Settings file: `%LOCALAPPDATA%\IGRUS\settings.json` (created on first start).
Quit IGRUS, edit it, start again. A broken file is left untouched and defaults are used.

| Setting | Default | Meaning |
|---|---|---|
| `model` | `llama3.1:8b` | Local model. Also in the tray menu under **Model** |
| `ollama_url` | `http://127.0.0.1:11434` | Must be on this computer; other addresses are refused |
| `compute` | `auto` | `auto` tries the GPU and falls back to CPU. `cpu` skips the GPU |
| `context_tokens` | `4096` | How much conversation the model sees. Larger uses more memory |
| `max_reply_tokens` | `512` | Longest reply |
| `temperature` | `0.6` | Lower is more predictable |
| `keep_alive` | `10m` | How long the model stays loaded after use |
| `voice_enabled` | `true` | Spoken replies. Also in the tray menu |
| `voice_engine` | `kokoro` | `kokoro` (most natural) or `windows`; the Windows voice is used if Kokoro is missing or fails |
| `kokoro_voice` | `bm_george` | Also `bm_lewis`, `am_michael`, `bf_emma`, `af_heart` |
| `speech_recognition` | `auto` | `auto` uses the graphics card model if downloaded; `cpu` the small one |
| `voice_name` | `""` | Windows voice only, for example `Microsoft Zira Desktop` |
| `voice_rate` | `4` | -10 (slow) to 10 (fast) |
| `wake_word_enabled` | `false` | Also in the tray menu. Keeps the microphone open |
| `mic_muted` | `false` | Also in the tray menu |
| `microphone_name` | `""` | Part of a device name, for example `Microphone Array`; empty is the Windows default |
| `models_dir` | `""` | Voice model folder; empty chooses automatically |
| `hotkey` | `ctrl+alt+i` | Modifiers `ctrl`, `alt`, `shift`, `win` plus a letter, digit or `space` |
| `save_history` | `true` | Keep conversation history on disk |
| `system_warnings` | `true` | Warn when disk, memory or battery run low |
| `research_in_browser` | `true` | After you say yes to a search, or "research ...", read Google's results in your browser, and make plan steps for study material "research" steps; `false` uses Google News and Wikipedia (Wikipedia only for study material) |
| `ask_before_opening` | `false` | Ask before opening an app or folder you named |
| `project_folder` | `""` | Project for coding help; set by "Choose my project" |
| `quiet_start`, `quiet_end` | `""` | Quiet hours, for example `22:00` and `07:00` |
| `wake_sensitivity` | `normal` | `strict` checks twice: fewer false wake-ups, but wakes less often |
| `online_news` | `true` | Fetch publishers' news feeds when you ask for news |
| `online_search` | `true` | Weather, lookups of current facts, and offering to search. A plan's search, research and weather steps obey it too |
| `smart_intent` | `true` | The local model chooses the tool; `false` uses keyword rules only |
| `home_city` | `\"\"` | City for \"what's the weather?\" |
| `conversation_mode` | `true` | Listen again after answering a spoken request |
| `pause_seconds` | `3.0` | Silence that ends your turn (0.8 to 8) |
| `max_speech_seconds` | `90` | Longest single turn |
| `online_market` | `true` | Fetch prices and charts when you ask about a stock |
| `market_chart` | `tradingview` | `tradingview` opens your browser; `igrus` shows the floating chart |
| `health_interval_seconds` | `20` | How often the AI runtime is checked |

## Choosing a model
`ollama list` shows what you have. A smaller model (for example `phi3`) uses less memory and answers
somewhat faster but less capably.

## List the installed voices
```powershell
Add-Type -AssemblyName System.Speech
(New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices().VoiceInfo.Name
```

## Wake word
Tick **Wake word** in the tray menu, then say "Rise, IGRUS" as a phrase on its own and pause.
IGRUS notices short utterances and reads them with speech-to-text, so expect about 2 seconds before it
answers, and some processor use whenever something short is said nearby.

- It ignores anything longer than 3 seconds, so do not run your request straight on: wait for the greeting.
- Test your own voice: `python -m igrus.voice.calibrate` records samples; `--delete` removes them.
- Bluetooth earbuds usually pick up speech worse than the laptop's microphone array.

## Online features and API keys
Weather, news, search, prices and YouTube use the internet; see [SECURITY.md](SECURITY.md). None needs a key. Feeds are listed in `igrus/online/news.py`;
only stories from the last 48 hours are used.

## GitHub
Sign in once in a terminal: `gh auth login`. Remove access with `gh auth logout`.

## YouTube video cards (optional)
Create a free key for the YouTube Data API v3 in the Google Cloud console, then run
`setx IGRUS_YOUTUBE_API_KEY "your-key"` and restart IGRUS. Never put the key in a file in the project.

## Data location
Set the environment variable `IGRUS_HOME` to keep settings, history and logs somewhere else.
