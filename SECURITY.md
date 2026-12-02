# Security and privacy

IGRUS acts on your computer when asked. Read this before using it. It has had no independent security review.

## At a glance
**Designed to prevent:** the model running commands it writes; file access outside folders you allow; a late or
casual "yes" approving something you had moved on from; destructive actions without a clear yes; secrets and dictated
words being saved to history or logs.

**Does not protect against:** someone within hearing of the microphone (IGRUS does not recognise voices); another
program running as you; anyone with access to your unencrypted disk; a small model giving a wrong answer; web or
document text distorting an answer (it cannot start an action, but it can mislead).

## Who can give commands
**Anyone close enough to the microphone**, including a recording or a video, can ask for things and answer
"yes". IGRUS does not recognise voices. Mute the microphone, or leave the wake phrase off, when that matters.
After a spoken request it listens again, so sound from a speaker could answer a pending question.
Confirmation cards can always be answered with the mouse, and **Voice replies** or the microphone can be
turned off from the tray menu.

## Microphone
- Open only while listening, or continuously if you switch the wake phrase on (off by default). The status
  line, tray tooltip and Windows' own indicator show it. **Mute microphone** closes it.
- Audio is processed on this computer, held in memory, and not saved. The optional recording tool
  (`igrus.voice.calibrate`) saves samples only after you press Start.

## Confirmations
- Typing, Enter, clicking, closing, file changes, power actions and Git changes are described first.
- A question is answered by your **next** request or dropped, and expires after 60 seconds. A button on its
  card works until the question is replaced.
- "Okay" and "sure" never confirm. Deleting files, deleting several reminders, Enter, shutting down,
  restarting, sleep, Git push, creating a repository or pull request, and clicking a control named like
  Delete, Send, Pay or Submit need "yes" or "confirm".
- One reminder or one memory is removed at once when you name it.
- Some things act at once: opening apps, websites and folders (set `ask_before_opening` to be asked), media,
  scrolling, zoom, copy, screenshot, minimise and lock.
- A multi-step task stops at the first step that is refused, denied or not agreed to, or at a failed action,
  and says which steps were skipped. In a plan you approved, a step that only **looks something up** (search,
  weather, news, system readings, finding a file) may find nothing without stopping the rest; it is reported as
  not done. Typed or spoken "this, then that" requests still stop at any failure. Judging a step relies partly on
  how replies are worded, so a new kind of failure could be missed.

