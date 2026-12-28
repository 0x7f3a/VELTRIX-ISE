"""Normalised shared data model for VELTRIX-ISE (schema version 1.0).

Every engine adapter converts its native output into these models. The model
keeps three things apart on purpose:

* **what was observed** (``ClaimType.OBSERVED``),
* **what was inferred** from observed data (``ClaimType.INFERRED``),
* **what is a hypothesis** produced by analysis (``ClaimType.HYPOTHESIS``).

Each finding and each piece of evidence records where it came from through
:class:`Provenance`, so imported data is never mistaken for a VELTRIX result.

All text that arrives from an engine or an imported report is treated as
untrusted data: it is cleaned and clipped with :func:`clean_text` before it is
stored. Nothing in this module evaluates or executes imported content.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from veltrix import SCHEMA_VERSION

__all__ = [
    "SCHEMA_VERSION",
    "Asset",
    "ClaimType",
    "Event",
    "Evidence",
    "EvidenceVerification",
    "Finding",
    "Investigation",
    "ModuleRun",
    "Provenance",
    "Relationship",
    "Report",
    "Severity",
    "new_id",
    "stable_id",
    "utc_now",
    "clean_text",
    "normalize_severity",
    "confidence_from_label",
    "make_evidence",
]

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def utc_now() -> str:
    """Current UTC time as an ISO-8601 string with a trailing ``Z``."""

    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_id(prefix: str) -> str:
    """A short random identifier with a readable prefix."""

    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def stable_id(prefix: str, *parts: str) -> str:
    """A deterministic identifier derived from *parts*.

    Stable ids let repeated runs of the same engine over the same input
    collapse onto the same record instead of creating duplicates.
    """

    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:16]
    return f"{prefix}-{digest}"


def clean_text(value: Any, limit: int = 4000) -> str:
    """Coerce *value* to clean, bounded text suitable for storage.

    Control characters are removed and the result is clipped. This function is
    the single place where untrusted engine/report strings enter the data model.
    """

    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    text = _CONTROL.sub("", text)
    text = text.strip()
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


class Severity(StrEnum):
    """Shared severity scale, most severe first in ``ORDERED_SEVERITIES``."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


ORDERED_SEVERITIES: tuple[Severity, ...] = (
    Severity.CRITICAL,
    Severity.HIGH,
    Severity.MEDIUM,
    Severity.LOW,
    Severity.INFO,
)

_SEVERITY_ALIASES: dict[str, Severity] = {
    "critical": Severity.CRITICAL,
    "crit": Severity.CRITICAL,
    "severe": Severity.CRITICAL,
    "high": Severity.HIGH,
    "medium": Severity.MEDIUM,
    "med": Severity.MEDIUM,
    "moderate": Severity.MEDIUM,
    "low": Severity.LOW,
    "info": Severity.INFO,
    "informational": Severity.INFO,
    "information": Severity.INFO,
    "note": Severity.INFO,
}


def normalize_severity(value: Any, default: Severity = Severity.INFO) -> Severity:
    """Map an engine severity label onto the shared scale."""

    if isinstance(value, Severity):
        return value
    key = clean_text(value, 40).lower()
    return _SEVERITY_ALIASES.get(key, default)


#: Confidence labels used by the CLI engines mapped to a 0..1 value.
_CONFIDENCE_LABELS: dict[str, float] = {
    "confirmed": 0.9,
    "likely": 0.65,
    "possible": 0.4,
    "high": 0.85,
    "medium": 0.6,
    "low": 0.35,
}


def confidence_from_label(value: Any, default: float = 0.5) -> float:
    """Map a text confidence label (or a number) onto 0..1."""

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return max(0.0, min(1.0, float(value)))
    key = clean_text(value, 40).lower()
    return _CONFIDENCE_LABELS.get(key, default)


class ClaimType(StrEnum):
    """How strong the claim behind a record is."""

    #: Directly observed by the engine (for example a replicated HTTP effect).
    OBSERVED = "observed"
    #: Inferred from observed data, a model, or an audit of collected data.
    INFERRED = "inferred"
    #: A hypothesis or advisory produced by analysis (for example NEXUS advice).
    HYPOTHESIS = "hypothesis"


class Provenance(BaseModel):
    """Where a record comes from and how strong its claim is."""

    model_config = ConfigDict(extra="forbid")

    module: str
    engine: str = ""
    engine_version: str = ""
    method: str = ""
    claim_type: ClaimType = ClaimType.OBSERVED
    native_id: str = ""
    native: dict[str, Any] = Field(default_factory=dict)
    captured_at: str = Field(default_factory=utc_now)


