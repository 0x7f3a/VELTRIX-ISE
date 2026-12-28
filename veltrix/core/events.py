"""Thread-safe in-process event bus.

Core services, module adapters and the GUI communicate through events instead
of importing each other. Subscribers receive :class:`~veltrix.core.schemas.Event`
objects; a callback exception is logged and never breaks the publisher.
"""

from __future__ import annotations

import logging
import threading
from collections import deque
from typing import Callable, Iterable

from veltrix.core.schemas import Event

__all__ = ["EventBus", "EVENT_TYPES"]

log = logging.getLogger("veltrix.events")

#: Event types used by the platform. Adapters may publish module-scoped types
#: such as ``module.output``.
EVENT_TYPES: tuple[str, ...] = (
    "app.started",
    "app.stopping",
    "module.state",
    "module.output",
    "module.audit",
    "investigation.created",
    "investigation.updated",
    "finding.created",
    "asset.created",
    "evidence.created",
    "relationship.created",
    "report.generated",
    "log",
)

Subscriber = Callable[[Event], None]


class EventBus:
    """Publish/subscribe bus with a bounded recent-event history."""

    def __init__(self, history: int = 500) -> None:
        self._subscribers: list[tuple[str, Subscriber]] = []
        self._history: deque[Event] = deque(maxlen=history)
        self._lock = threading.RLock()

    def subscribe(self, pattern: str, callback: Subscriber) -> Callable[[], None]:
        """Register *callback* for *pattern* (``"*"`` matches every event).

        Returns a function that removes the subscription.
        """

        entry = (pattern, callback)
        with self._lock:
            self._subscribers.append(entry)

        def unsubscribe() -> None:
            with self._lock:
                if entry in self._subscribers:
                    self._subscribers.remove(entry)

        return unsubscribe

    def publish(self, event: Event) -> Event:
        with self._lock:
            self._history.append(event)
            targets = [
                callback
                for pattern, callback in self._subscribers
                if pattern == "*" or pattern == event.type or event.type.startswith(pattern)
            ]
        for callback in targets:
            try:
                callback(event)
            except Exception:  # noqa: BLE001 - a subscriber must not break publishing
                log.exception("event subscriber failed for %s", event.type)
        return event

    def emit(
        self,
        event_type: str,
        message: str = "",
        *,
        source: str = "core",
        level: str = "info",
        **data: object,
    ) -> Event:
        return self.publish(
            Event(
                type=event_type,
                source=source,
                level=level,
                message=message,
                data=dict(data),
            )
        )

    def recent(self, limit: int = 50, types: Iterable[str] | None = None) -> list[Event]:
        wanted = set(types) if types is not None else None
        with self._lock:
            items = list(self._history)
        if wanted is not None:
            items = [event for event in items if event.type in wanted]
        return items[-limit:]

    def clear_history(self) -> None:
        with self._lock:
            self._history.clear()
