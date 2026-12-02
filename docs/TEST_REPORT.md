# Test report (v0.15, December 2026)

One computer: Windows 11, i9-13900H, RTX 4060 Laptop 8 GB, Python 3.12.10, Ollama 0.40.14 with llama3.1:8b.
Nothing here has been run on any other computer.

## Current status (2 December 2026, after the first commit)
| Check | Result |
|---|---|
| Automated tests, development environment | **946 passed, 0 failed, 0 skipped**; coverage 83% |
| pyflakes, `pip check` | clean |
| End-to-end (real model and internet, computer-generated voices, off screen) | **69 of 69** checks, run before the first commit; no code has changed since |
| Fresh clone of the committed repository, with a new environment built from `requirements.lock` | **946 passed**, 0 failed; `pip check` clean; only `coverage` and `pyflakes` (not in the dev requirements) are absent from it |
| Real first launch from that clone (empty data folder, `--background`) | Started; speech recognition ready after about 37 s; a second launch started nothing; quit left no IGRUS process and logged no errors. Same computer only. Start with Ollama stopped, or without voice models, was **not** repeated in this run |
| Every module imported, every import declared | 78 modules import (the Kokoro worker is a script, not importable as a module); all third-party imports are declared; none declared is unused; all 8 PowerShell scripts parse |
| Pinned model downloads | Both pinned Hugging Face revisions still resolve and their `model.bin` hashes match `igrus/voice/checksums.json`; the large model's repository is now named `dropbox-dash/faster-whisper-large-v3-turbo` on the hub |
| GitHub Actions workflow | The file parses and its install step matches the lock file; it has **never run** |
| Visual inspection | The panel, every kind of card, the plan review, the Diagnostics window, the Memory window (with no data) and the orb states were rendered offscreen and looked at. Four defects were fixed (below). There is no automated visual test |

The last two rounds of work changed presentation and one safety list: documentation, four interface fixes, the removal
of two unused helper functions, and more programs (`pythonw.exe`, any `python*.exe`, `node.exe`, `wscript.exe`,
`cscript.exe`, `mshta.exe`, `wt.exe`) where typing is now refused, with twelve new tests. No existing test was
changed or removed in them.

**Interface fixes in the polish**
- A card with four or more buttons (the folder-permission card) cut off "Other folder"; the buttons now have their own row.
- The plan review ran its Required and Optional sections together; a blank line now separates them.
- The Diagnostics window set each status's label, state and detail on different lines; they are now level.
- An empty conversation showed nothing; it now says what to do.

**What the numbers do and do not show.** The automated tests use stand-ins for the model, microphone, desktop and
browser, so they prove the logic and the safety rules, not the sound, the speech accuracy, the live desktop or how
the real model behaves on a given day. The end-to-end script uses the real model and internet with computer-generated
voices, and never uses the microphone, speaker, a browser or the real desktop (a plan's browser research is stubbed
in it). Model answers vary between runs, so a pass is evidence, not a guarantee.

## Manual checks (reported by the owner)
| Check | Status | Basis |
|---|---|---|
| Real-world voice test | **Reported passed, no issues** | Owner's report, 1 December 2026; made before the voice code was changed to remove Piper |
| Desktop test | **Reported passed, no issues** | Owner's report, 1 December 2026 |

Scenarios, counts, environment and date were **not recorded**, so no voice accuracy figure is claimed. Details:
[MANUAL_VERIFICATION.md](MANUAL_VERIFICATION.md).

## NOT VERIFIED
- The spoken voice after the Piper removal, and by-voice use of the newer plan features
- A research step against a real browser
- GitHub Actions (the workflow has never run), and GitHub and YouTube accounts
- Installation on another physical computer, or one without an NVIDIA card
- Independent security review, and licence review
- Measured voice accuracy; clicking in real web pages; deleting history from the menu; sleep, resume and long use

Full list: [MANUAL_VERIFICATION.md](MANUAL_VERIFICATION.md).

## Review
Code, fixes and this report come from the same AI assistant (Claude Code). **No independent review has taken place.**