## Plans
A plan is a short list of steps IGRUS proposes and runs only after you approve it.
- It shows every step, numbered, marked **required** (you asked for it) or **optional** (the model's suggestion),
  with the exact date and time of each reminder, before anything runs. "Start" runs the required steps only.
  Removing a step shows the plan again and needs a new "start"; any other reply cancels it.
- Steps come from a fixed list of actions. Each runs through the normal path, so every permission and confirmation
  still applies. Results are never fed back to the planner, so text from a web page or document cannot add or
  change a step.
- Reminders in a plan are set only at exact times you said. "Tomorrow morning", "tonight" and "at 6" are asked
  about, not filled in, and the model's own suggestions never include reminders. A single reminder outside a plan
  still gets a default time, spoken aloud.
- Requests IGRUS recognises but cannot turn into steps (such as email) are named in the review as not covered; they
  are never run.
- A "research" step sends your search words to Google through your own browser, with its cookies and account. It is
  labelled that way in the plan.
- Plan steps that need the internet are refused, and reported as not done, when `online_search` or `online_news`
  is off.

## Files
- Read and changed only inside folders you allow (once, or always until revoked), judged by where a file
  really is, so a folder shortcut cannot lead outside.
- Moving, copying and creating never overwrite. Delete goes to the Recycle Bin.
- Only plain text types can be edited, never anything Windows runs. The old version is first copied to
  `%LOCALAPPDATA%\IGRUS\backups`.
- Files that look like keys or passwords **by name** are refused. Their contents are not inspected.

## Desktop control
- Nothing is typed or clicked in the terminal and system programs on a fixed list. This cannot cover every
  program that runs commands. Editors with a built-in terminal accept typing but never Enter or paste;
  IGRUS cannot tell which panel is active.
- A click is made only when one control matches. It is shown by its real name, and pressed only if the same
  control is still in the same window with the same title.
- Programs are asked to close, never forced.
- **Typing is not limited to documents.** If the Windows Start menu, a File Explorer address bar or a similar
  box has focus, typing there and then pressing Enter can start a program. Both steps are shown and need your
  yes, so read the window named in the question.

## The AI model
- It never runs commands it writes. It chooses from fixed lists, and names it returns are checked against
  what you said.
- Text from web pages and documents is marked as information. This lowers, but does not remove, the chance
  that it distorts an answer. The paths that answer from such text cannot run actions.
- It can be wrong, and may claim something it cannot do. Known phrasings get a correction.

## Git
- Hooks are disabled; nothing is forced. IGRUS refuses a repository whose own `.git/config` names programs to
  run (filters, SSH command, credential helper and similar, including per-repository Git LFS).
- Your global Git settings are trusted. GitHub sign-in stays inside `gh`.

## What is sent over the internet
| When | Sent | To |
|---|---|---|
| You ask for news or an article | Your IP address; not your words | BBC, NPR, The Guardian, The Hindu, Ars Technica |
| Weather | The city name | Open-Meteo |
| A question about current facts, or "search ..." | Search words | Google News and Wikipedia |
| You say yes to "search the web?", or "research ..." | The question, **in your own browser, with its cookies and account** | Google |
| Share prices | Company name or symbol | Yahoo Finance; TradingView if the chart opens there |
| YouTube | Search words, and your API key if you set one (optional) | YouTube, and Google's YouTube Data API only if you set a key |
| GitHub commands | What `gh` and `git` send | GitHub |
| Voice model download | Download requests | GitHub, Hugging Face, Python package index |

The local model decides whether a plain question is about current facts, and in that case search words are
sent **without asking**. Turn all lookups off with `"online_search": false` (a plan then refuses its lookup steps
and says so); news with `"online_news": false`;
prices with `"online_market": false`. When the model simply does not know something, it now only offers to
search. The AI address must be this computer. Cloud models in Ollama are hidden; to switch off Ollama's own
cloud features set `OLLAMA_NO_CLOUD=1`.

## What is stored
All in `%LOCALAPPDATA%\IGRUS` on this computer, **not encrypted**.

| Item | Contents | Removed by "Delete conversation history" |
|---|---|---|
| `igrus.db`: conversation | What you and IGRUS said | Yes |
| `igrus.db`: activity list | Time and kind of action, with names | Words are removed; time and kind stay |
| `igrus.db`: memories, reminders, permissions | What you asked to keep | **No**: delete them in Memory and reminders |
| `backups` | Old versions of files you edited | **No**: delete the folder yourself |
| `logs` | Technical events; not your conversation on purpose | **No** |
| `settings.json` | Settings, including home city and project folder | **No** |

- Words you dictate ("type ...", "can you just type ...", "in notepad type ...", "dictate ...") and the words
  of file edits are not written to the conversation history or activity list, and any request that ends up
  typing is not saved. **This cannot be complete**: IGRUS cannot know that "write ...", "put ... in the box"
  or "my message is ..." contain something private, and saves them like any sentence. For anything
  sensitive, set `"save_history": false`, or type it yourself. Words are shown on screen while in use.
- Sensitive items that **are** stored: what you said, memories, reminder texts, folder and project paths,
  home city, tab and app names in the activity list, and old copies of edited files in `backups`.
- Common password and token formats are blanked before saving. This is best effort. Do not give IGRUS
  passwords.
- Deleted database content is overwritten (SQLite `secure_delete`), but copies made outside IGRUS (Windows
  backups, disk recovery) cannot be erased by it.
- `"save_history": false` stops saving the conversation.

## Why the database is not encrypted
A key kept where IGRUS can read it without asking (a file, or Windows' own per-user protection) can also be
read by any program running as you, so it would not stop the likely threat. A password asked at every start
would, but forgetting it would lose your data and reminders could not fire until you typed it. IGRUS therefore
relies on your Windows account and **disk encryption (BitLocker or Device Encryption)**, which protects a lost
or stolen laptop. Check that it is on: **Settings > Privacy & security > Device encryption**.

## Downloaded models
Voice models are fetched at fixed versions and compared with `igrus/voice/checksums.json`:
- Speech recognition files: checksums matching the publisher's own listing.
- Kokoro voice files: the publisher lists none, so they are compared with the copy tested here. That detects a
  change, but cannot prove the original was genuine.
- The language model is downloaded by Ollama and is not checked by IGRUS.
- NVIDIA and Python packages are fixed to tested versions but not pinned by hash.

Check what you have at any time: `python -m igrus.voice.download --verify` (it cannot run at every start without
slowing it down, so it does not).

## Programs IGRUS starts
Its own voice processes (Python), short PowerShell scripts for speech, reading tabs and pages, clicking and
text recognition (execution-policy bypass for that script only), `git`, `gh`, `shutdown.exe`, and
`ollama serve` only when you press **Start Ollama**. Autostart is off unless you enable it.

## Reporting a problem
Open an issue without including personal data.
