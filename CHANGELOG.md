# Changelog

## 0.15.0 (not yet released)
Version 0.15 was built in stages between 29 November and 2 December 2026; each stage is listed below, newest first.

### Release review (2 December 2026)
- Documentation only; no code, test or dependency changed after the first commit.
- `docs/THIRD_PARTY.md` rewritten as a licensing report that separates what was confirmed from official pages, licence
  files and binaries, what is only likely, and what is unresolved; it now covers ownership, GitHub's terms for a
  public repository, Anthropic's output terms, FFmpeg in PyAV, NVIDIA's licence text, Llama, Kokoro and the Whisper
  models.
- `INSTALLATION.md` gained a "First launch" section, split into what was observed and what comes from the code.
- The README now says the wake phrase is off by default; the security document names Google's YouTube API for the
  optional key.

### Final GitHub preparation (2 December 2026)
- Typing is now also refused in `pythonw.exe` (IDLE), any `python*.exe`, `node.exe`, `wscript.exe`, `cscript.exe`,
  `mshta.exe` and `wt.exe`.
- The test workflow runs with read-only repository permissions.
- The release checklist records which documents are excluded from the published repository and how to start the
  public history cleanly.

### Final presentation polish (2 December 2026)
- Documentation restructured: README, architecture (how each subsystem really works), security summary and a
  separate plans section, test report with a current-status summary, and this changelog.
- Interface: a card with four or more buttons no longer cuts off "Other folder"; the plan review separates its
  Required and Optional sections; the Diagnostics rows are level; an empty conversation says what to do.
- Removed two unused helper functions (`heading_font`, `show_error_state`) and an unused import.
- Added a screenshot of the plan review (`docs/images/plan-review.png`), rendered from the real widgets with
  made-up data.
- Corrected two design records that no longer matched the code (SQLite schema versioning, open-ended tasks).

### Corrections after the release audit, 2 December 2026
- Fixed: "don't forget to remind me ..." and "skip dinner and remind me ..." no longer remove the reminder from a
  plan. A negation applies only to the action it directly modifies; "don't set a reminder" and "no reminders" still
  remove it and say why, and contradictions are asked about.
- A plan now names, in its review, recognised requests it does not cover (finding files, news, laptop readings,
  comparing, summarising) and ones it cannot do (email and messages, calls, downloads, purchases). Nothing else is
  checked, and no step is added for them.
- In a plan, "tomorrow morning", "tonight", "this evening" and "at 6" are asked about instead of being turned into
  a clock time. Reminders outside a plan are unchanged and still use a default time, spoken aloud.
- The missing-subject question for exams now covers "I want to prepare for my exam", "can you help me study for my
  exam", "plan my exam revision" and similar wording. Questions about exams are left alone.
- **Behaviour change:** plan steps that search, research, check the weather or read the news are refused, and
  reported as not done, when `online_search` or `online_news` is off.
- The "partly finished" message no longer counts the summary step a plan adds on its own.
- Fixed: "Check the weather in Pune and don't forget to remind me ...", typed without "make a plan", became one
  garbled reminder and lost the weather request. It is now two requests.
- Tests: assertions that could not fail were corrected, adversarial injection tests were added, and the end-to-end
  script now checks that every step shown was run and that a plan really sets its reminder.

### Plans that match the request, 2 December 2026
- **Behaviour change:** "Prepare for my exam" and "Make a plan to prepare for my exam" are treated alike: with no
  subject, IGRUS asks which exam instead of planning. Same for tests, interviews and quizzes.
- A plan is checked against your own words. The weather, a reminder at a time you gave, a named project and a search
  you asked for are built from what you said and added back if the model omitted them. The model's own additions
  are optional suggestions. Reminders it makes up are dropped. A missing city, time, task wording or project name,
  or a contradiction ("remind me ... but don't set reminders"), is asked about instead of guessed.
- The plan shows every step numbered, required or optional, with reminder dates written out. "Start" runs the
  required steps, "start all" adds the optional ones, "remove step 2" shows the plan again for approval.
- Searches for study material and documentation no longer use news headlines. In a plan they are "research" steps
  that read a Google search in your browser, and are labelled so; with `research_in_browser` off they use
  Wikipedia alone and say that nothing useful was found when that is the case.
- Reminders in a plan use a weekday ("on Thursday at 6:00 pm") so approval overnight cannot change the day.
- Weather detection reads "Pune's weather" and stops the city at a comma; a project called "Weather Station" is not
  a weather request.

### Planning reliability, 2 December 2026
- **Behaviour change:** in an approved plan, a lookup that finds nothing no longer cancels the steps after it. It
  is tried again if it errored, and the task is reported as partly finished. Refusals, denials and failed actions
  still stop everything; typed "this, then that" requests are unchanged.
