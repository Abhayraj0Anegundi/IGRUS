# Debugging guide

## First look
- **Status** button in the panel: every component and its state.
- Log: `%LOCALAPPDATA%\IGRUS\logs\igrus.log`. It records timings and decisions, never what was said.
- Run with a console: `& "$env:LOCALAPPDATA\IGRUS\venv\Scripts\python.exe" -m igrus`

## Useful log lines
| Line | Meaning |
|---|---|
| `Voice turn: ..., peak 0.03, ended by pause` | How long it listened, how loud, why it stopped |
| `Wake check: no match (..s to check)` | A short utterance was read and was not the phrase |
| `Request 4 handled by: weather` | Which tool the model chose |
| `GPU inference failed` | Fell back to the processor |

## Method that has worked
1. Reproduce with the smallest script, using temporary data (`IGRUS_HOME`).
2. Measure before guessing. Two guesses in this project were wrong (a quiet microphone causing wake
   failures; a driver fix not being active).
3. Check the real component, not the stand-in: a fake speech engine once hid that IGRUS never listened
   again.
4. Add the failing case as a test, then fix.

## Common causes
| Symptom | Look at |
|---|---|
| Wrong tool | `Request N handled by`; `ai/intent.py`; whether a rule in `assist/` or `skills.py` took it first |
| Not heard | microphone peak; Windows input level; which device Diagnostics shows |
| Invisible characters in a pattern | a stray backspace byte once replaced `\b` in an edit |
| Stop does nothing on a network read | Windows needs the socket handle closed, not only shut down |