## Run history (newest first)
Earlier runs, kept as they were written. Their numbers describe the code at that time.

### Corrections after the release audit (2 December 2026)
| Check | Result |
|---|---|
| Automated tests, development environment | 934 passed, 0 failed, 0 skipped; coverage 82% |
| pyflakes, `pip check` | clean |
| End-to-end (computer voices, real model and internet), first run | **68 of 69**: a flaw in the new check, see below |
| End-to-end, after fixing that check | 69 of 69 |
| Planning benchmark, typed, real model, browser research stubbed to fail | see below |

**The end-to-end failure.** The new check "approved plan set the reminder" compared reminders by text and time. An
earlier check in the same script already creates a "study" reminder for 6 pm tomorrow, so the new one was hidden
and the check failed. The product was right: the plan did set the reminder. The check now compares reminder ids.

**Changed expectations, for review.**
- `tests/system_check.py`: "plan is proposed" still allows 1 to 5 steps and now also requires that none is marked
  required. "Approved plan ends" was replaced by "approved plan runs every step it showed", which compares the steps
  that ran with the steps shown. A second check requires a plan to set its reminder at 18:00 tomorrow and give the
  weather. The script now stubs the browser and counts its calls.
- `tests/test_plan_faithfulness.py`: two assertions that could not fail were replaced by exact comparisons of the
  steps that ran against the plan.
- `tests/test_plan_execution.py`: one expectation changed from "2 of 3 steps" to "1 of 2 steps", because the summary
  the plan adds on its own is no longer counted or listed. One test now also checks which steps ran.
- No assertion was removed to make a test pass.

**New tests** in `tests/test_plan_corrections.py` (varied wordings, nothing keyed to one sentence): negation (positive,
negative and contradictory), recognised and unsupported requests with false-positive cases, vague and ambiguous times,
exam wording with and without a subject plus exam talk that must be left alone, the online switches during a plan,
and injected instructions in search results, a researched page, a document and a hostile planner reply.

#### Planning benchmark (1 try per goal; typed; real model and internet)
| Goal | Outcome |
|---|---|
| "Help me prepare for my exam." / "Make a plan to prepare for my exam." / "I want to prepare for my exam." / "Plan my exam revision." | Asked which exam |
| "Help me prepare for my networks exam." / "Make a plan to revise computer networks." | One suggested research step; not done because the stubbed browser failed |
| Weather in Pune and a reminder tomorrow at 6 pm | Complete |
| Weather, no city | Asked which city |
| Look up TCP congestion control and a reminder / start a project and a reminder / two reminders | Complete |
| Weather in Pune and a reminder with no time / "tomorrow morning" / "at 6" | Asked for an exact time or am/pm |
| Weather in Pune and "email the report" | Weather only; the plan says email cannot be done |
| "Check the weather in Pune and don't forget to remind me tomorrow at 6 PM to study" (no "make a plan") | Weather and reminder, as two requests |
| "Skip dinner and remind me tomorrow at 6 PM to study" (no "make a plan") | Reminder saved as "Skip dinner and to study" (known limit) |

**Not tested:** research against a real browser, anything by voice, the plan card buttons, `online_search` off in the
real app, another computer.

### Plan faithfulness run (2 December 2026)
| Check | Result |
|---|---|
| Automated tests, development environment | 807 passed, 0 failed, 0 skipped; coverage 82% |
| pyflakes | clean |
| End-to-end (computer voices, real model and internet), first run | **66 of 67**: "plan is proposed" required 2 to 5 steps |
| End-to-end, after changing that bound to 1 to 5 | 67 of 67 |
| Demonstration sentences, typed, 3 rounds | weather and reminder plan completed 3 of 3 |

**About the end-to-end change.** The failing check asked for a plan of 2 to 5 steps for "prepare for my computer
networks exam". The plan is now one suggested step, because the reminders the model used to invent are dropped when
you did not ask for any. The bound was changed to 1 to 5 because of that; the check still requires a proposed plan
that runs nothing until approved. The script also now stubs the browser, so a plan cannot open a real tab.

