# Feature status (v0.15, 2 December 2026)

"Verified" means checked by tests and, where stated, on one computer. It never means checked with many
people or machines.

**Verified** = exercised by automated and end-to-end checks · **Limited** = works with stated limits ·
**Partial** · **Not built** · **Unmeasured** = needs a person to judge.

| Area | Feature | Status | Limits |
|---|---|---|---|
| Voice | Wake phrase "Rise, IGRUS" | Limited | Computer voices: 28 of 30 woke, 0 of 45 false. The owner reported 10 of 10, and later that a voice test passed (no counts). Not measured over long use |
| | Speech recognition | Unmeasured | Fast on GPU; the owner's microphone is very quiet (median peak 0.034) |
| | Spoken voice (Kokoro) | Unmeasured | Timing measured; how it sounds not judged |
| | Interrupt by key or button | Verified | |
| | Interrupt by talking | Not built | Needs echo cancellation |
| | Conversation mode | Limited | |
| Intelligence | Model chooses weather, stock, news, search, chat | Limited | One tool per request |
| | Follow-ups: news topic, top story, stock period, comparison, weather city | Verified | Only these patterns |
| | Several requests in one sentence | Verified | Split on "and then", "then", "after that", "and remind me at ..."; up to five; waits for answers; stops if one fails |
| | Tool registry | Verified | Online, file, workspace and system tools. Memory, reminders and opening apps are still direct commands |
| | Plans for an open request, run after approval | Limited | Eight kinds of step; checked against your words; asks when something essential is missing; required and optional steps; remove a step and re-approve; no conditions; a lookup that finds nothing is reported and the rest run |
| Files | Search by name, date and words inside; TXT, MD, code, CSV, PDF, DOCX, XLSX, scanned PDFs and images | Verified | Recognition makes mistakes; first 15 scanned pages; diagrams are not understood |
| | Summarise and answer; compare two documents | Verified | Long files use selected parts |
| | Find identical files | Verified | Reports only; never deletes |
| | Allow once / always / deny / revoke, activity log | Verified | |
| Desktop | Media keys, volume, scroll, back, tabs | Unmeasured | Fixed keys; not tried against a real player |
| | Type, press Enter, close a program | Unmeasured | After yes. Automated tests use a stand-in desktop; the owner reports a desktop test passed (actions covered not recorded). Never in listed terminals |
| | Click a control by name | Limited | One match only. Real script checked on a modern test window; web pages not checked; old-style windows unsupported |
| | Close or switch tabs by name; open in a chosen browser | Verified | Closing checked in Brave, Chrome, Edge, Opera GX on test pages; Firefox untested |
| | Actions worded your own way | Partial | Local model picks from a fixed list; can misunderstand |
| | Rename a file; delete to the Recycle Bin | Verified | After yes; allowed folders only; full file name needed |
| | Open apps, main folders and websites; YouTube search | Verified | Opens at once; set `ask_before_opening` to be asked |
| | Create a project workspace after approval | Verified | Three templates; never overwrites |
| | Create, move, copy and edit files | Verified | After yes; allowed folders only; edits are limited to plain text (txt, md, csv, log, json, yaml) up to 1 MB, with a backup |
| Everyday | Timers and alarms (as reminders), time and date | Verified | Only while IGRUS runs |
| | Screenshot, lock, minimise, zoom, copy, paste, volume level, shut down, restart, sleep | Unmeasured | Automated tests use a stand-in desktop; the owner reports a desktop test passed, but which of these it covered was not recorded. Paste, save, undo and power ask first |
| System | CPU, memory, GPU, disks, battery, recent errors; low disk, memory and battery warnings | Verified | No CPU temperature; checked every five minutes |
| | Microphone level test | Verified | Loudness only |
| Memory | Save, view, edit, forget, search by topic, notes per project | Verified | Word matching |
| Reminders | One-off, daily, weekly, snooze, move, cancel, missed | Verified | Only while running; local time, no time-zone handling |
| Online | News with sources and dates | Limited | Headlines and one line; no images |
| | Web lookup | Limited | Headlines and Wikipedia introductions |
| | Reading a full news article | Verified | BBC, Guardian, NPR, The Hindu, Ars Technica pages only |
| | Pictures on news cards | Verified | Only when the publisher's feed offers one |
| | Research on request | Limited | Offered when the model does not know; runs only after yes or "research ...". The summary can be wrong |
| | Play a video you ask for | Verified | Opens the top result; it may not be the one you meant, and the browser may block autoplay |
| | Video cards | Partial | A card opens a YouTube search. Thumbnail cards are built but need your API key and have not run against YouTube |
| | Weather | Limited | Card shows source and fetch time |
| | Stocks | Limited | Unofficial Yahoo endpoint |
| Interface | Orb, panel, cards, memory and diagnostics windows | Limited | Orb has waiting, working and error states |
| Release | Clean install from a fresh clone | Verified | Same computer only; CI file added, never run on GitHub |
| Coding help | Analyse a project, explain it, review one file | Verified | Parsing checks and a small model; misses logic errors |
| Git | Status, log, branches, init, branch, commit, push, pull, with confirmation | Verified | Hooks disabled; never forces or deletes. Push tested against a local folder, not GitHub |
| GitHub | List repositories, issues, pull requests; create private repository or pull request | Unmeasured | Tested with a stand-in only: `gh` is not signed in |
| Awareness | Watch a program for closing; quiet hours; list active tasks | Verified | By process name |
| Voice | Wake sensitivity setting | Verified | Not tuned to your voice |
