# Manual verification

Checks that need a person. A check counts as done only when someone did it and said what happened.

**Where this stands (2 December 2026):** two checks have been reported as passed by the owner, with nothing
recorded (below). Every check in the "Not verified" table is outstanding. None of the by-voice behaviour added after
1 December has been tried by voice, and no real-browser research step has been run.

## Completed: voice test and desktop test

**Evidence:** the project owner's statement that both were completed successfully with no issues. No result
file, log extract, recording or screenshot was saved, and nobody else observed the tests.

| Detail | Voice test | Desktop test |
|---|---|---|
| Outcome | Passed, no issues encountered | Passed, no issues encountered |
| Performed by | Project owner | Project owner |
| Date performed | Not recorded (reported 1 December 2026) | Not recorded (reported 1 December 2026) |
| Computer | Not recorded | Not recorded |
| IGRUS version or commit | Not recorded | Not recorded |
| Microphone, speaker, room, noise | Not recorded | Not applicable |
| Scenarios actually performed | Not recorded | Not recorded |
| Number of tries and successes | Not recorded | Not recorded |
| False wake-ups | Not recorded | Not applicable |

For reference only, these procedures were available. **Which steps were performed was not recorded.**
- Voice: the guided test in [VOICE_TEST.md](VOICE_TEST.md) (wake phrase, requests, noise, speaking speed,
  stopping and resuming, false wake-ups). No result file from it was saved.
- Desktop: type into Notepad, set the volume, take a screenshot, open and pause a YouTube video, create a file,
  check that "okay" does not delete it, lock the laptop.

**Note:** these tests were reported before the voice code was reorganised to remove Piper. Listen to a reply
once to confirm the voice still sounds right ([steps](VOICE_TEST.md#check-the-spoken-voice-5-minutes)).

**What this does not show:** a voice accuracy figure, reliability in other rooms or for other people, or that
every desktop action works.

## Not verified

| # | Check | How to judge | Status |
|---|---|---|---|
| 1 | Measured wake and recognition accuracy | Run `tools/voice_check.py` and keep the counts | NOT VERIFIED |
| 2 | Click a real button, including in a web page | Presses the right one; refuses duplicates | NOT VERIFIED |
| 3 | Window stays responsive | Close a tab by name, push, search files in a large folder | NOT VERIFIED |
| 4 | Delete conversation history from the menu | History gone; memories kept | NOT VERIFIED |
| 5 | Another physical Windows 11 computer | Install and basic use | NOT VERIFIED |
| 6 | Clean install from a fresh clone on a computer without the prerequisites | Follow INSTALLATION.md exactly | NOT VERIFIED |
| 7 | GitHub Actions | The workflow passes on the real repository | NOT VERIFIED |
| 8 | GitHub features with a real account | List, create private repository, push | NOT VERIFIED |
| 9 | Independent security review | By someone other than the developer: confirmations, desktop control, files, Git, privacy | NOT VERIFIED |
| 10 | Licence review | The open questions in [THIRD_PARTY.md](THIRD_PARTY.md), and the choice of this project's licence | NOT VERIFIED |
| 11 | Nothing personal is published | Email in commits, paths, docs, screenshots | Partly checked 1 December 2026: commits on local branches use a GitHub no-reply address, a text search found no personal names or addresses beyond that, and the three screenshots show made-up data. The owner should still review before publishing |
| 12 | Sleep and resume, unplugged microphone, an hour of use | No crash, recovers | NOT VERIFIED |
| 13 | Spoken voice heard through a loudspeaker | [Voice check](VOICE_TEST.md#check-the-spoken-voice-5-minutes) | NOT VERIFIED since the Piper removal |
| 14 | The three demonstrations, live, by voice | Follow [DEMO.md](DEMO.md) | NOT VERIFIED |
| 15 | Plan review by voice: "start", "start all", "remove step 2", "cancel", and the plan card buttons | Only the listed steps run; a removed step needs a new "start" | NOT VERIFIED (typed only) |
| 16 | A "research" plan step in a real browser | A Google tab opens, is read and closed; nothing else is touched | NOT VERIFIED (stubbed in every test) |
| 17 | Asking for a missing detail by voice: "Prepare for my exam", "I want to prepare for my exam", weather with no city, a reminder at "6" or "tomorrow morning" | IGRUS asks; saying the full request again works | NOT VERIFIED (typed only) |
| 18 | A plan with `online_search` switched off, in the real app | Lookup steps are refused aloud; reminders and projects still run; nothing is searched | NOT VERIFIED (fake lookups only) |
| 19 | Plan review wording by voice: "don't forget to remind me", "skip dinner and remind me" | The reminder stays in the plan | NOT VERIFIED (typed only) |

A fresh package environment on the development computer was checked separately; see
[TEST_REPORT.md](TEST_REPORT.md).
