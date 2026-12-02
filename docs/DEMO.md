# Demonstration (3 to 5 minutes)

Three workflows: information, documents, and a plan you approve. **Not yet recorded.**

## What has been tested
On 1–2 December 2026 these sentences were **typed** into the real controller, with the real model and real
internet, no window and no speaker. They have **not** been rehearsed live or by voice.

| Workflow | Result in the final 3 rounds |
|---|---|
| 1. Headlines with source cards, then a general question | 3 of 3 |
| 2. Summary, follow-up and comparison of the sample files | 3 of 3 correct facts |
| 3. Plan: weather and a reminder | 3 of 3 completed, including after the faithfulness changes (it failed 3 of 3 originally) |

The model's wording differs each time. Rehearse the whole script by voice before recording.

## Prepare
1. Use a clean profile, so no personal history, memories or permissions appear. In PowerShell, in the project
   folder:
```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1 -Quit
Copy-Item -Recurse .\docs\demo-files C:\igrus-demo-files
$env:IGRUS_HOME = "C:\igrus-demo-profile"
powershell -ExecutionPolicy Bypass -File .\run.ps1
```
   The sample files are made up. If your voice models are not in `D:\IGRUS\models`, set `models_dir` in
   `C:\igrus-demo-profile\settings.json`, or the demo profile will not find them.
2. Tick **Wake word** in the tray menu.
3. Workflow 3 sets a real reminder in the demo profile only. If you use the optional project plan, it creates a folder
   in your real Documents folder and never overwrites.
4. Hide private things: close other windows, turn on Do not disturb. The folder permission card and the folder
   picker **show your Windows user name and folders**. Use a separate Windows account, or crop them.
5. Close cards left from one workflow before the next.

Afterwards: quit, run `Remove-Item Env:IGRUS_HOME`, and delete the two demo folders and the demo project.

## Script
### 1. Information assistant (about 1 minute)
| Say or do | Show | Point to make |
|---|---|---|
| "Rise, IGRUS." Wait for the reply | Orb and greeting | Wake word and speech run on the laptop |
| "What is going on in the world right now?" | Story cards, each naming a publisher | This came from the internet, and says from where |
| Close the cards. "Explain what a black hole is." | A reply with no source card | This came from the local model |

Say it plainly: there is no "offline" badge; the difference you see is the source cards. Check any claim in a
news summary against its card.

### 2. Document assistant (about 1.5 minutes)
| Say or do | Show |
|---|---|
| "Find my latest project report and explain the most important problems." | IGRUS asks permission first |
| Click **Other folder** and choose `C:\igrus-demo-files` | Sensor drift, Wi-Fi, battery; a source card |
| "When is the final demonstration, according to the document?" | 14 December 2026 |
| "Compare my two weather station reports." Choose the same folder again | Permission asked again; board and cost differences |

Do not say "yes" or "allow once" here: that allows your real Documents folder. Use the card.

### 3. Multi-step assistant (about 1.5 minutes)
| Say or do | Show |
|---|---|
| "Make a plan to check the weather in Pune and remind me tomorrow at 6 pm to study." | A numbered plan with a "Required" heading: the weather, and the reminder with its exact date. Nothing has happened yet |
| "Start." | The weather with its source card, then "Reminder set tomorrow at 6 PM" |
| Tray menu > Memory and reminders | The reminder is really there |

To show the review, say "remove step 2" instead of "start": the plan appears again and needs a new "start". (Typed
only; not tried by voice.)

Optional second plan, to show a step that asks again: "Make a plan to start a coding project called Weather
Station and remind me tomorrow at 6 pm to work on it." Say "start", then "create". It completed in 5 of 6
tries; once the model left the reminder out of the proposed plan, so read the plan before saying "start".
Check that `Documents\IGRUS Projects\Weather Station` does not already exist.

### Closing (20 seconds)
State the limits: one computer, a small model that can be wrong, voice accuracy not measured.

## If something goes wrong
- It mishears: say so and repeat, or type the sentence.
- A plan reports "partly finished": a search found nothing, and the other steps still ran. A refusal, a
  denied permission or a failed action stops the plan on purpose.
- Do not edit the video to make a reply look like something IGRUS did not do.