`tests/test_plan_faithfulness.py` has 68 cases using varied wordings (exam goals with and without a subject; weather
with and without a city; research then a reminder; a project then a reminder; reminders with no time; contradictory
instructions; a lookup that finds nothing; a tool that fails; a model that leaves out a requested step; plan review).
The model is faked and wrong on purpose, so these show what the code enforces, not how the real model behaves.

Four existing tests used "make a plan to prepare for my exam" with no subject. That now asks which exam, so those
sentences were given a subject; no assertion was weakened.

#### Planning benchmark: real model and internet, typed, 3 tries per goal, browser research stubbed to fail
| Goal | Outcome (3 of 3 each) |
|---|---|
| "Help me prepare for my exam." / "Make a plan to prepare for my exam." | Asked which exam |
| "Help me prepare for my networks exam." | One suggested research step; partly done, because the stubbed browser failed |
| "... check the weather in Pune and remind me tomorrow at 6 pm to study" | Complete: weather, then the reminder |
| "... check the weather and remind me ..." (no city) | Asked which city |
| "... check the weather in Pune and remind me to study" (no time) | Asked when |
| "... look up TCP congestion control and remind me tomorrow at 6 pm ..." | Complete |
| "... start a coding project called Weather Station and remind me ..." | Complete |
| "... revise computer networks." | One suggested research step; partly done (stub) |
| "... revise networks with reminders tomorrow at 6 pm and tomorrow at 8 pm" | Complete: both reminders; the model's extra research idea was optional and did not run |

Before this pass, in the earlier benchmark: the model invented subjects and reminder times, and added or omitted
steps (one project plan had no reminder).

**Not tested:** a research step against a real browser, any of this by voice, the plan card buttons, or another
computer. A real run may hit Google's "unusual traffic" page, which is reported as a failed step.

### Planning reliability run (2 December 2026)
| Check | Result |
|---|---|
| Automated tests, development environment | 736 passed, 0 failed, 0 skipped; coverage 82% |
| pyflakes | clean |
| End-to-end (computer voices, real model and internet) | 67 of 67 |
| Demonstration sentences, typed, 3 rounds | documents 3 of 3; weather plan 3 of 3 completed |

The new tests are in `tests/test_plan_execution.py`. They use a fake model and internet, so they show how the
task runner behaves, not how well the real model plans.

#### Planning benchmark: real model and internet, typed, 3 tries per goal (`plan_bench.py`, not in the repository)
Before this work (6 goals, 18 runs): **3 completed all their steps**; the other 15 stopped after the first
search, with no reminder set.

