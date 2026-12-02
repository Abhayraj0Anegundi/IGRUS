"""The tool registry: the only way a tool gets run.

A tool says what it is called, which arguments it takes, what permission it needs and how long
it may run. The registry checks the arguments, enforces the time limit and logs the outcome.
Nothing here executes text as a command.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

PERMISSIONS = ("none", "folder", "approval")  # approval: the user sees the plan and agrees first


class ToolError(Exception):
    """A failure with a message that is safe to show to the user."""


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    spoken: str = ""
    data: object = None
    error: str = ""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    arguments: dict[str, type]  # every argument is required and has exactly this type
    run: Callable[..., object]  # keyword arguments plus cancel: threading.Event
    permission: str = "none"
    timeout_seconds: float = 30.0


@dataclass
class Registry:
    record: Callable[[str, str, str], None] = lambda action, target, result: None
    tools: dict[str, Tool] = field(default_factory=dict)

    def register(self, tool: Tool) -> None:
        if tool.name in self.tools:
            raise ValueError(f"duplicate tool: {tool.name}")
        if tool.permission not in PERMISSIONS:
            raise ValueError(f"unknown permission: {tool.permission}")
        self.tools[tool.name] = tool

    def validate(self, name: str, arguments: dict) -> Tool:
        tool = self.tools.get(name)
        if tool is None:
            raise ToolError(f"There is no tool called {name}.")
        if set(arguments) != set(tool.arguments):
            raise ToolError(f"{name} needs exactly these inputs: {', '.join(tool.arguments) or 'none'}.")
        for key, kind in tool.arguments.items():
            if not isinstance(arguments[key], kind):
                raise ToolError(f"{name}: {key} has the wrong type.")
        return tool

    def run(self, name: str, arguments: dict, cancel: threading.Event | None = None) -> ToolResult:
        """Blocking: call from a worker thread. Never raises."""
        cancel = cancel or threading.Event()
        try:
            tool = self.validate(name, arguments)
        except ToolError as exc:
            return ToolResult(False, error=str(exc))
        box: list = []

        def work() -> None:
            try:
                box.append(ToolResult(True, data=tool.run(**arguments, cancel=cancel)))
            except ToolError as exc:
                box.append(ToolResult(False, error=str(exc)))
            except Exception as exc:  # a tool must never take the application down
                log.exception("Tool %s failed", name)
                box.append(ToolResult(False, error=f"{name} failed: {type(exc).__name__}."))

        thread = threading.Thread(target=work, name=f"tool-{name}", daemon=True)
        thread.start()
        thread.join(tool.timeout_seconds)
        if thread.is_alive():
            cancel.set()  # tools check this between steps
            result = ToolResult(False, error=f"{name} took longer than {tool.timeout_seconds:.0f} seconds.")
        else:
            result = box[0]
        self.record("tool", name, "ok" if result.ok else result.error[:120])
        return result
