"""SQLite persistence for the shared data model.

One SQLite database per workspace (``<home>/workspace.db``) stores every
record as a typed JSON document plus a few indexed columns (module, severity,
type). The workspace also keeps the schema version in a ``meta`` table so a
future migration can detect an older database instead of misreading it.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from veltrix import SCHEMA_VERSION
from veltrix.core.errors import WorkspaceError
from veltrix.core.schemas import (
    Asset,
    Evidence,
    EvidenceVerification,
    Finding,
    Investigation,
    ModuleRun,
    Relationship,
    Report,
    Severity,
)

__all__ = ["Workspace"]

T = TypeVar("T", bound=BaseModel)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS investigations (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS findings (
    id TEXT PRIMARY KEY,
    module TEXT NOT NULL,
    severity TEXT NOT NULL,
    investigation_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assets (
    id TEXT PRIMARY KEY,
    module TEXT NOT NULL,
    type TEXT NOT NULL,
    name TEXT NOT NULL,
    investigation_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY,
    module TEXT NOT NULL,
    kind TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    investigation_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS relationships (
    id TEXT PRIMARY KEY,
    module TEXT NOT NULL,
    type TEXT NOT NULL,
    investigation_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY,
    investigation_id TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    format TEXT NOT NULL,
    path TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    investigation_id TEXT NOT NULL DEFAULT '',
    module TEXT NOT NULL,
    operation TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS investigation_items (
    investigation_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    item_id TEXT NOT NULL,
    PRIMARY KEY (investigation_id, kind, item_id)
);
"""


