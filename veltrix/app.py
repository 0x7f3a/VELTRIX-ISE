"""VELTRIX-ISE application controller.

:class:`VeltrixApp` wires the core services together. The GUI, the CLI and the
local API all use this one object, so every front end performs the same
permission checks, writes the same records and publishes the same events.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from veltrix import APP_NAME, SCHEMA_VERSION, __version__
from veltrix.core.config import VeltrixConfig, ensure_home, load_config, save_config
from veltrix.core.events import EventBus
from veltrix.core.logging_setup import AuditLogger, setup_logging
from veltrix.core.module_api import ModuleContext, ModuleResult
from veltrix.core.module_manager import ModuleInfo, ModuleManager
from veltrix.core.permissions import PermissionManager
from veltrix.core.schemas import Investigation, Report
from veltrix.core.services import SharedServices
from veltrix.core.workspace import Workspace

__all__ = ["VeltrixApp"]


class VeltrixApp:
    """Application facade for every VELTRIX-ISE front end."""

    def __init__(
        self,
        home: str | os.PathLike[str] | None = None,
        *,
        verbose: bool = False,
        connect_bus_log: bool = True,
    ) -> None:
        self.verbose = verbose
        self.home = ensure_home(home)
        self.bus = EventBus()
        self.log_file = setup_logging(
            self.home, verbose=verbose, bus=self.bus if connect_bus_log else None
        )
        self.logger = logging.getLogger("veltrix.app")
        self.config: VeltrixConfig = load_config(self.home)
        self.audit = AuditLogger(self.home)
        self.workspace = Workspace(self.home)
        self.services = SharedServices(self.workspace, self.bus, self.home)
        self.permissions = PermissionManager(self.config, self.home, self.audit)
        self.context = ModuleContext(
            home=self.home,
            config=self.config,
            bus=self.bus,
            permissions=self.permissions,
            audit=self.audit,
            logger=logging.getLogger("veltrix"),
            artifacts_dir=self.services.reports.native_dir,
            services=self.services,
        )
        self.modules = ModuleManager(self.context, self.bus)
        self.modules.discover()
        self._closed = False
        self.bus.emit(
            "app.started",
            f"{APP_NAME} {__version__} started in {self.home}",
            source="core.app",
            version=__version__,
            schema_version=SCHEMA_VERSION,
        )
        self.audit.record("app.start", home=str(self.home), version=__version__)

    # -- context manager --------------------------------------------------

    def __enter__(self) -> "VeltrixApp":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    # -- configuration ----------------------------------------------------

    def save_config(self, config: VeltrixConfig) -> None:
        self.config = config.validate()
        save_config(self.config, self.home)
        self.context.config = self.config
        self.permissions.update_config(self.config)
        self.audit.record("config.save", path=str(self.home / "config.toml"))

    # -- module lifecycle -------------------------------------------------

    def start_modules(self, names: list[str] | None = None) -> dict[str, str]:
        """Start selected (or all) modules; return errors keyed by module."""

        errors: dict[str, str] = {}
        for name in names if names is not None else self.modules.names():
            try:
                self.modules.start(name)
            except Exception as exc:  # noqa: BLE001 - keep starting other modules
                errors[name] = str(exc)
        return errors

    def run_module(
        self,
        module: str,
        operation: str,
        params: dict[str, Any] | None = None,
        *,
        investigation_id: str | None = None,
        auto_start: bool = True,
    ) -> ModuleResult:
        """Run a module operation, persist normalised results and record the run."""

        params = dict(params or {})
        result = self.modules.run(module, operation, params, auto_start=auto_start)
        if investigation_id:
            investigation = self.services.investigations.get(investigation_id)
            if investigation is None:
                result.ok = False
                result.error = f"investigation not found: {investigation_id}"
                return result
            if result.ok and result.payload is not None:
                self.services.ingest_payload(result.payload, investigation_id)
                if result.payload.report_kind and result.payload.raw:
                    self.services.reports.save_analysis_report(
                        investigation_id,
                        title=f"{module.upper()} analysis: {investigation.name}",
                        module=module,
                        data=result.payload.raw,
                        kind=result.payload.report_kind,
                    )
            self.services.record_result(result, investigation_id, params)
        return result

    def ensure_investigation(self) -> Investigation:
        """Return the newest investigation or create a default one."""

        return self.services.investigations.ensure_default()

    def create_investigation(self, name: str, description: str = "", scope: str = "") -> Investigation:
        return self.services.investigations.create(name, description, scope)

    def visualize_with_nexus(self, investigation_id: str) -> ModuleResult:
        """Ask NEXUS to analyse the findings of one investigation."""

        return self.run_module(
            "nexus",
            "analyze",
            {"investigation_id": investigation_id},
            investigation_id=investigation_id,
        )

    def generate_report(self, investigation_id: str) -> list[Report]:
        return self.services.reports.generate_unified(investigation_id)

    # -- status -----------------------------------------------------------

    def module_infos(self) -> list[ModuleInfo]:
        return self.modules.infos()

    def version_info(self) -> dict[str, Any]:
        return {
            "application": APP_NAME,
            "version": __version__,
            "schema_version": SCHEMA_VERSION,
            "workspace": str(self.home),
            "workspace_schema": self.workspace.schema_version(),
            "modules": [info.to_dict() for info in self.modules.infos()],
        }

    # -- shutdown ---------------------------------------------------------

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.bus.emit("app.stopping", "VELTRIX-ISE is shutting down", source="core.app")
        except Exception:  # noqa: BLE001
            pass
        try:
            self.modules.shutdown_all()
        finally:
            self.audit.record("app.stop", home=str(self.home))
            self.workspace.close()

    def __del__(self) -> None:  # pragma: no cover - interpreter teardown
        try:
            self.close()
        except Exception:
            pass
