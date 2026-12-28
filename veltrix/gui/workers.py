"""Background worker for long-running module operations."""

from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

__all__ = ["FunctionWorker"]


class FunctionWorker(QThread):
    """Run a callable in a QThread and emit its result or error text."""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, function: Callable[[], Any], parent: Any = None) -> None:
        super().__init__(parent)
        self._function = function

    def run(self) -> None:  # noqa: D401 - QThread API
        try:
            result = self._function()
        except Exception as exc:  # noqa: BLE001 - delivered to the UI as an error
            detail = f"{type(exc).__name__}: {exc}"
            tb = traceback.format_exc(limit=4)
            self.failed.emit(f"{detail}\n{tb}")
            return
        self.succeeded.emit(result)
