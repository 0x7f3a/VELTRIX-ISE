"""Module discovery, lifecycle and execution.

The manager owns the state machine of every adapter::

    registered -> ready -> running -> ready
         |          |         |
         v          v         v
    unavailable   error     error (operation failed; module stays ready)

It discovers adapters dynamically from :mod:`veltrix.modules`, so a new module
is added by dropping one adapter file into that package.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from veltrix.core.errors import ModuleError, PermissionDenied, VeltrixError
from veltrix.core.events import EventBus
from veltrix.core.module_api import (
    ModuleAdapter,
    ModuleContext,
    ModuleKind,
    ModuleResult,
    ModuleState,
    ProbeResult,
    failure,
)
from veltrix.core.schemas import Event

__all__ = ["ModuleInfo", "ModuleManager"]


@dataclass
class ModuleInfo:
    """Public status view of one registered module."""

    name: str
    title: str
    kind: str
    description: str
    engine_repo: str
    entry_point: str
    state: str = ModuleState.REGISTERED.value
    available: bool = False
    version: str = ""
    error: str = ""
    operations: dict[str, str] = field(default_factory=dict)
    probe_reason: str = ""
    probe_details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "kind": self.kind,
            "description": self.description,
            "engine_repo": self.engine_repo,
            "entry_point": self.entry_point,
            "state": self.state,
            "available": self.available,
            "version": self.version,
            "error": self.error,
            "operations": dict(self.operations),
            "probe_reason": self.probe_reason,
            "enabled": True,
        }


class ModuleManager:
    """Discovers, starts, runs and stops module adapters."""

    def __init__(self, context: ModuleContext, bus: EventBus) -> None:
        self._context = context
        self._bus = bus
        self._adapters: dict[str, ModuleAdapter] = {}
        self._infos: dict[str, ModuleInfo] = {}
        self._started: set[str] = set()
        #: Serialises start/stop so two worker threads cannot start one engine twice.
        self._lock = threading.RLock()

    # -- discovery --------------------------------------------------------

    def discover(self) -> list[ModuleInfo]:
        """Import :mod:`veltrix.modules` and register every adapter class."""

        import veltrix.modules as modules_package

        for module_info in pkgutil.iter_modules(modules_package.__path__):
            if module_info.name.startswith("_"):
                continue
            module = importlib.import_module(f"veltrix.modules.{module_info.name}")
            for obj in vars(module).values():
                if (
                    inspect.isclass(obj)
                    and issubclass(obj, ModuleAdapter)
                    and obj is not ModuleAdapter
                    and obj.__module__ == module.__name__
                ):
                    adapter: ModuleAdapter = obj()
                    self.register(adapter)
        return self.infos()

    def register(self, adapter: ModuleAdapter) -> None:
        if not adapter.name:
            raise ModuleError("adapter has no name")
        if adapter.name in self._adapters:
            raise ModuleError(f"module {adapter.name!r} is already registered")
        self._adapters[adapter.name] = adapter
        self._infos[adapter.name] = ModuleInfo(
            name=adapter.name,
            title=adapter.title or adapter.name,
            kind=str(adapter.kind),
            description=adapter.description,
            engine_repo=adapter.engine_repo,
            entry_point=adapter.entry_point,
            operations={
                key: spec.description for key, spec in adapter.operations.items()
            },
        )

    def refresh_probe(self, name: str) -> ProbeResult:
        adapter = self._adapter(name)
        info = self._infos[name]
        try:
            probe = adapter.probe()
        except Exception as exc:  # noqa: BLE001 - probe must never crash discovery
            probe = ProbeResult(available=False, reason=f"{type(exc).__name__}: {exc}")
        info.available = probe.available
        info.version = probe.version
        info.probe_reason = probe.reason
        info.probe_details = dict(probe.details)
        if not probe.available and info.state == ModuleState.REGISTERED.value:
            info.state = ModuleState.UNAVAILABLE.value
            info.error = probe.reason
        return probe

    # -- accessors --------------------------------------------------------

    def names(self) -> list[str]:
        return list(self._adapters)

    def adapter(self, name: str) -> ModuleAdapter:
        return self._adapter(name)

    def _adapter(self, name: str) -> ModuleAdapter:
        adapter = self._adapters.get(name)
        if adapter is None:
            raise ModuleError(
                f"unknown module {name!r} (available: {', '.join(self._adapters) or 'none'})"
            )
        return adapter

    def info(self, name: str) -> ModuleInfo:
        self._adapter(name)
        return self._infos[name]

    def infos(self) -> list[ModuleInfo]:
        return [self._infos[name] for name in self._adapters]

    def state(self, name: str) -> str:
        return self.info(name).state

    def is_started(self, name: str) -> bool:
        return name in self._started

    def declared_operations(self, name: str) -> list[str]:
        return list(self._adapter(name).operations)

    # -- lifecycle --------------------------------------------------------

    def _set_state(self, name: str, state: ModuleState, message: str = "") -> None:
        self._infos[name].state = state.value
        if state is ModuleState.ERROR and message:
            self._infos[name].error = message
        if state is ModuleState.READY:
            self._infos[name].error = ""
        self._bus.publish(
            Event(
                type="module.state",
                source="core.modules",
                level="error" if state in (ModuleState.ERROR, ModuleState.UNAVAILABLE) else "info",
                message=message or f"{name}: {state.value}",
                data={"module": name, "state": state.value},
            )
        )

    def start(self, name: str) -> ModuleInfo:
        """Start one module (idempotent when already ready)."""

        with self._lock:
            return self._start(name)

    def _start(self, name: str) -> ModuleInfo:
        adapter = self._adapter(name)
        info = self._infos[name]
        if name in self._started and info.state in (
            ModuleState.READY.value,
            ModuleState.RUNNING.value,
        ):
            return info
        if not self._context.config.modules.get(name, False):
            message = f"module {name!r} is disabled in the configuration"
            self._set_state(name, ModuleState.ERROR, message)
            raise ModuleError(message)
        probe = self.refresh_probe(name)
        if not probe.available:
            message = probe.reason or f"engine {adapter.engine_repo} is not available"
            self._set_state(name, ModuleState.UNAVAILABLE, message)
            raise ModuleError(message)
        try:
            adapter.start(self._context)
        except Exception as exc:  # noqa: BLE001 - surface adapter startup failures
            message = f"{type(exc).__name__}: {exc}"
            self._set_state(name, ModuleState.ERROR, message)
            self._context.audit.record("module.start", allowed=False, module=name, error=message)
            raise ModuleError(f"cannot start {name}: {message}") from exc
        self._started.add(name)
        info.error = ""
        self._set_state(name, ModuleState.READY, f"{info.title} ready ({probe.version})")
        self._context.audit.record("module.start", allowed=True, module=name, version=probe.version)
        return info

    def start_all(self) -> dict[str, str]:
        """Start every registered module; return errors keyed by module."""

        errors: dict[str, str] = {}
        for name in self._adapters:
            try:
                self.start(name)
            except ModuleError as exc:
                errors[name] = str(exc)
        return errors

    def stop(self, name: str) -> None:
        with self._lock:
            self._stop(name)

    def _stop(self, name: str) -> None:
        self._adapter(name)
        if name not in self._started:
            if self._infos[name].state != ModuleState.UNAVAILABLE.value:
                self._set_state(name, ModuleState.STOPPED)
            return
        adapter = self._adapters[name]
        try:
            adapter.stop()
        except Exception as exc:  # noqa: BLE001 - shutdown must continue
            self._context.logger.warning("module %s stop raised: %s", name, exc)
        self._started.discard(name)
        self._set_state(name, ModuleState.STOPPED)
        self._context.audit.record("module.stop", allowed=True, module=name)

    def shutdown_all(self) -> None:
        """Stop every started module in reverse registration order."""

        for name in reversed(list(self._adapters)):
            self.stop(name)

    # -- execution --------------------------------------------------------

    def run(
        self,
        name: str,
        operation: str,
        params: dict[str, Any] | None = None,
        *,
        auto_start: bool = True,
    ) -> ModuleResult:
        """Run one declared operation and always return a :class:`ModuleResult`."""

        params = dict(params or {})
        started = time.monotonic()
        try:
            adapter = self._adapter(name)
            declared = list(adapter.operations)
            self._context.permissions.check_operation(name, operation, declared)
            with self._lock:
                if auto_start and name not in self._started:
                    self.start(name)
                if name not in self._started:
                    raise ModuleError(f"module {name!r} is not running")
        except (ModuleError, PermissionDenied) as exc:
            return failure(name, operation, str(exc))
        except VeltrixError as exc:
            return failure(name, operation, str(exc))

        self._set_state(name, ModuleState.RUNNING, f"{name}: running {operation}")
        error_text = ""
        try:
            result = adapter.run(operation, params, self._context)
        except PermissionDenied as exc:
            result = failure(name, operation, str(exc))
        except Exception as exc:  # noqa: BLE001 - adapters must not crash the app
            self._context.logger.exception("module %s operation %s failed", name, operation)
            result = failure(name, operation, f"{type(exc).__name__}: {exc}")
        result.duration_seconds = round(time.monotonic() - started, 3)
        if not result.ok:
            error_text = result.error or "operation failed"
        self._set_state(
            name,
            ModuleState.READY,
            f"{name}: {operation} {'ok' if result.ok else 'failed'} ({result.duration_seconds}s)",
        )
        self._context.audit.record(
            "module.run",
            allowed=result.ok,
            module=name,
            operation=operation,
            error=error_text,
            duration_seconds=result.duration_seconds,
        )
        return result
