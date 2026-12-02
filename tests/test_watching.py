"""Playing a video the user asks to see. No browser, model or internet is used for real."""

from __future__ import annotations

import pytest

from igrus.online import watching

VIDEO = "https://www.youtube.com/watch?v=abcdefghijk"


@pytest.mark.parametrize("said", [
    "No, I want you to open it in YT and show me. I don't want you to give me a thing where I have to go and "
    "click on watch. I want you to open it for me.",
    "No, like open it on some web page and show me like the highlight, the video of the highlights",
    "Yeah, can you show me the highlights of today's Grand Prix of F1 today's, yeah please.",
    "play lofi music on youtube", "watch the Dune trailer", "open youtube and play Believer",
])
def test_these_ask_to_watch(said):
    assert watching.wants_to_watch(said)


@pytest.mark.parametrize("said", [
    "open youtube", "open yt for me", "play the video", "how do I open a video on youtube", "don't play that song",
    "close the youtube tab", "search youtube for cats", "open my videos folder", "open youtube music",
    "what are the highlights of the budget",
])
def test_these_do_not(said):
    assert not watching.wants_to_watch(said)


def test_it_is_worked_out_from_earlier_and_the_video_opens(controller, wait_for, fake_ollama):
    opened, asked = [], []
    controller.open_url = lambda link: opened.append(link) or True
    controller.fetch_top_video = lambda words: asked.append(words) or VIDEO
    controller.conversation.add("user", "show me the highlights of the Qatar Grand Prix")
    fake_ollama.reply = ['{"query":"2026 Qatar Grand Prix race highlights"}']
    controller.send("No, I want you to open it in YT and show me")
    wait_for(lambda: opened, 20)
    assert opened == [VIDEO] and asked == ["2026 Qatar Grand Prix race highlights"]
    assert "Qatar" in fake_ollama.requests[-1]["messages"][1]["content"]


def test_without_a_video_the_results_page_opens_and_says_so(controller, wait_for, fake_ollama):
    opened = []
    controller.open_url = lambda link: opened.append(link) or True
    controller.send("play lofi music on youtube")
    wait_for(lambda: opened, 20)
    assert opened == ["https://www.youtube.com/results?search_query=lofi+music"] and fake_ollama.requests == []
    assert "could not pick" in controller.conversation.history[-1]["content"]


def test_only_a_proper_video_id_is_taken():
    page = b'x"adSlotRenderer":{"videoId":"ADADADADADA"} "videoRenderer":{"videoId":"abcdefghijk","t":1}'
    assert watching.top_video("x", lambda url: page) == VIDEO
    assert watching.top_video("x", lambda url: b"nothing here") is None

    def broken(url):
        raise OSError("offline")

    assert watching.top_video("x", broken) is None


def test_the_other_page_layout_is_understood():
    page = (b'"lockupViewModel":{"contentId":"PLplaylist1","contentType":"LOCKUP_CONTENT_TYPE_PLAYLIST"} '
            b'"lockupViewModel":{"contentImage":{},"contentId":"abcdefghijk","contentType":"LOCKUP_CONTENT_TYPE_VIDEO"}')
    assert watching.top_video("x", lambda url: page) == VIDEO


def test_yeah_show_it_goes_back_to_the_video(controller, wait_for, fake_ollama):
    opened = []
    controller.open_url = lambda link: opened.append(link) or True
    controller.send("play lofi music on youtube")
    wait_for(lambda: len(opened) == 1, 20)
    controller.fetch_top_video = lambda words: VIDEO
    controller.send("Yeah, show it")
    wait_for(lambda: len(opened) == 2, 20)
    assert opened[1] == VIDEO and fake_ollama.requests == []


@pytest.mark.parametrize("said", ["show it to my teacher tomorrow", "don't show it", "open it with word"])
def test_not_every_it_means_the_video(said):
    assert not watching.asks_again(said)
