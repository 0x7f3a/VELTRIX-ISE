"""Exception types for the VELTRIX-ISE core."""

from __future__ import annotations


class VeltrixError(Exception):
    """Base class for VELTRIX-ISE errors."""


class ConfigError(VeltrixError):
    """The configuration file is missing, unreadable or invalid."""


class WorkspaceError(VeltrixError):
    """The workspace could not be read or written."""


class ModuleError(VeltrixError):
    """A module is unknown, disabled, failed to start or failed to run."""


class PermissionDenied(VeltrixError):
    """An action was refused by the permission manager."""


class SubprocessError(VeltrixError):
    """A safe subprocess could not be started or completed."""
