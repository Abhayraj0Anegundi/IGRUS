"""Configuration, redaction, history, context building and the AI client."""

from __future__ import annotations

import threading
import time

import pytest

from igrus import diagnostics
from igrus.ai.conversation import Conversation
from igrus.ai.ollama import (
    AIError, AIUnavailable, Cancelled, CancelToken, GPUFailure, ModelMissing, OllamaClient,
)
from igrus.config import Settings, load_settings, save_settings, settings_path
from igrus.memory.store import HistoryStore
from igrus.platform_win import parse_hotkey
from igrus.redact import redact

ASK = [{"role": "user", "content": "hi"}]


def test_activation_phrases_are_exact():
    from igrus import ACTIVATION_RESPONSE, WAKE_PHRASE

    assert WAKE_PHRASE == "Rise, IGRUS."
    assert ACTIVATION_RESPONSE == "At your service, master."


def test_settings_round_trip_and_broken_file_is_preserved():
    save_settings(Settings(model="phi3:latest"))
    assert load_settings()[0].model == "phi3:latest"
    settings_path().write_text("{broken", encoding="utf-8")
    settings, problem = load_settings()
    assert settings.model == Settings().model and problem
    assert settings_path().read_text(encoding="utf-8") == "{broken"


@pytest.mark.parametrize("url", [
    "http://example.com:11434", "https://127.0.0.1:11434", "http://127.0.0.1.evil.com", "ftp://localhost",
])
def test_remote_ai_server_is_refused(url):
    assert Settings(ollama_url=url).validate().ollama_url == Settings().ollama_url
    with pytest.raises(ValueError):
        OllamaClient(url)


def test_settings_wrong_types_fall_back():
    settings = Settings(context_tokens="big", voice_rate=99, compute="quantum").validate()
    assert (settings.context_tokens, settings.voice_rate, settings.compute) == (4096, 10, "auto")


@pytest.mark.parametrize("secret", [
    "my password is hunter2", "api_key=abc123def", "ghp_" + "a" * 36, "sk-" + "b" * 40,
])
def test_secrets_are_redacted(secret):
    cleaned = redact(secret)
    assert "[redacted]" in cleaned
    assert "hunter2" not in cleaned and "abc123def" not in cleaned


def test_history_persists_across_restarts_and_never_stores_secrets(tmp_path):
    path = tmp_path / "h.db"
    store = HistoryStore(path)
    store.add("user", "the password is swordfish")
    store.add("assistant", "Noted.")
    store.close()
    reopened = HistoryStore(path)
    assert [m["role"] for m in reopened.recent()] == ["user", "assistant"]
    assert "swordfish" not in reopened.recent()[0]["content"]
    reopened.check()
    reopened.clear()
    assert reopened.count() == 0
    reopened.close()


def test_context_drops_oldest_turns_but_keeps_newest():
    conversation = Conversation(Settings(context_tokens=1024, max_reply_tokens=128))
    for i in range(40):
        conversation.add("user", f"question {i} " + "x" * 200)
        conversation.add("assistant", f"answer {i} " + "y" * 200)
    messages = conversation.build_messages()
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    assert messages[-1]["content"].startswith("answer 39")
    assert len(messages) < 20


@pytest.mark.parametrize("spec", ["i", "ctrl+", "hyper+i", "ctrl+f13"])
def test_bad_hotkeys_rejected(spec):
    with pytest.raises(ValueError):
        parse_hotkey(spec)


def test_hotkey_parsing():
    assert parse_hotkey("Ctrl+Alt+I") == (0x3, ord("I"))


def test_streaming_reply(fake_ollama):
    pieces = []
    reply = OllamaClient(fake_ollama.url).chat_stream("llama3.1:8b", ASK, pieces.append, CancelToken())
    assert reply == "Hello, master." and pieces == ["Hello", ", master."]


@pytest.mark.parametrize("mode,error", [
    ("gpu_crash", GPUFailure), ("truncated", AIUnavailable), ("http_error", AIError),
])
def test_runtime_failures_are_reported(fake_ollama, mode, error):
    fake_ollama.mode = mode
    with pytest.raises(error):
        OllamaClient(fake_ollama.url).chat_stream("m", ASK, lambda p: None, CancelToken())


def test_unreachable_runtime():
    client = OllamaClient("http://127.0.0.1:9", timeout=0.5, generate_timeout=0.5)
    with pytest.raises(AIUnavailable):
        client.version()
    with pytest.raises(AIUnavailable):
        client.chat_stream("m", ASK, lambda p: None, CancelToken())
    assert diagnostics.check_ai(client, "m")[0].state == diagnostics.ERROR


def test_silent_model_times_out(fake_ollama):
    fake_ollama.mode = "hang"
    with pytest.raises(AIError, match="too long"):
        OllamaClient(fake_ollama.url, generate_timeout=0.3).chat_stream("m", ASK, lambda p: None, CancelToken())


def test_cancel_interrupts_a_blocked_request(fake_ollama):
    fake_ollama.mode = "hang"
    token = CancelToken()
    threading.Timer(0.2, token.cancel).start()
    started = time.monotonic()
    with pytest.raises(Cancelled):
        OllamaClient(fake_ollama.url).chat_stream("m", ASK, lambda p: None, token)
    assert time.monotonic() - started < 3


def test_cloud_models_are_hidden(fake_ollama):
    fake_ollama.models = [
        {"name": "local:7b"}, {"name": "big:cloud"}, {"name": "x:1b", "remote_host": "https://ollama.com"},
    ]
    assert OllamaClient(fake_ollama.url).list_models() == ["local:7b"]


def test_missing_model_is_diagnosed(fake_ollama):
    runtime, model = diagnostics.check_ai(OllamaClient(fake_ollama.url), "absent:1b")
    assert runtime.state == diagnostics.OK and model.state == diagnostics.ERROR


def test_model_missing_http_404(monkeypatch, fake_ollama):
    fake_ollama.server.RequestHandlerClass.do_POST = lambda self: (self.rfile.read(
        int(self.headers["Content-Length"])), self._send(404, b'{"error":"model not found"}'))
    with pytest.raises(ModelMissing):
        OllamaClient(fake_ollama.url).chat_stream("nope", ASK, lambda p: None, CancelToken())


def test_broken_health_check_is_contained():
    def explode():
        raise RuntimeError("boom")

    assert diagnostics.safe_check("X", explode).state == diagnostics.ERROR
