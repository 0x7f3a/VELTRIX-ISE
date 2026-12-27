"""Logging, credential redaction and the audit log.

* Application log: ``<home>/logs/veltrix.log`` (rotating, 1 MB x 3).
* Audit log: ``<home>/logs/audit.log`` — one JSON object per line for security
  relevant actions (module start/stop, permission decisions, subprocess runs).
* A :class:`BusLogHandler` forwards log records to the event bus so the GUI
  terminal panel and the CLI can show the same messages.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from veltrix.core.events import EventBus
from veltrix.core.schemas import utc_now

__all__ = ["AuditLogger", "BusLogHandler", "redact", "setup_logging"]

_SENSITIVE = re.compile(
    r"(?i)\b(password|passwd|pwd|token|secret|api[_-]?key|authorization|cookie)\b"
    r"(\s*[:=]\s*|\s+)([^\s,;\"']+)"
)


def redact(text: str) -> str:
    """Mask credential-shaped values in log text."""

    if not text:
        return ""
    return _SENSITIVE.sub(lambda m: f"{m.group(1)}{m.group(2)}<redacted>", text)


class BusLogHandler(logging.Handler):
    """Forward log records onto the event bus as ``log`` events."""

    def __init__(self, bus: EventBus) -> None:
        super().__init__()
        self._bus = bus
        self.setFormatter(logging.Formatter("%(message)s"))

    def emit(self, record: logging.LogRecord) -> None:  # noqa: D401 - logging API
        if getattr(record, "veltrix_no_bus", False):
            return
        try:
            message = redact(self.format(record))
            self._bus.emit(
                "log",
                message,
                source=record.name,
                level=record.levelname.lower(),
                logger=record.name,
            )
        except Exception:  # noqa: BLE001 - logging must never raise
            self.handleError(record)


def setup_logging(home: Path, *, verbose: bool = False, bus: EventBus | None = None) -> Path:
    """Configure the ``veltrix`` logger tree once and return the log file path.

    The root logger is left alone: engines (AURORA, NETFORGE, NEXUS) configure
    their own loggers and this platform only owns ``veltrix.*`` plus a
    dedicated ``veltrix.audit`` logger.
    """

    log_dir = home / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "veltrix.log"
    logger = logging.getLogger("veltrix")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    for handler in list(logger.handlers):
        if getattr(handler, "_veltrix_owned", False):
            logger.removeHandler(handler)
            try:
                handler.close()
            except Exception:  # noqa: BLE001 - closing a handler must not fail startup
                pass

    file_handler = RotatingFileHandler(
        log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    )
    file_handler._veltrix_owned = True  # type: ignore[attr-defined]
    logger.addHandler(file_handler)

    if verbose:
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        console._veltrix_owned = True  # type: ignore[attr-defined]
        logger.addHandler(console)

    if bus is not None:
        bus_handler = BusLogHandler(bus)
        bus_handler._veltrix_owned = True  # type: ignore[attr-defined]
        bus_handler.setLevel(logging.INFO)
        logger.addHandler(bus_handler)

    return log_file


class AuditLogger:
    """Append-only JSON-lines audit trail for security-relevant decisions."""

    def __init__(self, home: Path) -> None:
        self.path = home / "logs" / "audit.log"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record(self, action: str, *, allowed: bool = True, actor: str = "veltrix", **detail: Any) -> None:
        entry = {
            "ts": utc_now(),
            "action": action,
            "allowed": bool(allowed),
            "actor": actor,
            "detail": detail,
        }
        line = json.dumps(entry, ensure_ascii=False, default=str)
        with self._lock:
            try:
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            except OSError:  # pragma: no cover - logging must never break an action
                pass

    def entries(self, limit: int = 100) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:  # pragma: no cover
            return []
        out: list[dict[str, Any]] = []
        for line in lines[-limit:]:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out
