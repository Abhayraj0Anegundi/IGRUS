"""Git and GitHub through the installed `git` and `gh` programs.

Arguments are passed as a list, never through a shell. Repository hooks are disabled, and a
repository whose own settings name programs to run is refused. Nothing is ever forced or deleted. GitHub
sign-in stays inside `gh`; IGRUS never sees the token.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from ..core.tools import ToolError
from ..files.access import is_secret

_SAFE = ["-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false", "-c", "core.quotepath=false"]
# Settings in a repository's own config that make Git start another program.
_RUNS_PROGRAMS = re.compile(
    r"^(?:filter\..+\.(?:clean|smudge|process)|core\.(?:sshcommand|askpass|gitproxy|pager|editor|attributesfile)"
    r"|credential\.(?:.+\.)?helper|gpg\.(?:.+\.)?program|diff\.external|diff\..+\.(?:command|textconv)"
    r"|merge\..+\.driver|remote\..+\.(?:uploadpack|receivepack|vcs)|protocol\.(?:.+\.)?allow"
    r"|include\.path|includeif\..+\.path|extensions\.worktreeconfig)$", re.I)
_BRANCH = re.compile(r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,80}(?<![./])$")


def _run(program: str, args: list[str], cwd: Path | None = None, timeout: float = 60) -> str:
    executable = shutil.which(program)
    if not executable:
        raise ToolError(f"The {program} program is not installed.")
    try:
        done = subprocess.run(
            [executable, *args], cwd=cwd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolError(f"{program} could not run: {type(exc).__name__}.") from exc
    if done.returncode != 0:
        error = (done.stderr or done.stdout).decode("utf-8", errors="replace").strip()
        if program == "gh" and "auth login" in error:
            raise ToolError("You are not signed in to GitHub. In a terminal, run: gh auth login")
        raise ToolError(f"{program} reported: {error.splitlines()[-1][:200] if error else 'an error'}")
    return done.stdout.decode("utf-8", errors="replace")


def check_config(root: Path) -> None:
    """Reading the settings runs nothing. Anything else Git does might."""
    if not (root / ".git").exists():
        return
    names = _run("git", ["config", "--local", "--includes", "--name-only", "--list"], cwd=root).splitlines()
    risky = sorted({name for name in names if _RUNS_PROGRAMS.match(name)})
    if risky:
        raise ToolError(f"This repository's own settings can run programs ({risky[0]}), so I will not use Git "
                        "on it. Check its .git/config file.")


def git(root: Path, *args: str) -> str:
    check_config(root)
    return _run("git", [*_SAFE, *args], cwd=root)


def require_repository(root: Path) -> None:
    if not (root / ".git").exists():
        raise ToolError(f"{root.name} is not a Git repository yet. Say: initialise git.")
    check_config(root)


def init(root: Path) -> str:
    if (root / ".git").exists():
        raise ToolError("It is already a Git repository.")
    git(root, "init", "-b", "main")
    return f"Initialised a Git repository in {root.name}."


def changes(root: Path) -> list[tuple[str, str]]:
    """(status, path) for everything not yet committed."""
    require_repository(root)
    entries = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all").split("\0")
    found, skip = [], False
    for entry in entries:
        if skip:  # the old name of a rename
            skip = False
            continue
        if len(entry) > 3:
            found.append((entry[:2].strip(), entry[3:]))
            skip = entry[0] in "RC"
    return found


def branch(root: Path) -> str:
    require_repository(root)
    return git(root, "branch", "--show-current").strip() or "(no branch)"


def branches(root: Path) -> list[str]:
    require_repository(root)
    return [b.strip() for b in git(root, "branch", "--format=%(refname:short)").splitlines() if b.strip()]


def log(root: Path, count: int = 5) -> list[tuple[str, str, str]]:
    require_repository(root)
    try:
        text = git(root, "log", f"-{count}", "--date=short", "--format=%h%x1f%ad%x1f%s")
    except ToolError as exc:
        if "does not have any commits" in str(exc):
            return []
        raise
    return [tuple(line.split("\x1f")) for line in text.splitlines()]


def diff_summary(root: Path) -> str:
    require_repository(root)
    return git(root, "diff", "--stat", "--no-ext-diff", "--no-textconv").strip()


def create_branch(root: Path, name: str) -> str:
    require_repository(root)
    if not _BRANCH.match(name):
        raise ToolError("That is not a valid branch name.")
    git(root, "switch", "-c", name)
    return f"Created and switched to the branch {name}."


def secrets_among(paths: list[str]) -> list[str]:
    return [p for p in paths if is_secret(Path(p))]


def commit(root: Path, message: str, approved: list[str]) -> str:
    """Commit exactly the files that were shown for approval."""
    current = [p for _, p in changes(root)]
    if not current:
        raise ToolError("There is nothing to commit.")
    if sorted(current) != sorted(approved):
        raise ToolError("The files changed since I showed them. Ask me to commit again.")
    blocked = secrets_among(current)
    if blocked:
        raise ToolError(f"I will not commit {', '.join(blocked[:3])}: it looks like a password or key file.")
    message = " ".join(message.split())[:200]
    if not message:
        raise ToolError("A commit needs a message.")
    git(root, "add", "-A")
    git(root, "commit", "-m", message)
    return f"Committed {len(current)} files as {git(root, 'rev-parse', '--short', 'HEAD').strip()}."


def push_target(root: Path) -> tuple[str, str, list[str]]:
    """(remote address, branch, subjects of commits that would be sent)."""
    require_repository(root)
    remotes = git(root, "remote").split()
    if not remotes:
        raise ToolError("This repository has no GitHub remote yet.")
    remote = "origin" if "origin" in remotes else remotes[0]
    address = re.sub(r"//[^/@]+@", "//", git(root, "remote", "get-url", remote).strip())  # hide credentials
    name = branch(root)
    try:
        outgoing = git(root, "log", f"{remote}/{name}..HEAD", "--format=%s").splitlines()
    except ToolError:
        outgoing = [s for _, _, s in log(root, 20)]
    return address, name, outgoing


def push(root: Path) -> str:
    _, name, outgoing = push_target(root)
    if not outgoing:
        raise ToolError("There is nothing new to push.")
    remotes = git(root, "remote").split()
    git(root, "push", "--set-upstream", "origin" if "origin" in remotes else remotes[0], name)  # never --force
    return f"Pushed {len(outgoing)} commits on {name}."


def pull(root: Path) -> str:
    require_repository(root)
    if changes(root):
        raise ToolError("Commit your changes first; I will not pull over uncommitted work.")
    git(root, "pull", "--ff-only")
    return "Pulled the latest changes."


# ---- GitHub -----------------------------------------------------------------


def gh_json(args: list[str], root: Path | None = None, run: Callable = _run) -> list[dict]:
    try:
        data = json.loads(run("gh", args, root) or "[]")
    except ValueError as exc:
        raise ToolError("GitHub sent something I could not read.") from exc
    return data if isinstance(data, list) else [data]


def repositories(run: Callable = _run) -> list[dict]:
    return gh_json(["repo", "list", "--limit", "20", "--json", "name,description,visibility,url,updatedAt"], run=run)


def issues(root: Path, run: Callable = _run) -> list[dict]:
    require_repository(root)
    return gh_json(["issue", "list", "--limit", "15", "--json", "number,title,url,state"], root, run)


def pull_requests(root: Path, run: Callable = _run) -> list[dict]:
    require_repository(root)
    return gh_json(["pr", "list", "--limit", "15", "--json", "number,title,url,state,headRefName"], root, run)


def create_repository(root: Path, name: str, run: Callable = _run) -> str:
    """Always private. Does not upload anything: pushing is a separate, confirmed step."""
    require_repository(root)
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", name):
        raise ToolError("Use letters, numbers, dots or dashes for the repository name.")
    address = run("gh", ["repo", "create", name, "--private", "--source", ".", "--remote", "origin"], root).strip()
    return f"Created the private repository {name}. Nothing has been uploaded yet. {address}".strip()


def create_pull_request(root: Path, title: str, run: Callable = _run) -> str:
    require_repository(root)
    title = " ".join(title.split())[:200]
    if not title:
        raise ToolError("A pull request needs a title.")
    address = run("gh", ["pr", "create", "--title", title, "--body", "Opened with IGRUS."], root).strip()
    return f"Opened the pull request. {address}"
