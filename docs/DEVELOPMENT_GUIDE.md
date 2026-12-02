# Development guide

## Set up and run
```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Dev
& "$env:LOCALAPPDATA\IGRUS\venv\Scripts\python.exe" -m pytest
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

## Where things are
| Folder or file | What |
|---|---|
| `igrus/app.py` | Entry point: builds the objects and starts the event loop |
| `igrus/controller.py` | Conversation flow and the glue between parts |
| `igrus/skills.py` | Documents, workspaces, system readings, follow-ups |
| `igrus/assist/` | Memory, reminders, opening apps |
| `igrus/core/` | Tool registry, background jobs, confirmations, multi-step tasks |
| `igrus/files/` | Permission check, search, text extraction |
| `igrus/system/` | Readings and workspace creation |
| `igrus/ai/` | Model client, instructions, tool router |
| `igrus/online/` | News, market, weather, search |
| `igrus/voice/` | Listener and voice processes |
| `igrus/ui/` | Windows and cards |

## Add a tool (example)
1. Write a plain function in its own module; raise `ToolError` with a message the user can read.
2. Register it in `Skills.__init__` with its argument types, permission and time limit.
3. Decide how a sentence reaches it, and add **both** a test that it triggers and tests of similar
   sentences that must **not** trigger it.
4. Run it with `self.registry.run(name, arguments)`; never call the function around the registry.

## Rules
Touch widgets only on the main thread. Never run text from the user, the model, files or the web as a
command. Every file read goes through `Access.check`. A fixed bug gets a test first.

## Style of change
Small commits, tests passing, documents updated when behaviour changes.
