# Release checklist (v0.15)

Nothing here has been published. Tick an item only after doing it.

## Before the first push
- [ ] Review and commit the changes on `release-prep`
- [ ] Choose and apply the licence (see below). Without one, others may not reuse the code
- [ ] Check `git log --all --format="%ae %ce"` shows only your GitHub no-reply address
      (it did on 1 December 2026 for local branches)
- [ ] In GitHub > Settings > Emails, turn on "Keep my email addresses private" and "Block command line pushes
      that expose my email"
- [ ] Push only the branches you intend; do not upload the project folder or any backup copy of it as files
- [ ] Look through the diff, screenshots and documents once more for anything personal
- [x] The owner's private preparation note and the old planning documents under `docs/` are excluded by `.gitignore`
      and removed from the index. They stay on the owner's disk, **and they are still in the existing local
      commits**: pushing this branch's history would publish them. Start the public history from one clean first
      commit instead (see "First commit")

## First commit
- [ ] Choose how the public history starts. Pushing `release-prep` as it is uploads the 48 local commits, including
      the excluded documents in their older versions. To avoid that without rewriting anything, create a new
      branch with no history, commit the current files once, and push that branch as `main`; `release-prep` stays
      on your disk with its history
- [ ] Check the commit contains only the intended files (about 167): no archived planning documents, no private notes,
      no `__pycache__`, no backups folder
- [ ] Run the tests and the end-to-end script once more on exactly what is committed

## Licence
- [ ] Read [THIRD_PARTY.md](THIRD_PARTY.md), especially "Still uncertain"
- [ ] The intended licence is GPL-3.0-or-later: no conflict was found for publishing **source only**. This is
      not legal advice and no lawyer has reviewed it
- [ ] Check whether a college or employer has a claim on the project
- [ ] Add `LICENSE` and update the README and THIRD_PARTY wording
- [ ] Do **not** attach installers or bundles: they are not cleared (PyAV's FFmpeg build, NVIDIA libraries)

## GitHub
- [ ] `gh auth login`, then `gh auth status`
- [ ] First push to a **private** repository
- [ ] The Actions workflow passes (it has never run; some tests use Windows text recognition and real Git)
- [ ] Try the GitHub features: list repositories, push, open a pull request
- [x] The clone address in INSTALLATION.md and the README is `https://github.com/Abhayraj0Anegundi/IGRUS.git`
- [ ] Make public only after the steps above

## Verification by a person
- [ ] [Spoken voice check](VOICE_TEST.md#check-the-spoken-voice-5-minutes)
- [ ] [Measured recognition test](VOICE_TEST.md#measure-recognition-about-45-minutes); publish the numbers
- [ ] Rehearse [the demonstration](DEMO.md) live, by voice
- [ ] Install on another physical Windows 11 PC from a fresh clone, following INSTALLATION.md exactly
- [ ] Install or run on a PC without an NVIDIA card, or state that it is unsupported
- [ ] Long run: leave it open for several hours with the wake word on, including sleep and resume, and
      unplugging the microphone. Record crashes, false wake-ups and memory use
- [ ] Someone other than the author reviews the security design

## Release
- [ ] Record the demonstration video (no private names, files or notifications)
- [ ] Check the version in `igrus/__init__.py` (0.15.0) matches the tag `v0.15.0`
- [ ] Add the release date to CHANGELOG.md
- [ ] Publish release notes (draft below)

## Draft release notes
**IGRUS 0.15.0 (early access)**

A Windows 11 voice assistant whose language model, speech recognition and voice run on your computer.

- Wake phrase "Rise, IGRUS", floating orb, panel and cards
- Documents in folders you allow, file changes and Git with confirmation, reminders and memories
- News, weather, search, prices and YouTube when a request needs the internet
- Plans you approve before they run

Requirements: Windows 11, Python 3.12, Ollama with Llama 3.1 8B; NVIDIA 8 GB recommended. Source only; models
are downloaded from their publishers. Built with Llama.

Known limits: tried on one computer; voice accuracy not measured; anyone near the microphone can give
commands; the small model can be wrong. See README.
