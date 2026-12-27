"""VELTRIX-ISE — Integrated Security Engineering Environment.

One workspace for five independent security engines:

* AURORA        — web application security assessment (CLI / library)
* NETFORGE      — network security simulation and validation (GUI + core library)
* AD-Audit      — Active Directory privilege-path audit (CLI / library)
* PrivAudit     — local privilege-escalation audit (C CLI binary)
* NEXUS         — attack-path intelligence and visualisation (GUI + core library)

The engines live untouched under ``engines/``. VELTRIX-ISE adds the shared
core (workspace, configuration, logging, event bus, permissions), the shared
data model (assets, findings, evidence, relationships, investigations,
reports) and adapters around each engine.
"""

from __future__ import annotations

__all__ = ["__version__", "APP_NAME", "APP_DESCRIPTION", "SCHEMA_VERSION"]

APP_NAME = "VELTRIX-ISE"
APP_DESCRIPTION = "Integrated Security Engineering Environment"
__version__ = "0.1.0"

#: Version of the shared VELTRIX data model (see ``veltrix.core.schemas``).
SCHEMA_VERSION = "1.0"