class Workspace:
    """Thread-safe SQLite workspace store."""

    def __init__(self, home: Path) -> None:
        self.home = Path(home)
        self.db_path = self.home / "workspace.db"
        self._lock = threading.RLock()
        try:
            self._conn = sqlite3.connect(
                str(self.db_path), check_same_thread=False, timeout=30
            )
            self._conn.row_factory = sqlite3.Row
        except sqlite3.Error as exc:
            raise WorkspaceError(f"cannot open workspace database {self.db_path}: {exc}") from exc
        with self._lock:
            self._conn.executescript(_SCHEMA)
            existing = self._conn.execute(
                "SELECT value FROM meta WHERE key = 'schema_version'"
            ).fetchone()
            if existing is None:
                self._conn.execute(
                    "INSERT INTO meta(key, value) VALUES ('schema_version', ?)",
                    (SCHEMA_VERSION,),
                )
            self._conn.commit()

    # -- low level --------------------------------------------------------

    def schema_version(self) -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM meta WHERE key = 'schema_version'"
            ).fetchone()
        return str(row["value"]) if row else ""

    def _upsert(self, table: str, columns: tuple[str, ...], values: tuple[Any, ...]) -> None:
        placeholders = ", ".join("?" for _ in columns)
        names = ", ".join(columns)
        updates = ", ".join(f"{name}=excluded.{name}" for name in columns[1:] if name != "created_at")
        sql = f"INSERT INTO {table} ({names}) VALUES ({placeholders}) ON CONFLICT(id) DO UPDATE SET {updates}"
        with self._lock:
            try:
                self._conn.execute(sql, values)
                self._conn.commit()
            except sqlite3.Error as exc:
                raise WorkspaceError(f"cannot write to {table}: {exc}") from exc

    def _rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            try:
                return list(self._conn.execute(sql, params).fetchall())
            except sqlite3.Error as exc:
                raise WorkspaceError(f"cannot read workspace: {exc}") from exc

    @staticmethod
    def _decode(model: type[T], text: str) -> T:
        try:
            return model.model_validate(json.loads(text))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise WorkspaceError(f"stored record is invalid: {exc}") from exc

    def _link(self, investigation_id: str, kind: str, item_id: str) -> None:
        if not investigation_id:
            return
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO investigation_items(investigation_id, kind, item_id) "
                "VALUES (?, ?, ?)",
                (investigation_id, kind, item_id),
            )
            self._conn.commit()

    def _linked_ids(self, investigation_id: str, kind: str) -> list[str]:
        rows = self._rows(
            "SELECT item_id FROM investigation_items WHERE investigation_id = ? AND kind = ?",
            (investigation_id, kind),
        )
        return [str(row["item_id"]) for row in rows]

    # -- investigations ---------------------------------------------------

    def save_investigation(self, item: Investigation) -> Investigation:
        self._upsert(
            "investigations",
            ("id", "created_at", "updated_at", "data"),
            (item.id, item.created_at, item.updated_at, item.model_dump_json()),
        )
        return item

    def get_investigation(self, investigation_id: str) -> Investigation | None:
        rows = self._rows("SELECT data FROM investigations WHERE id = ?", (investigation_id,))
        return self._decode(Investigation, rows[0]["data"]) if rows else None

    def list_investigations(self) -> list[Investigation]:
        rows = self._rows("SELECT data FROM investigations ORDER BY updated_at DESC, id DESC")
        return [self._decode(Investigation, row["data"]) for row in rows]

    def delete_investigation(self, investigation_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM investigations WHERE id = ?", (investigation_id,)
            )
            self._conn.execute(
                "DELETE FROM investigation_items WHERE investigation_id = ?",
                (investigation_id,),
            )
            self._conn.commit()
        return cur.rowcount > 0

    # -- findings ---------------------------------------------------------

    def save_finding(self, item: Finding, investigation_id: str = "") -> Finding:
        self._upsert(
            "findings",
            ("id", "module", "severity", "investigation_id", "created_at", "data"),
            (
                item.id,
                item.module,
                item.severity.value,
                investigation_id,
                item.timestamp,
                item.model_dump_json(),
            ),
        )
        self._link(investigation_id, "finding", item.id)
        return item

    def get_finding(self, finding_id: str) -> Finding | None:
        rows = self._rows("SELECT data FROM findings WHERE id = ?", (finding_id,))
        return self._decode(Finding, rows[0]["data"]) if rows else None

    def list_findings(
        self,
        investigation_id: str | None = None,
        *,
        module: str | None = None,
    ) -> list[Finding]:
        if investigation_id:
            ids = self._linked_ids(investigation_id, "finding")
            if not ids:
                return []
            rows = self._rows("SELECT data FROM findings")
            allowed = set(ids)
            rows = [row for row in rows if json.loads(row["data"]).get("id") in allowed]
        else:
            rows = self._rows("SELECT data FROM findings")
        findings = [self._decode(Finding, row["data"]) for row in rows]
        if module:
            findings = [f for f in findings if f.module == module]
        order = {severity: index for index, severity in enumerate(Severity)}
        findings.sort(key=lambda f: (order.get(f.severity, 9), f.module, f.title.lower(), f.id))
        return findings

    # -- assets -----------------------------------------------------------

    def save_asset(self, item: Asset, investigation_id: str = "") -> Asset:
        self._upsert(
            "assets",
            ("id", "module", "type", "name", "investigation_id", "created_at", "data"),
            (
                item.id,
                item.module,
                item.type,
                item.name,
                investigation_id,
                item.first_seen,
                item.model_dump_json(),
            ),
        )
        self._link(investigation_id, "asset", item.id)
        return item

    def get_asset(self, asset_id: str) -> Asset | None:
        rows = self._rows("SELECT data FROM assets WHERE id = ?", (asset_id,))
        return self._decode(Asset, rows[0]["data"]) if rows else None

    def list_assets(
        self, investigation_id: str | None = None, *, module: str | None = None
    ) -> list[Asset]:
        rows = self._rows("SELECT data FROM assets")
        assets = [self._decode(Asset, row["data"]) for row in rows]
        if investigation_id:
            allowed = set(self._linked_ids(investigation_id, "asset"))
            assets = [a for a in assets if a.id in allowed]
        if module:
            assets = [a for a in assets if a.module == module]
        assets.sort(key=lambda a: (a.module, a.type, a.name.lower(), a.id))
        return assets

    # -- evidence ---------------------------------------------------------

    def save_evidence(self, item: Evidence, investigation_id: str = "") -> Evidence:
        self._upsert(
            "evidence",
            ("id", "module", "kind", "sha256", "investigation_id", "created_at", "data"),
            (
                item.id,
                item.module,
                item.kind,
                item.content_sha256,
                investigation_id,
                item.captured_at,
                item.model_dump_json(),
            ),
        )
        self._link(investigation_id, "evidence", item.id)
        return item

    def get_evidence(self, evidence_id: str) -> Evidence | None:
        rows = self._rows("SELECT data FROM evidence WHERE id = ?", (evidence_id,))
        return self._decode(Evidence, rows[0]["data"]) if rows else None

    def list_evidence(self, investigation_id: str | None = None) -> list[Evidence]:
        rows = self._rows("SELECT data FROM evidence")
        items = [self._decode(Evidence, row["data"]) for row in rows]
        if investigation_id:
            allowed = set(self._linked_ids(investigation_id, "evidence"))
            items = [e for e in items if e.id in allowed]
        items.sort(key=lambda e: (e.module, e.kind, e.id))
        return items

    def verify_evidence(self, investigation_id: str | None = None) -> EvidenceVerification:
        items = self.list_evidence(investigation_id)
        failed = [item.id for item in items if not item.verify()]
        return EvidenceVerification(
            total=len(items),
            valid=len(items) - len(failed),
            invalid=len(failed),
            failed_ids=failed,
        )

    # -- relationships ----------------------------------------------------

    def save_relationship(self, item: Relationship, investigation_id: str = "") -> Relationship:
        self._upsert(
            "relationships",
            ("id", "module", "type", "investigation_id", "created_at", "data"),
            (
                item.id,
                item.module,
                item.type,
                investigation_id,
                item.created_at,
                item.model_dump_json(),
            ),
        )
        self._link(investigation_id, "relationship", item.id)
        return item

    def list_relationships(self, investigation_id: str | None = None) -> list[Relationship]:
        rows = self._rows("SELECT data FROM relationships")
        items = [self._decode(Relationship, row["data"]) for row in rows]
        if investigation_id:
            allowed = set(self._linked_ids(investigation_id, "relationship"))
            items = [r for r in items if r.id in allowed]
        items.sort(key=lambda r: (r.module, r.type, r.id))
        return items

    # -- reports ----------------------------------------------------------

    def save_report(self, item: Report) -> Report:
        self._upsert(
            "reports",
            ("id", "investigation_id", "kind", "format", "path", "created_at", "data"),
            (
                item.id,
                item.investigation_id,
                item.kind,
                item.format,
                item.path,
                item.generated_at,
                item.model_dump_json(),
            ),
        )
        self._link(item.investigation_id, "report", item.id)
        return item

    def get_report(self, report_id: str) -> Report | None:
        rows = self._rows("SELECT data FROM reports WHERE id = ?", (report_id,))
        return self._decode(Report, rows[0]["data"]) if rows else None

    def list_reports(self, investigation_id: str | None = None) -> list[Report]:
        rows = self._rows("SELECT data FROM reports ORDER BY created_at DESC, id DESC")
        items = [self._decode(Report, row["data"]) for row in rows]
        if investigation_id:
            items = [r for r in items if r.investigation_id == investigation_id]
        return items

    # -- runs -------------------------------------------------------------

    def save_run(self, item: ModuleRun) -> ModuleRun:
        self._upsert(
            "runs",
            ("id", "investigation_id", "module", "operation", "status", "created_at", "data"),
            (
                item.id,
                item.investigation_id,
                item.module,
                item.operation,
                item.status,
                item.started_at,
                item.model_dump_json(),
            ),
        )
        self._link(item.investigation_id, "run", item.id)
        return item

    def list_runs(self, investigation_id: str | None = None) -> list[ModuleRun]:
        rows = self._rows("SELECT data FROM runs ORDER BY created_at DESC, id DESC")
        items = [self._decode(ModuleRun, row["data"]) for row in rows]
        if investigation_id:
            items = [r for r in items if r.investigation_id == investigation_id]
        return items

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:  # pragma: no cover
                pass
