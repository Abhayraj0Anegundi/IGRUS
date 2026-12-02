"""Health checks. Each check is isolated so one failure cannot hide the others."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from .ai.ollama import AIError, OllamaClient

log = logging.getLogger(__name__)

OK = "ok"
WARNING = "warning"
ERROR = "error"
NOT_INSTALLED = "not installed"


@dataclass(frozen=True)
class Status:
    component: str
    state: str
    detail: str


def check_ai(client: OllamaClient, model: str) -> list[Status]:
    try:
        version = client.version()
        models = client.list_models()
    except AIError as exc:
        return [
            Status("Local AI runtime", ERROR, str(exc)),
            Status("Language model", ERROR, "Unknown while the runtime is unavailable."),
        ]
    runtime = Status("Local AI runtime", OK, f"Ollama {version} on this computer")
    if model in models:
        return [runtime, Status("Language model", OK, f"{model} is installed")]
    return [runtime, Status("Language model", ERROR, f"{model} is not installed")]


def safe_check(component: str, check: Callable[[], Status]) -> Status:
    try:
        return check()
    except Exception as exc:  # a broken check must not take down diagnostics
        log.exception("Health check %s failed", component)
        return Status(component, ERROR, f"Check failed: {exc}")


def not_installed_components() -> list[Status]:
    return [
        Status("Tool execution", OK, "Reminders, memory, opening apps, documents, project folders, system readings."),
    ]
