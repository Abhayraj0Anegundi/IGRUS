"""Minimal client for a local Ollama server (standard library only).

Blocking by design: callers run it on a worker thread.
"""

from __future__ import annotations

import http.client
import json
import logging
import socket
import threading
from collections.abc import Callable
from urllib.parse import urlsplit

from ..config import is_loopback_url

log = logging.getLogger(__name__)


class AIError(Exception):
    """A failure with a message that is safe to show to the user."""


class AIUnavailable(AIError):
    pass


class ModelMissing(AIError):
    pass


class GPUFailure(AIError):
    pass


class Cancelled(Exception):
    pass


class CancelToken:
    """Cancels a request even while it is blocked waiting for the server."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def attach(self, sock: socket.socket | None) -> None:
        with self._lock:
            self._sock = sock
        if self.cancelled:
            self._shutdown()

    def cancel(self) -> None:
        self._event.set()
        self._shutdown()

    def _shutdown(self) -> None:
        with self._lock:
            sock, self._sock = self._sock, None
        if sock is None:
            return
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        # On Windows shutdown() does not wake a blocked read; closing the handle does.
        # socket.close() alone is deferred while http.client holds a file object on it.
        try:
            handle = sock.detach()
            if handle >= 0:
                socket.close(handle)
        except OSError:
            pass


def _classify(message: str) -> AIError:
    lowered = message.lower()
    if "cuda" in lowered or "vulkan" in lowered or "gpu" in lowered:
        return GPUFailure("The model could not run on the GPU. Updating the NVIDIA driver usually fixes this.")
    if "not found" in lowered and "model" in lowered:
        return ModelMissing("The selected model is not installed.")
    if "memory" in lowered:
        return AIError("There is not enough free memory to load the model. Close some apps or pick a smaller model.")
    return AIError(f"The local AI runtime reported an error: {message[:200]}")


class OllamaClient:
    def __init__(self, url: str, timeout: float = 5.0, generate_timeout: float = 240.0) -> None:
        if not is_loopback_url(url):
            raise ValueError("IGRUS only talks to an AI server on this computer")
        parts = urlsplit(url)
        self.host = parts.hostname or "127.0.0.1"
        self.port = parts.port or 11434
        self.timeout = timeout
        self.generate_timeout = generate_timeout  # max silence while loading/generating

    def _connect(self, timeout: float) -> http.client.HTTPConnection:
        return http.client.HTTPConnection(self.host, self.port, timeout=timeout)

    def _get_json(self, path: str) -> dict:
        conn = self._connect(self.timeout)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            body = response.read()
            if response.status != 200:
                raise AIError(f"The local AI runtime answered with HTTP {response.status}.")
            return json.loads(body)
        except (OSError, http.client.HTTPException) as exc:
            raise AIUnavailable("The local AI runtime (Ollama) is not reachable.") from exc
        except ValueError as exc:
            raise AIError("The local AI runtime sent an unreadable answer.") from exc
        finally:
            conn.close()

    def version(self) -> str:
        return str(self._get_json("/api/version").get("version", "unknown"))

    def list_models(self) -> list[str]:
        """Installed local models. Ollama's cloud-hosted entries are excluded."""
        models = self._get_json("/api/tags").get("models", [])
        return sorted(
            m["name"]
            for m in models
            if not m.get("remote_host") and not m.get("remote_model") and not m["name"].endswith("cloud")
        )

    def chat_stream(
        self,
        model: str,
        messages: list[dict],
        on_token: Callable[[str], None],
        cancel: CancelToken,
        options: dict | None = None,
        keep_alive: str = "10m",
        response_format: dict | None = None,
    ) -> str:
        """Stream a reply, calling on_token for each piece. Returns the full text."""
        body = {
            "model": model,
            "messages": messages,
            "stream": True,
            "options": options or {},
            "keep_alive": keep_alive,
        }
        if response_format:
            body["format"] = response_format  # constrain the reply to a JSON schema
        payload = json.dumps(body).encode()
        conn = self._connect(self.timeout)
        pieces: list[str] = []
        finished = False
        try:
            try:
                conn.connect()
            except OSError as exc:
                raise AIUnavailable("The local AI runtime (Ollama) is not reachable.") from exc
            conn.sock.settimeout(self.generate_timeout)
            cancel.attach(conn.sock)
            if cancel.cancelled:
                raise Cancelled
            conn.request("POST", "/api/chat", body=payload, headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raw = response.read().decode(errors="replace")
                try:
                    raw = json.loads(raw).get("error", raw)
                except ValueError:
                    pass
                if response.status == 404:
                    raise ModelMissing(f"The model '{model}' is not installed.")
                raise _classify(str(raw))
            for line in response:
                if cancel.cancelled:
                    raise Cancelled
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if "error" in chunk:
                    raise _classify(str(chunk["error"]))
                piece = chunk.get("message", {}).get("content", "")
                if piece:
                    pieces.append(piece)
                    on_token(piece)
                if chunk.get("done"):
                    finished = True
                    break
        except TimeoutError as exc:
            if cancel.cancelled:
                raise Cancelled from exc
            raise AIError("The local model took too long to respond.") from exc
        except (OSError, http.client.HTTPException, ValueError) as exc:
            if cancel.cancelled:
                raise Cancelled from exc
            log.warning("Chat connection failed: %s", exc)
            raise AIUnavailable("Lost the connection to the local AI runtime.") from exc
        finally:
            cancel.attach(None)
            conn.close()
        if cancel.cancelled:
            raise Cancelled
        if not finished:
            raise AIUnavailable("The local AI runtime stopped before finishing the reply.")
        return "".join(pieces)
