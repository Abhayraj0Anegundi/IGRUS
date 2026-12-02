"""Shared fixtures. Tests use a fake AI server and temporary folders only."""

from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("IGRUS_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("IGRUS_YOUTUBE_API_KEY", raising=False)  # never use a real key in tests


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


@pytest.fixture
def wait_for(qapp):
    def wait(condition, timeout: float = 5.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            qapp.processEvents()
            if condition():
                return
            time.sleep(0.005)
        raise AssertionError("condition was not met in time")

    return wait


class FakeOllama:
    def __init__(self) -> None:
        self.models = [{"name": "llama3.1:8b"}]
        # ok, gpu_crash, cpu_only_ok, empty, truncated, hang, http_error
        self.mode = "ok"
        self.reply = ["Hello", ", master."]
        self.requests: list[dict] = []
        self.release = threading.Event()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, status: int, body: bytes):
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/version":
                    self._send(200, b'{"version":"fake"}')
                else:
                    self._send(200, json.dumps({"models": fake.models}).encode())

            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(request)
                gpu = request["options"].get("num_gpu") != 0
                if fake.mode == "gpu_crash" or (fake.mode == "cpu_only_ok" and gpu):
                    self._send(500, b'{"error":"CUDA error: device kernel image is invalid"}')
                    return
                if fake.mode == "http_error":
                    self._send(500, b'{"error":"something odd"}')
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                if fake.mode == "hang":
                    fake.release.wait(10)
                    return
                pieces = [] if fake.mode == "empty" else fake.reply
                for piece in pieces:
                    self.wfile.write(json.dumps({"message": {"content": piece}, "done": False}).encode() + b"\n")
                    self.wfile.flush()
                if fake.mode != "truncated":
                    self.wfile.write(b'{"message":{"content":""},"done":true}\n')

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake_ollama():
    server = FakeOllama()
    yield server
    server.close()


class FakeSpeech:
    def __init__(self) -> None:
        self.said: list[str] = []
        self.stopped = 0
        self.last_error = None
        self.ready = False

    def say(self, text, done=None):
        self.said.append(text)
        self.pending_done = done
        return True

    def when_done(self, done):
        self.pending_done = done
        return True

    def stop(self):
        self.stopped += 1

    def reset(self):
        self.last_error = None

    def shutdown(self):
        pass


@pytest.fixture
def controller(qapp, fake_ollama, tmp_path):
    from igrus.ai.ollama import OllamaClient
    from igrus.assist.store import PersonalStore
    from igrus.config import Settings
    from igrus.controller import Controller
    from igrus.memory.store import HistoryStore

    settings = Settings(ollama_url=fake_ollama.url, smart_intent=False)
    item = Controller(
        settings, HistoryStore(tmp_path / "test.db"), OllamaClient(fake_ollama.url), FakeSpeech(),
        persist_settings=lambda s: None, personal=PersonalStore(tmp_path / "test.db"),
    )

    def no_launch(target):
        raise AssertionError("a test tried to open a real program")

    item.assistant.launch = no_launch

    class NoDesktop:  # a test must never press keys, click, close or delete on the real computer
        def __getattr__(self, name):
            raise AssertionError(f"a test tried to use the real desktop: {name}")

    item.jobs.inline = True  # test_jobs.py tests the threaded behaviour
    item.hands.system = NoDesktop()
    item.hands.web = NoDesktop()
    item.skills.opener = no_launch
    item.dev.choose_folder = lambda: ""
    item.skills.workspace_base = tmp_path / "workspaces"
    item.assistant.list_apps = lambda: []
    item.assistant.apps = []

    went_online: list = []

    def no_network(*args):
        went_online.append(args)
        raise AssertionError("a test tried to use the internet")

    item.fetch_news = no_network
    item.fetch_market = item.fetch_series = no_network
    item.fetch_search = item.fetch_weather = no_network
    item.fetch_image = no_network
    item.fetch_videos = item.fetch_thumbnail = no_network

    def no_article(url):
        from igrus.core.tools import ToolError

        raise ToolError("not available in tests")

    item.fetch_article = no_article
    item.open_url = lambda link: True
    item.fetch_top_video = lambda words: None
    item.settings.research_in_browser = False

    def no_browser(query):
        raise AssertionError("a test tried to research in the real browser")

    item.read_research = no_browser
    yield item
    item.shutdown()
    qapp.processEvents()
    assert not went_online, f"this test tried to use the internet: {went_online}"
