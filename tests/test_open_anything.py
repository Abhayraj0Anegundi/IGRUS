"""Opening apps and websites by name. No real program or browser is started."""

from __future__ import annotations

import pytest

from igrus.assist import apps, sites
from igrus.core import chains


@pytest.fixture
def seen(controller):
    links, launched = [], []
    controller.open_url = lambda link: links.append(link) or True
    controller.assistant.apps = [apps.Target("Google Chrome", "app", "Chrome")]
    controller.assistant.launch = lambda target: launched.append(target.name)
    return links, launched


@pytest.mark.parametrize("said, address", [
    ("Open yt", "https://www.youtube.com"),
    ("can you open you tube for me", "https://www.youtube.com"),
    ("open gmail", "https://mail.google.com"),
    ("go to github", "https://github.com"),
    ("open python dot org", "https://python.org"),
    ("open yt and search for robot arms", "https://www.youtube.com/results?search_query=robot+arms"),
    ("open photoshop", "https://www.google.com/search?q=photoshop"),
])
def test_websites_open_at_once(controller, seen, said, address):
    controller.send(said)
    assert seen == ([address], []) and controller.cards.get("permission") is None


def test_apps_open_without_a_question(controller, seen):
    controller.send("open chrome")
    assert seen == ([], ["Google Chrome"])


@pytest.mark.parametrize("said", [
    "how do I open youtube", "do not open youtube", "open the second one", "open notes.txt", "go to sleep",
    "open my diary",
])
def test_must_not_open_anything(controller, seen, wait_for, said):
    controller.send(said)
    wait_for(lambda: controller.cancel is None, 20)
    assert seen == ([], [])


def test_only_web_addresses_are_built():
    assert sites.find("javascript:alert(1)") is None and sites.find("file:///c:/x.com") is None
    assert chains.split("open youtube and search for cats") is None