- Fixed: cancelling or denying with some card buttons, or a failed project step, did not stop a task.
- Fixed: a weather request in a plan became a web search; long model output discarded the whole plan; reminder
  text repeated its time; dates were added to search words.
- Fixed: a plan that could not be made, and a stopped task, were shown but not spoken.
- "Prepare for my ..." now proposes a plan. "... and remind me at 6 pm ..." is two steps. Plans with conditions
  are refused. IGRUS says when it left a proposed step out.

### Release preparation for GitHub, 2 December 2026
- Fixed: Status said "Kokoro voice" when Kokoro was not downloaded and the Windows voice was speaking.
- Fixed: comparisons called documents "file A" and "file B" in search order; they are now called by name.
- README, architecture diagram and demonstration rewritten; release checklist and sample files added.
- Documented: Kokoro needs the `--best` download; typing into the Start menu can start a program; open-ended
  plans often stop at a search step.

### Licensing preparation, 1 December 2026
- Removed the Piper backup voice, its download and the `piper-tts` dependency. Kokoro is the voice, with the
  Windows voice as backup. A `voice_engine` setting of `piper` is treated as `kokoro`.
- Licence documentation corrected, including the GPL code used by speech recognition; "Built with Llama" credit.
- Removed an outdated market-data screenshot.

### Release verification, 1 December 2026
- Security: a folder shortcut inside an allowed folder let file changes reach outside it.
- Privacy: polite and unusual ways of asking for dictation were saved; "open notepad, type ..." was searched on the web.
- Confirmations: deleting several reminders, Git push and creating a repository or pull request need "yes" or "confirm".
- Voice model downloads are pinned and checked; `--verify` checks existing files.
- Guided voice test, licence table, installation checklist, demo plan.

### Release preparation, 1 December 2026
- Dictated words and file-edit words are no longer saved to history or the activity list.
- Deleting conversation history also removes words copied into the activity list.
- Clicking: only when one control matches, confirmed by its real name and re-checked before pressing.
- A multi-step request stops at the first refusal or failure and lists the skipped steps.
- **Behaviour change:** an unknown question is no longer searched automatically; IGRUS asks first.
- Tab reading, file search, clicking, Git and system readings no longer run on the window's thread.
- Documentation rewritten; the old planning documents were taken out of the published repository.

### Earlier 0.15 work, 29 November 2026
- Security: a later "yes" could approve a question already moved on from (folder access, Git actions).
- Security: "okay" no longer confirms; risky actions need "yes" or "confirm".
- Security: more terminals refused; no Enter or paste in editors with a terminal; Git refuses a repository
  whose own settings run programs. Safety notes corrected to match the code.
- Fixed: after a misheard file name, the chat model asked its own "yes or no" and claimed a change that never happened.
- Added a third technology news source: on quiet days only two stories appeared.
- Fixed: opening IGRUS twice quickly started two copies; opening it again now brings the orb to the front.
- Create, move, copy and edit plain text files, after your yes, with a backup of every edit.
- Timers, alarms, time and date, to-dos as reminders, "play ...", volume level, screenshot, lock, window and
  keyboard actions, shut down and restart (after yes), quit by voice, "create a project called ...".
- Fixed: requests IGRUS cannot do, or did not recognise, went to the chat model; they are now done or answered honestly.
- Fixed: "what's the date" was searched online; a large move or copy no longer freezes the window.
- Coding help: choose a project, analyse, explain, review a file. Git with confirmation. GitHub via `gh`.
- Scanned PDFs and images (Windows recognition); find files by date; notes per project.
- Watch a program, quiet hours, list active tasks, wake sensitivity setting.
- A final step can summarise what earlier steps found. Optional YouTube video cards.
- Refined visual design.
- New holographic design: reactor orb, gradient panel with shortcuts, sliding cards with countdowns.
- Wake phrase checked by the graphics-card model with a single check: 28 of 30 synthetic tries against 19.
- Desktop and Start menu shortcuts (Ctrl+Alt+O) to open IGRUS after quitting; a truthful answer about it.
- Researches what it does not know by reading a Google search in your browser.
- Share market overview from live index figures; unknown questions are looked up automatically.
- "Show me that on YouTube" now opens the video itself.
- Fixed: no video was picked when YouTube sent its other page layout; "yeah, show it" went to web search.
- Tabs by name in any installed browser; actions in your own words.
- Fixed: the chat model claimed it had closed a page when nothing had happened.
- Play/pause, volume and scrolling; typing, clicking, closing, renaming and deleting with confirmation.
- "Open" works for websites and YouTube searches and no longer asks first.
- Fixed: the model denied it could watch a program that IGRUS was watching.
- Interrupting by voice was removed from the plan at the owner's request.

## 0.14 (29 November 2026)
- "Make a plan to ..." proposes steps and runs them only after "start".
- "Tell me more about the second story" reads the article. Pictures on news cards.
- Warnings for low disk, memory and battery; microphone level test in the tray menu.
- A chain now waits for your answer and carries on, instead of stopping.
- Controller split into health, results and menu modules.

