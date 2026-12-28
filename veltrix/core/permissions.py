"""Explicit permission and authorization boundaries.

VELTRIX-ISE runs security assessment engines. Every action that reads outside
the workspace, starts an executable or touches the network passes through this
manager, which records the decision in the audit log:

* **File reads** are limited to the workspace, the engines directory and any
  path the operator explicitly selected in the interface (``grant_read_root``).
* **File writes** are limited to the workspace home.
* **Executables** must be inside the engines directory and executable.
* **Operations** must be declared by the adapter and the module must be enabled.
* **Authorization** for active testing (AURORA) is required when
  ``security.require_authorization`` is true: the operator must set
  ``authorize=True`` on the request, which records an audit entry.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

from veltrix.core.config import VeltrixConfig
from veltrix.core.engines import engines_root
from veltrix.core.errors import PermissionDenied
from veltrix.core.logging_setup import AuditLogger

__all__ = ["PermissionManager"]


class PermissionManager:
    """Central policy check with audit logging."""

    def __init__(self, config: VeltrixConfig, home: Path, audit: AuditLogger) -> None:
        self._config = config
        self._home = home.resolve()
        self._audit = audit
        self._lock = threading.RLock()
        self._read_roots: list[Path] = [self._home]
        engines = engines_root()
        if engines.is_dir():
            self._read_roots.append(engines.resolve())
        self._write_root = self._home

    def update_config(self, config: VeltrixConfig) -> None:
        """Adopt a changed configuration (used after Settings are saved)."""

        with self._lock:
            self._config = config

    # -- roots ------------------------------------------------------------

    def grant_read_root(self, path: str | os.PathLike[str]) -> Path:
        """Allow reads under *path* (an explicit operator selection)."""

        resolved = Path(path).expanduser().resolve()
        if not resolved.exists():
            raise PermissionDenied(f"path does not exist: {resolved}")
        with self._lock:
            if resolved not in self._read_roots:
                self._read_roots.append(resolved)
        self._audit.record("permission.read_root.grant", path=str(resolved))
        return resolved

    def allowed_read_roots(self) -> list[Path]:
        with self._lock:
            return list(self._read_roots)

    def check_read_path(self, path: str | os.PathLike[str]) -> Path:
        """Resolve *path* and confirm it is inside an allowed read root."""

        resolved = Path(path).expanduser().resolve()
        allowed = self._allows_read(resolved)
        self._audit.record(
            "permission.read_path", allowed=allowed, path=str(resolved)
        )
        if not allowed:
            raise PermissionDenied(
                f"read outside the allowed roots: {resolved}. Select the file or "
                "directory in the interface first, or place it inside the workspace."
            )
        if not resolved.exists():
            raise PermissionDenied(f"path does not exist: {resolved}")
        return resolved

    def _allows_read(self, resolved: Path) -> bool:
        with self._lock:
            roots = list(self._read_roots)
        for root in roots:
            try:
                resolved.relative_to(root)
                return True
            except ValueError:
                continue
        return False

    def check_write_path(self, path: str | os.PathLike[str]) -> Path:
        """Confirm *path* is inside the workspace."""

        resolved = Path(path).expanduser().resolve()
        try:
            resolved.relative_to(self._write_root)
        except ValueError as exc:
            self._audit.record("permission.write_path", allowed=False, path=str(resolved))
            raise PermissionDenied(f"write outside the workspace: {resolved}") from exc
        self._audit.record("permission.write_path", allowed=True, path=str(resolved))
        return resolved

    # -- executables and operations ---------------------------------------

    def check_executable(self, path: str | os.PathLike[str]) -> Path:
        """Confirm *path* is an executable inside the engines directory."""

        resolved = Path(path).expanduser().resolve()
        allowed = False
        engines = engines_root().resolve()
        try:
            resolved.relative_to(engines)
            allowed = resolved.is_file() and os.access(resolved, os.X_OK)
        except ValueError:
            allowed = False
        self._audit.record("permission.executable", allowed=allowed, path=str(resolved))
        if not allowed:
            raise PermissionDenied(
                f"executable is not an engine binary: {resolved}"
            )
        return resolved

    def check_operation(self, module: str, operation: str, declared: list[str]) -> None:
        allowed = self._config.modules.get(module, False) and operation in declared
        self._audit.record(
            "permission.operation", allowed=allowed, module=module, operation=operation
        )
        if not self._config.modules.get(module, False):
            raise PermissionDenied(f"module {module!r} is disabled in the configuration")
        if operation not in declared:
            raise PermissionDenied(
                f"operation {operation!r} is not declared by module {module!r}"
            )

    def require_authorization(self, *, authorized: bool, target: str, module: str) -> None:
        """Require an explicit authorization flag for active testing."""

        if not self._config.require_authorization:
            return
        self._audit.record(
            "permission.authorization", allowed=bool(authorized), module=module, target=target
        )
        if not authorized:
            raise PermissionDenied(
                "active testing needs explicit authorization: mark the target as "
                "authorized for this request (only test systems you own or have "
                "written permission to assess)"
            )

    def record(self, action: str, **detail: Any) -> None:
        self._audit.record(action, **detail)