class Asset(BaseModel):
    """A thing an assessment can point at."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: new_id("ast"))
    module: str
    type: str = "unknown"
    name: str
    attributes: dict[str, Any] = Field(default_factory=dict)
    first_seen: str = Field(default_factory=utc_now)
    last_seen: str = Field(default_factory=utc_now)
    provenance: Provenance

    @field_validator("id", "module", "type", "name")
    @classmethod
    def _clean(cls, value: str) -> str:
        return clean_text(value, 256)

    @model_validator(mode="after")
    def _limits(self) -> "Asset":
        self.name = self.name or self.id
        return self


class Evidence(BaseModel):
    """One recorded observation supporting a finding.

    ``content_sha256`` is the SHA-256 of ``content`` at capture time. Use
    :meth:`verify` to check that the stored observation was not altered.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: new_id("ev"))
    module: str
    kind: str = "observation"
    description: str = ""
    content: str = ""
    content_sha256: str = ""
    uri: str = ""
    captured_at: str = Field(default_factory=utc_now)
    finding_refs: list[str] = Field(default_factory=list)
    provenance: Provenance
    attributes: dict[str, Any] = Field(default_factory=dict)

    def verify(self) -> bool:
        """Return True when the stored content still matches its digest."""

        if not self.content_sha256:
            return False
        actual = hashlib.sha256(self.content.encode("utf-8")).hexdigest()
        return actual == self.content_sha256


class Finding(BaseModel):
    """One normalised finding from any engine."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: new_id("fnd"))
    module: str
    native_id: str = ""
    asset_ref: str | None = None
    title: str
    description: str = ""
    severity: Severity = Severity.INFO
    confidence: float = 0.5
    verification: str = ""
    evidence_refs: list[str] = Field(default_factory=list)
    timestamp: str = Field(default_factory=utc_now)
    remediation: str = ""
    impact: str = ""
    provenance: Provenance
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("id", "module", "native_id", "title", "description", "remediation", "impact")
    @classmethod
    def _clean(cls, value: str) -> str:
        return clean_text(value, 8000 if value and len(value) > 4000 else 4000)

    @field_validator("confidence")
    @classmethod
    def _bounded(cls, value: float) -> float:
        return max(0.0, min(1.0, float(value)))

    @property
    def claim_type(self) -> ClaimType:
        return self.provenance.claim_type


class Relationship(BaseModel):
    """A typed, provenance-carrying link between two records or assets."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: new_id("rel"))
    module: str
    type: str
    source_ref: str
    target_ref: str
    label: str = ""
    provenance: Provenance
    created_at: str = Field(default_factory=utc_now)


class Investigation(BaseModel):
    """A named piece of work that groups runs, findings and reports."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: new_id("inv"))
    name: str
    description: str = ""
    scope: str = ""
    status: str = "open"
    finding_ids: list[str] = Field(default_factory=list)
    asset_ids: list[str] = Field(default_factory=list)
    report_ids: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)
    metadata: dict[str, Any] = Field(default_factory=dict)


class Report(BaseModel):
    """Metadata for a generated report; the body lives in a file on disk."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: new_id("rpt"))
    investigation_id: str = ""
    kind: str = "unified"
    title: str
    format: str = "json"
    path: str = ""
    generated_at: str = Field(default_factory=utc_now)
    module: str = "veltrix"
    summary: dict[str, Any] = Field(default_factory=dict)


class ModuleRun(BaseModel):
    """Audit record of one module operation."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: new_id("run"))
    investigation_id: str = ""
    module: str
    operation: str
    params: dict[str, Any] = Field(default_factory=dict)
    status: str = "ok"
    summary: str = ""
    error: str = ""
    started_at: str = Field(default_factory=utc_now)
    finished_at: str = ""
    artifacts: list[str] = Field(default_factory=list)
    finding_count: int = 0
    asset_count: int = 0
    evidence_count: int = 0
    relationship_count: int = 0


class Event(BaseModel):
    """One event on the shared event bus."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: new_id("evt"))
    ts: str = Field(default_factory=utc_now)
    type: str
    source: str = "core"
    level: str = "info"
    message: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


class EvidenceVerification(BaseModel):
    """Result of an evidence integrity check."""

    total: int = 0
    valid: int = 0
    invalid: int = 0
    failed_ids: list[str] = Field(default_factory=list)


def make_evidence(
    *,
    module: str,
    kind: str,
    description: str,
    content: str,
    provenance: Provenance,
    uri: str = "",
    finding_refs: list[str] | None = None,
    attributes: dict[str, Any] | None = None,
    evidence_id: str | None = None,
    captured_at: str | None = None,
) -> Evidence:
    """Build an :class:`Evidence` with a computed integrity digest."""

    cleaned = clean_text(content, 20000)
    record = Evidence(
        id=evidence_id or new_id("ev"),
        module=module,
        kind=kind,
        description=clean_text(description, 1000),
        content=cleaned,
        content_sha256=hashlib.sha256(cleaned.encode("utf-8")).hexdigest(),
        uri=clean_text(uri, 2000),
        captured_at=captured_at or provenance.captured_at,
        finding_refs=list(finding_refs or []),
        provenance=provenance,
        attributes=dict(attributes or {}),
    )
    return record
