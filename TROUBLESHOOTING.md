# Troubleshooting

Start with **Status** in the panel (or tray menu, **Diagnostics**).
Logs: `%LOCALAPPDATA%\IGRUS\logs\igrus.log`.

## Replies are very slow (GPU failed)
You see "Running on the processor". This happened on this laptop with NVIDIA driver 546.18
(`CUDA error: device kernel image is invalid`) and was fixed by updating to 621.40.
Quit and restart IGRUS after fixing the GPU, because it stays in CPU mode until restarted.

1. Install the current driver from the NVIDIA app / GeForce Experience, nvidia.com, or your laptop maker's support site.
2. Restart Windows.
3. Test: `ollama run llama3.1:8b "Say hello"` then `ollama ps`. The PROCESSOR column should say GPU.

While on the processor: **keep the charger plugged in** (battery speed was 3–6 times slower). Setting
`"compute": "cpu"` in settings.json skips the roughly 20-second failed GPU attempt. Set it back to
`auto` after updating.

## "Local AI unavailable"
Press **Start Ollama** on the card, or open the Ollama app. IGRUS notices when it returns.
If the model is missing: `ollama pull llama3.1:8b`, or pick another under **Model**.

## It does not hear me
- Speak after the orb turns **green**, not during the greeting.
- Check **Diagnostics > Microphone** to see which device is in use, and that it is not muted.
- Windows **Settings > System > Sound > Input**: choose the right microphone and watch the level.
- Windows **Settings > Privacy & security > Microphone**: allow desktop apps.
- Set `microphone_name` to `Microphone Array` to avoid a Bluetooth headset microphone.

## The wake word is unreliable
Say it as its own phrase and pause. The log shows each check as `Wake check: matched` or `no match`
(never the words). See [CONFIGURATION.md](CONFIGURATION.md#wake-word). Ctrl+Alt+I always works.

## The C: drive fills up while IGRUS is used
The language model takes several GB of memory; when memory runs short Windows enlarges its page file on
C:. Unload the model with `ollama stop llama3.1:8b`, or set `"keep_alive": "2m"` in settings.json so it is
released sooner. Restarting Windows also shrinks the page file. Keep at least 15 GB free on C:.

## No sound
- Check **Voice replies** is ticked and Windows output goes to the right device.
- After three failures speech pauses. Open **Diagnostics** and press **Check again**.

## Ctrl+Alt+I does nothing
Another program may own it. A card says so. Change `hotkey` in settings.json and restart.
Windows may also block hotkeys while an administrator program has focus.

## Cannot see IGRUS
Look for the tray icon (it may be under the `^` arrow). Click it to bring back the orb and panel.

## It will not start
Run it with a console to see the error:
```powershell
& "$env:LOCALAPPDATA\IGRUS\venv\Scripts\python.exe" -m igrus
```
If the environment is missing or damaged, delete `%LOCALAPPDATA%\IGRUS\venv` and run `setup.ps1` again.

## "History unavailable"
Quit IGRUS, rename `%LOCALAPPDATA%\IGRUS\igrus.db` (this keeps a copy), and start again.

## News does not work
Check the internet connection and **Diagnostics > Online news**. Phrase it with "news",
"headlines" or "what is happening in the world".

## A stock chart is wrong or missing
The chart title shows which listing was chosen. Say the exchange or full company name.
The data source is unofficial and can refuse requests or change; the error says what happened.

## It will not click
It clicks only when exactly one control matches. Say a fuller name. If the window title changed since the
question (a counter, a new page), ask again. Old-style program windows are not supported.

## It will not use Git on a folder
The message names a setting in that folder's `.git/config` that would run a program. Remove it, or use Git
yourself.

## It asked me to say "yes"
"Okay" and "sure" do not confirm anything.
