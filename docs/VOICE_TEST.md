# Testing the voice with a real person

Computer-generated voices cannot show how well IGRUS hears **you**. The owner reports a voice test passed
([record](MANUAL_VERIFICATION.md)), but no counts were saved, so **accuracy is still unmeasured**. Run this to
measure it. Allow about 45 minutes.

## Check the spoken voice (5 minutes)
Needed after any change to the voice code. Turn the speaker up and listen.

| # | Do | Pass if you hear or see |
|---|---|---|
| 1 | Run `run.ps1 -Quit`, then `run.ps1`. Wait ten seconds | Status > Text-to-speech says **Kokoro voice ready** |
| 2 | Press **Ctrl+Alt+I** | "At your service, master." in a British male voice (`bm_george`), first word not clipped |
| 3 | Type "Explain what a black hole is." | Several sentences, no repeats, no long gaps, the last word complete |
| 4 | While it speaks, press **Stop** | Speech stops within about a second |
| 5 | Ask something else | It speaks again in the same voice |
| 6 | Change the Windows output device (for example plug in a headset), wait two minutes, ask again | Sound from the new device |
| 7 | Quit. Set `"voice_engine": "windows"` in settings.json and start | A Windows voice; Status says **Windows voice** |
| 8 | Set it back to `"kokoro"`, restart, then quit | Kokoro again; after quitting, no IGRUS `python.exe` remains in Task Manager |

Write down the date, the commit, the output device and which steps passed in
[MANUAL_VERIFICATION.md](MANUAL_VERIFICATION.md). The fallback voice is your Windows default (or `voice_name`),
so it may not be British or male.

## Measure recognition (about 45 minutes)
1. Start IGRUS and tick **Wake word** in the tray menu.
2. In PowerShell, in the project folder:
```powershell
& "$env:LOCALAPPDATA\IGRUS\venv\Scripts\python.exe" tools\voice_check.py
```
3. Do what it says, then type the letter it asks for. `s` skips.

It covers 20 wake tries and 20 requests in quiet, 10 of each with a fan or television, different speeds and
wording, whether it stops and resumes listening, 10 minutes of false-wake watching, and your ratings.

## What is recorded
Test numbers and results only, in `%LOCALAPPDATA%\IGRUS\voice-tests\`. No audio and no words. It reads wake
counts and timings from the log, which holds no words. IGRUS itself still saves your test requests in its
conversation history; use **Delete conversation history** afterwards if you wish. The test adds one reminder
and one memory and asks you to remove them.

## Suggested pass marks (a choice, not a standard)
| Measure | Good enough for early access |
|---|---|
| Wake, quiet | 18 of 20 or more |
| Wake, with noise | 7 of 10 or more |
| Requests, quiet | 17 of 20 or more |
| False wake-ups | 1 or none in 10 minutes |
| "Okay" deleting anything | Never |

Publish the numbers you get, whatever they are, with the room and microphone.
