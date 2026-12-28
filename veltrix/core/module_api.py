"""Module adapter contract.

Every engine is wrapped by one adapter that:

* declares its :class:`ModuleKind` (CLI, GUI, library or hybrid),
* describes the operations it supports,
* probes whether the engine is present and usable,
* starts and stops the engine (lifecycle),
* converts one operation into a :class:`ModuleResult` carrying normalised
  VELTRIX entities (assets, findings, evidence, relationships) and the native
  raw payload,
* optionally exposes the engine's own GUI as an embeddable Qt widget.

Adapters import engine code only inside ``probe``/``start``/``run`` so that
discovery and the rest of the platform stay light and isolated.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from veltrix.core.config import VeltrixConfig
from veltrix.core.events import EventBus
from veltrix.core.logging_setup import AuditLogger
from veltrix.core.permissions import PermissionManager
from veltrix.core.schemas import (
    Asset,
    Evidence,
    Finding,
    Relationship,
)

__all__ = [
    "ModuleAdapter",
    "ModuleContext",
    "ModuleKind",
    "ModulePayload",
    "ModuleResult",
    "ModuleState",
    "OperationSpec",
    "ProbeResult",
]


class ModuleKind(StrEnum):
    CLI = "CLI"
    GUI = "GUI"
    LIBRARY = "LIBRARY"
    HYBRID = "HYBRID"


class ModuleState(StrEnum):
    REGISTERED = "registered"
    READY = "ready"
    RUNNING = "running"
    ERROR = "error"
    STOPPED = "stopped"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class OperationSpec:
    """One operation an adapter accepts."""

    name: str
    description: str
    params: tuple[str, ...] = ()


@dataclass
class ProbeResult:
    """Result of checking whether the engine can be used."""

    available: bool
    reason: str = ""
    version: str = ""
    entry_point: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ModulePayload:
    """Normalised entities produced by one operation."""

    assets: list[Asset] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    #: When set, the controller stores ``raw`` as a report document of this kind.
    report_kind: str = ""


@dataclass
class ModuleResult:
    """Outcome of one module operation."""

    ok: bool
    module: str
    operation: str
    summary: str = ""
    payload: ModulePayload | None = None
    error: str = ""
    duration_seconds: float = 0.0
    events: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)


def failure(module: str, operation: str, message: str) -> ModuleResult:
    """Build a failed :class:`ModuleResult`."""

    return ModuleResult(ok=False, module=module, operation=operation, error=message)


@dataclass
class ModuleContext:
    """Services and paths that adapters are allowed to use."""

    home: Path
    config: VeltrixConfig
    bus: EventBus
    permissions: PermissionManager
    audit: AuditLogger
    logger: logging.Logger
    artifacts_dir: Path
    #: Shared services (investigations, findings, assets, evidence, reports).
    #: Adapters read from this layer instead of importing internal modules.
    services: Any = None

    def engine_home(self, module: str) -> Path:
        """Isolated data directory for one engine inside the workspace."""

        path = self.home / "engines" / module
        path.mkdir(parents=True, exist_ok=True)
        return path

    def emit(self, module: str, message: str, *, level: str = "info") -> None:
        """Publish a line of module output (shown in the terminal panel)."""

        text = str(message)
        self.logger.log(
            {"debug": logging.DEBUG, "warning": logging.WARNING, "error": logging.ERROR}.get(
                level, logging.INFO
            ),
            "[%s] %s",
            module,
            text,
            # The message already reaches the terminal as a ``module.output``
            # event; the log handler must not forward it a second time.
            extra={"veltrix_no_bus": True},
        )
        self.bus.emit(
            "module.output",
            text,
            source=f"module.{module}",
            level=level,
            module=module,
        )


class ModuleAdapter(ABC):
    """Base class for the five engine adapters."""

    #: Stable module name used in configuration, CLI and the data model.
    name: str = ""
    title: str = ""
    description: str = ""
    kind: ModuleKind = ModuleKind.LIBRARY
    #: Upstream repository directory under ``engines/``.
    engine_repo: str = ""
    #: Human-readable native entry point (documentation / dashboard).
    entry_point: str = ""

    @property
    @abstractmethod
    def operations(self) -> dict[str, OperationSpec]:
        """Operations this adapter declares."""

    @abstractmethod
    def probe(self) -> ProbeResult:
        """Check that the engine is present and can be imported/executed."""

    def start(self, context: ModuleContext) -> None:
        """Prepare the engine for use. Raise on failure."""

    def stop(self) -> None:
        """Release engine resources. Must not raise for a clean shutdown."""

    @abstractmethod
    def run(
        self, operation: str, params: dict[str, Any], context: ModuleContext
    ) -> ModuleResult:
        """Execute one declared operation and return normalised results."""

    # -- optional GUI embedding -------------------------------------------

    def apply_theme(self, app: Any) -> None:
        """Apply the engine's own Qt theme (if the engine has one)."""

    def create_gui_widget(self, app: Any, parent: Any = None) -> Any:
        """Create the engine's native GUI as a widget (if it has one)."""

        raise NotImplementedError(f"{self.title or self.name} has no embedded GUI")

    def shutdown_gui_widget(self, widget: Any) -> None:
        """Release an embedded GUI widget without blocking dialogs."""

        try:
            widget.hide()
            widget.deleteLater()
        except Exception:  # noqa: BLE001 - best effort cleanup
            pass
