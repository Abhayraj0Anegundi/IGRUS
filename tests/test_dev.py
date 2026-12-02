"""Project analysis, Git with confirmation, GitHub with a stand-in. Temporary folders only."""

from __future__ import annotations

import json
import subprocess

import pytest

from igrus.core.tools import ToolError
from igrus.dev import git, project
from igrus.files.access import Access


@pytest.fixture(autouse=True)
def git_identity(monkeypatch):
    for key in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(key, "Test")
    for key in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(key, "test@example.invalid")


@pytest.fixture
def code(tmp_path):
    root = tmp_path / "weather-app"
    (root / "src").mkdir(parents=True)
    (root / "README.md").write_text("# Weather app\nShows the weather.\n", encoding="utf-8")
    (root / "requirements.txt").write_text("requests>=2\nflask\n# comment\n", encoding="utf-8")
    (root / "src" / "main.py").write_text(
        "def load(cities=[]):\n    try:\n        return eval(cities[0])\n    except:\n        pass  # TODO\n",
        encoding="utf-8")
    (root / "src" / "broken.py").write_text("def x(:\n", encoding="utf-8")
    (root / ".env").write_text("API_KEY=abcdef123456", encoding="utf-8")
    return root


def test_analysis_reports_structure_and_real_problems(code):
    result = project.analyse(Access(lambda: [str(code)]), code)
    assert result.dependencies == ["requests", "flask"] and result.entry_points == ["src/main.py"]
    text = "\n".join(result.problems)
    assert "src/broken.py:1: syntax error" in result.problems[0]
    for expected in ("mutable default", "bare 'except:'", "'eval' runs text as code", "no tests", "TODO", ".env"):
        assert expected in text
    assert "abcdef123456" not in text + result.headline() + json.dumps(project.explanation_messages(result, "x"))
    with pytest.raises(ToolError):
        project.analyse(Access(lambda: []), code)


def test_review_is_numbered_and_hides_keys(code):
    result = project.analyse(Access(lambda: [str(code)]), code)
    assert project.find_file(result, "main dot py").name == "main.py"
    messages, complete = project.review_messages(result, code / "src" / "main.py", "review")
    assert complete and "1: def load" in messages[0]["content"]


def test_git_round_trip_hooks_never_run_and_secrets_are_refused(code):
    git.init(code)
    marker = code.parent / "hook-ran"
    hook = code / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\necho ran > '{marker.as_posix()}'\n", encoding="utf-8", newline="\n")
    with pytest.raises(ToolError, match="password or key"):
        git.commit(code, "all", [p for _, p in git.changes(code)])
    (code / ".gitignore").write_text(".env\n", encoding="utf-8")
    shown = [p for _, p in git.changes(code)]
    (code / "late.txt").write_text("added after approval", encoding="utf-8")
    with pytest.raises(ToolError, match="changed since"):
        git.commit(code, "first", shown)
    result = git.commit(code, "first", [p for _, p in git.changes(code)])
    assert "Committed" in result and not marker.exists()
    assert git.log(code)[0][2] == "first" and git.changes(code) == [] and git.branch(code) == "main"
    assert "feature/x" in git.create_branch(code, "feature/x")
    for bad in ("-f", "a..b", "x y", "end/"):
        with pytest.raises(ToolError):
            git.create_branch(code, bad)
    with pytest.raises(ToolError, match="no GitHub remote"):
        git.push(code)


def test_push_goes_to_the_remote_and_hides_credentials(code, tmp_path):
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(bare)], check=True)
    (code / ".gitignore").write_text(".env\n", encoding="utf-8")
    git.init(code)
    git.commit(code, "first", [p for _, p in git.changes(code)])
    git.git(code, "remote", "add", "origin", str(bare))
    assert "Pushed 1 commits" in git.push(code)
    with pytest.raises(ToolError, match="nothing new"):
        git.push(code)
    git.git(code, "remote", "set-url", "origin", "https://user:token123@github.com/a/b.git")
    assert "token123" not in git.push_target(code)[0]


def test_github_lists_with_a_stand_in():
    calls = []

    def run(program, args, root=None):
        calls.append((program, args[:2]))
        return json.dumps([{"name": "demo", "visibility": "PRIVATE", "url": "https://github.com/x/demo"}])

    assert git.repositories(run)[0]["name"] == "demo" and calls == [("gh", ["repo", "list"])]


# ---- in the application ------------------------------------------------------


@pytest.fixture
def working(controller, code):
    (code / ".env").unlink()
    controller.dev.set_root(code)
    return controller, code


def done(controller, wait_for):
    wait_for(lambda: controller.cancel is None, 20)


def test_choosing_the_folder_is_the_permission(controller, code, wait_for):
    controller.send("analyse my project")
    assert controller.cards.get("project") is not None and controller.skills.access.folders() == []
    controller.dev.choose_folder = lambda: str(code)
    controller.cards.get("project").action_buttons[0].click()
    done(controller, wait_for)
    assert controller.cards.get("analysis") is not None
    assert "syntax error" in " ".join(controller.speech.said)


def test_nothing_changes_without_yes(working):
    controller, code = working
    controller.send("initialise git")
    controller.send("cancel")
    assert not (code / ".git").exists()
    controller.send("initialize git")
    controller.send("yes")
    assert (code / ".git").exists()
    controller.send("commit my changes with message first version")
    assert git.log(code) == [] and "first version" in controller.cards.get("git").notice.message
    controller.send("tell me about routing")  # moving on drops the request
    controller.send("yes")
    assert git.log(code) == []
    controller.send("commit my changes with message first version")
    controller.send("confirm")
    assert git.log(code)[0][2] == "first version"
    controller.send("show recent commits")
    assert "first version" in controller.speech.said[-1]


def test_failed_push_is_not_reported_as_success(working):
    controller, code = working
    git.init(code)
    controller.send("push my changes")
    assert "no GitHub remote" in controller.speech.said[-1]


def test_explain_and_review_use_the_model_with_project_data(working, wait_for, fake_ollama):
    controller, code = working
    controller.send("explain my project architecture")
    wait_for(lambda: fake_ollama.requests and controller.cancel is None, 20)
    assert "Shows the weather" in fake_ollama.requests[-1]["messages"][0]["content"]
    controller.send("review main.py")
    wait_for(lambda: len(fake_ollama.requests) == 2 and controller.cancel is None, 20)
    assert "ignore" in fake_ollama.requests[-1]["messages"][0]["content"]


def test_project_notes_are_separate_from_general_memory(working):
    controller, code = working
    controller.send("remember for this project that the API limit is 60 calls")
    controller.send("what do you remember about this project?")
    assert "60 calls" in controller.speech.said[-1]
    assert controller.assistant.store.memories() == []


def test_repositories_need_sign_in_and_say_so(controller, wait_for, monkeypatch):
    def signed_out():
        raise ToolError("You are not signed in to GitHub. In a terminal, run: gh auth login")

    monkeypatch.setattr(git, "repositories", signed_out)
    controller.send("show me my repositories")
    done(controller, wait_for)
    assert "gh auth login" in controller.cards.get("request").notice.message