## 0.13 (29 November 2026)
- **Fixed (privacy):** "Allow once" stayed in force for the rest of the session.
- Fixed: a folder allowed twice was searched twice; passing cards could block news cards.
- Online abilities run through the tool registry (validation, time limits, log). Database versioning.
- Orb states for waiting on you, working on a task and errors. Source and time cards for weather and prices.
- Search inside files, compare two documents, find duplicates (reported only), search memories.
- Several requests in one sentence run in order, with progress and cancel.

## 0.12.1 (29 November 2026): false wake-ups
- IGRUS woke twice without being called. A wake now needs two passes: one told to expect the phrase,
  then one without the hint that must also hear the name.
- Measured on computer voices (135 ordinary phrases and noises, 20 wake phrases): false wakes 4 -> 0,
  detections 16 -> 13. On the owner's earlier recordings the second pass accepts 8 of 10.

## 0.12 (29 November 2026): v1.0 work, first milestones
- Tool registry with input checks, time limits and activity log.
- Document assistant: permission, search, PDF/DOCX/XLSX/CSV/text, grounded answers and follow-ups.
- Project workspaces proposed first, created after approval, never overwriting.
- Laptop readings. Follow-ups for news topics, top story, stock periods and comparison.
- Move a reminder. Warning when the microphone is repeatedly very quiet.
- Fixed: the model had started refusing ordinary questions; it could invent a battery level.

## 0.11.1 (28 November 2026): safety fixes from the v1.0 audit
- **Data loss:** a question such as "How do I delete all reminders?" deleted every reminder. Deleting is
  now a command only, and removing several needs a "yes".
- **Privacy:** requests about your files were sent to online search. They are now refused locally.
- **Invented figures:** questions about the laptop's battery, memory or storage are answered honestly.
- "Show me my GPU memory usage" no longer opens the memory window.

## 0.11 (28 November 2026): memory, reminders, opening apps
- Found by end-to-end testing: market phrases misheard (27 to 35 of 36 with new hint words),
  internal "[search]" labels read aloud, clumsy reminder wording.
- Remember, show, edit and forget things; they are given to the model as preferences.
- One-off, daily and weekly reminders with cards, speech and snooze.
- Open installed apps and main folders with Allow once / Always / Deny, revocable, with an activity log.

## 0.10 (27 November 2026): better voice and hearing
- Kokoro voice (Piper and Windows voices remain as backups).
- Requests are recognised by large-v3-turbo on the graphics card; the wake word still uses small.en.
| Measure (this laptop) | 0.9 | 0.10 |
|---|---|---|
| Recognition time | 1.45 s | 0.33 s |
| Words wrong, 20 quiet noisy synthetic clips | 18/168 | 16/168 |
| Graphics memory with the language model | 5.3 GB | 6.4 of 8 GB |
| Greeting finished | 2.7 s | 3.3 s (the new voice takes longer to synthesise) |

## 0.9 (27 November 2026)
- Requests for videos or articles now always search and show cards, with a YouTube card for videos.
- Interrupt IGRUS with the hotkey or the button: it stops and listens, without the greeting.
- Faster speaking pace by default. Article cards stay for 3 minutes.

## 0.8 (27 November 2026): wake word replaced
- The keyword model recognised the owner's voice 0 of 10 times; replaced by speech-to-text checking of
  short utterances: 9 of 10 on the owner's recordings, 1 false wake in 49 test sounds.
- `python -m igrus.voice.calibrate` records samples for testing.

## 0.7 (27 November 2026): voice, first part of Phase 1
Fixed
- IGRUS never listened again after speaking (conversation mode did nothing with voice replies on).
- Names, abbreviations and list numbers were spoken as separate fragments.
- A near-silent clip could be turned into an invented request.

Faster and smoother (measured on this laptop, computer-generated speech)
| Measure | 0.6 | 0.7 |
|---|---|---|
| Extra silence over 4 sentences | 5.1 s | 0.68 s |
| Greeting finished after being requested | 4.2–5.6 s | 2.7 s (4.4 s first time) |
| Last word to transcript, question | about 5 s | 2.8 s |
| Last word to transcript, other | about 5 s | 3.1 s |

- The voice loads when IGRUS starts. The speaker stays open for 90 s between sentences.

Not yet done: interrupting by voice, wake-word calibration, microphone calibration.

## 0.6
Local model chooses the tool for natural sentences.

## 0.5
Longer turns, conversation mode, web lookup, weather.

## 0.4
Stock, index and crypto charts; TradingView.

## 0.3
News with sources and cards.

## 0.2
Speech recognition, Piper voice, experimental wake word.

## 0.1
Floating interface, local model, history, diagnostics.
