"""A folder shortcut (junction) inside an allowed folder must not lead file actions outside it."""

from __future__ import annotations

import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows junctions")


@pytest.fixture
def folders(controller, tmp_path):
    allowed, outside = tmp_path / "allowed", tmp_path / "outside"
    allowed.mkdir()
    outside.mkdir()
    (allowed / "mine.txt").write_text("mine")
    (outside / "private.txt").write_text("private")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(allowed / "shortcut"), str(outside)], check=True,
                   capture_output=True)
    controller.skills.access.once.add(str(allowed))
    return allowed, outside


def last(controller):
    return controller.conversation.history[-1]["content"]


@pytest.mark.parametrize("said", [
    "delete private.txt", "rename private.txt to other", "add hello to private.txt",
    "move mine.txt to shortcut", "copy mine.txt to the shortcut folder",
    "create a file called planted in shortcut",
])
def test_nothing_outside_is_touched_or_offered(controller, folders, said):
    allowed, outside = folders
    controller.send(said)
    assert controller.hands.pending is None, last(controller)
    assert sorted(p.name for p in outside.iterdir()) == ["private.txt"]
    assert (outside / "private.txt").read_text() == "private"


def test_documents_search_does_not_follow_it(controller, folders):
    from igrus.files import documents

    found = documents.search(controller.skills.access, "private")
    assert not any(match.path.name == "private.txt" for match in found[0])