After (7 goals, 21 runs counted by outcome):
| Goal | Outcomes |
|---|---|
| "Prepare for my exam" | asked "Which exam?" 3 of 3 |
| "Help me prepare for my networks exam" | complete 3 |
| "Make a plan to prepare for my computer networks exam next week" | complete 1, partly done 2 |
| "Make a plan to check the weather in Pune and remind me tomorrow at 6 pm to study" | complete 3 |
| "Make a plan to revise computer networks with reminders tomorrow at 6 pm and tomorrow at 8 pm" | partly done 3 |
| "Make a plan to start a coding project called Weather Station and remind me ..." | complete 3 (one run's plan left out the reminder) |

**"Partly done" means** the reminders were set and only the search found nothing, which is reported aloud. It
is the expected outcome for searches such as study notes, because plan searches read news headlines and
Wikipedia. An earlier run of the final code showed the same pattern.

What this does not show: that a plan matches what you meant (the model can omit a step you asked for, add a
search you did not, or choose reminder times), or anything about voice, the visible interface or another computer.

### Release preparation run (2 December 2026, before the planning work)
| Check | Result |
|---|---|
| Automated tests, development environment | 700 passed, 0 failed, 0 skipped; coverage 82% |
| Automated tests, new environment installed from `requirements.lock` | 700 passed, 0 failed |
| New environment | `pip check` clean; only `coverage` and `pyflakes` from the lock file not installed |
| pyflakes | clean |
| End-to-end on the final code (computer voices, real model and internet) | 67 of 67 |
| Kokoro, nothing played: `bm_george` synthesis; worker start | succeeded |
| Kokoro worker with a missing model or unknown voice | reports `FAIL`, which makes IGRUS switch voices |
| 11 downloaded model files | match `igrus/voice/checksums.json` |
| Relative links in current documents | none broken |

The development environment also holds packages left from earlier work (`piper-tts`, `pathvalidate`,
`sentencepiece`, `sherpa-onnx`). IGRUS does not import them; the new environment does not have them.

**What the 67 of 67 does not show:** the check "approved plan ends" passes whether the plan finishes or stops
at a failed step. In this run it added no reminder.

#### Demonstration sentences, typed (1-2 December 2026)
Real controller, model and internet; not by voice and with no window.
| Workflow | Result |
|---|---|
| Headlines with cards, then a general question | 3 of 3 |
| Sample files: summary, follow-up, comparison | First sample report: summary failed 2 of 2 (it called itself made-up). After that line was removed: 3 of 3 |
| Plan to study for an exam or "revise" | Stopped at a search step every time it was run |
| Plan to check Pune weather and set a reminder | Stopped 3 of 3: the model chose a web search instead of the weather tool |
| Plan to start a project and set a reminder | 3 of 3 completed |

Not covered: sound from the loudspeaker, the microphone, the visible interface, GitHub, another computer.
`voice/playback.py` and `voice/kokoro_worker.py` have no automated test coverage.

### Earlier run: after removing Piper (1 December 2026)
| Check | Result |
|---|---|
| Automated tests, development environment | 696 passed, 0 failed, 0 skipped; coverage 82% |
| Automated tests, new environment installed without Piper | 696 passed, 0 failed |
| pyflakes, pip check | clean |
| End-to-end (computer voices, real model and internet) | 67 of 67 |
| Real Kokoro voice process, loudspeaker replaced, Piper blocked | ready, two sentences synthesised |
| Real Windows voice process | ready (nothing spoken) |
| Start twice, then quit | one copy; nothing left running; no errors |
| 11 downloaded model files | match `igrus/voice/checksums.json` |

### Earlier run on the development computer
#### Automated tests (stand-in model, microphone, desktop and browser)
| Result | Value |
|---|---|
| First run, with coverage | 692 passed, 0 failed, 0 skipped |
| Second run | 692 passed, 0 failed, 0 skipped |
| Flaky tests seen | none in these two runs |
| Coverage | 81% |
| pyflakes, pip check | clean |
| Warnings with all warnings on | 22 `ResourceWarning`: voice processes and pipes not closed tidily in speech and voice tests (partly `voice/tts.py`) |

Low coverage: `app.py` 33%, `system/browsers.py` 37%, `voice/download.py` 44%, `system/desktop.py` 48%; the voice
output workers and recording tool are not covered. PowerShell scripts are not measured.

The tests include privacy, confirmation, folder-boundary, click, multi-step, background-job and download checks.

#### End-to-end (real recognition, model and internet; computer-generated voices)
67 of 67 on the first run of this code. Model answers vary between runs, so a pass is evidence, not a guarantee.
The previous round needed a second run after a fault in one check. It does not use the microphone, play sound,
or click or type on the real desktop.

#### Fresh environment on the same computer
A copy of the project with a new package environment and empty data folder (shortcut step switched off):

| Check | Result |
|---|---|
| `setup.ps1 -Dev` | Succeeded; first run installed four packages newer than tested, which led to pinning |
| Re-run with pinned versions | 0 packages differ from `requirements.lock`; `pip check` clean |
| Automated tests there | 682 passed (the code as it was then; later tests were not repeated there) |
| Start without voice models, empty data | Started, created its data, no errors, stopped cleanly |
| Start with voice models | Speech recognition loaded on the GPU, stopped cleanly |

Not covered by this: a computer without Python, Ollama, the model or an NVIDIA card; downloading the voice
models again; creating shortcuts.

#### Real checks on this computer
- Start twice: one copy. Quit: no processes left, no errors logged.
- 14 downloaded model files match `igrus/voice/checksums.json`.
- Click script (previous round, unchanged since): correct on a modern test window; old-style windows find
  nothing; web pages not checked.
