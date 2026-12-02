# Testing

## Automated tests
```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Dev
& "$env:LOCALAPPDATA\IGRUS\venv\Scripts\python.exe" -m pytest
```
Stand-ins for the model, speech, microphone, desktop and browser; temporary folders; no internet. A few use
real Windows text recognition and real Git. **A pass here says nothing about your voice or your desktop.**

## End-to-end check
```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1 -Quit
& "$env:LOCALAPPDATA\IGRUS\venv\Scripts\python.exe" tests\system_check.py
```
Real recognition, model and internet with computer-generated voices, off screen, in temporary folders. It
needs Ollama and the voice models, **opens and closes Calculator** and unloads the model at the end. It does
not use the microphone, play sound, or click or type on the real desktop.

## Needs a person
See [docs/MANUAL_VERIFICATION.md](docs/MANUAL_VERIFICATION.md). Results so far:
[docs/TEST_REPORT.md](docs/TEST_REPORT.md).
