"""Slow work off the interface thread.

The work runs on a daemon thread and must not touch widgets. Its result comes back through a Qt
signal, so `then` runs on the interface thread. A job that takes too long, or that the user has
moved on from, is ignored when it finishes.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from .tools import ToolError

log = logging.getLogger(__name__)


class Jobs(QObject):
    _finished = Signal(int, object, object)  # job number, result, error message

    def __init__(self) -> None:
        super().__init__()
        self.inline = False  # tests of other things run the work at once
        self._number = 0
        self._waiting: dict[int, tuple[Callable, Callable]] = {}
        self._finished.connect(self._deliver)

    @property
    def active(self) -> int:
        return len(self._waiting)

    def start(self, work: Callable[[], object], done: Callable[[object], None], failed: Callable[[str], None],
              timeout: float = 60.0) -> int:
        self._number += 1
        number = self._number
        self._waiting[number] = (done, failed)

        def run() -> None:
            result, error = None, None
            try:
                result = work()
            except (ToolError, OSError) as exc:
                error = str(exc)
            except Exception:
                log.exception("A background job failed")
                error = "Something went wrong. See the log."
            try:
                self._finished.emit(number, result, error)
            except RuntimeError:  # the application is closing
                pass

        if self.inline:
            run()
            return number
        QTimer.singleShot(int(timeout * 1000), self, lambda: self._time_out(number))
        threading.Thread(target=run, name=f"job-{number}", daemon=True).start()
        return number

    def cancel(self, number: int) -> None:
        """Its result will be ignored. Work already handed to Windows or Git cannot be taken back."""
        self._waiting.pop(number, None)

    def cancel_all(self) -> None:
        self._waiting.clear()

    def _time_out(self, number: int) -> None:
        callbacks = self._waiting.pop(number, None)
        if callbacks:
            callbacks[1]("That took too long, so I stopped waiting. Check whether it happened before trying again.")

    def _deliver(self, number: int, result: object, error: object) -> None:
        callbacks = self._waiting.pop(number, None)
        if not callbacks:
            return  # cancelled or timed out
        done, failed = callbacks
        if error is not None:
            failed(str(error))
            return
        done(result)
