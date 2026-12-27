"""Shared services: investigations, findings, evidence, assets, reports.

These managers sit on top of :class:`~veltrix.core.workspace.Workspace` and
:class:`~veltrix.core.events.EventBus`. They are the only place that writes
normalised records and they publish ``*.created`` events so the GUI and the
API can react without polling.
"""

from __future__ import annotations

import html
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from veltrix.core.errors import WorkspaceError
from veltrix.core.events import EventBus
from veltrix.core.module_api import ModulePayload, ModuleResult
from veltrix.core.schemas import (
    ORDERED_SEVERITIES,
    Asset,
    Evidence,
    EvidenceVerification,
    Finding,
    Investigation,
    ModuleRun,
    Relationship,
    Report,
    Severity,
    clean_text,
    new_id,
    utc_now,
)
from veltrix.core.workspace import Workspace

__all__ = [
    "AssetInventory",
    "EvidenceManager",
    "FindingsManager",
    "InvestigationManager",
    "RelationshipManager",
    "ReportManager",
    "SharedServices",
]


class InvestigationManager:
    """Create, list and update investigations."""

    def __init__(self, workspace: Workspace, bus: EventBus) -> None:
        self._workspace = workspace
        self._bus = bus

    def create(self, name: str, description: str = "", scope: str = "") -> Investigation:
        cleaned = clean_text(name, 120) or "Untitled investigation"
        item = Investigation(
            id=new_id("inv"),
            name=cleaned,
            description=clean_text(description, 4000),
            scope=clean_text(scope, 1000),
        )
        self._workspace.save_investigation(item)
        self._bus.emit(
            "investigation.created",
            f"Investigation created: {item.name}",
            source="core.investigations",
            investigation_id=item.id,
            name=item.name,
        )
        return item

    def get(self, investigation_id: str) -> Investigation | None:
        return self._workspace.get_investigation(investigation_id)

    def require(self, investigation_id: str) -> Investigation:
        item = self.get(investigation_id)
        if item is None:
            raise WorkspaceError(f"investigation not found: {investigation_id}")
        return item

    def list(self) -> list[Investigation]:
        return self._workspace.list_investigations()

    def update(self, investigation_id: str, **changes: Any) -> Investigation:
        item = self.require(investigation_id)
        updated = item.model_copy(update={**changes, "updated_at": utc_now()})
        self._workspace.save_investigation(updated)
        self._bus.emit(
            "investigation.updated",
            f"Investigation updated: {updated.name}",
            source="core.investigations",
            investigation_id=updated.id,
        )
        return updated

    def ensure_default(self) -> Investigation:
        """Return the newest open investigation, creating a default one if none."""

        existing = self.list()
        if existing:
            return existing[0]
        return self.create(
            "Default investigation",
            "Created automatically by VELTRIX-ISE.",
        )

    def record_run(self, run: ModuleRun) -> ModuleRun:
        self._workspace.save_run(run)
        if run.investigation_id:
            item = self.get(run.investigation_id)
            if item is not None:
                runs = list(item.metadata.get("runs", []))
                runs.append(run.id)
                self.update(run.investigation_id, metadata={**item.metadata, "runs": runs[-200:]})
        return run


class AssetInventory:
    """Normalised asset inventory."""

    def __init__(self, workspace: Workspace, bus: EventBus) -> None:
        self._workspace = workspace
        self._bus = bus

    def ingest(self, assets: Iterable[Asset], investigation_id: str = "") -> list[Asset]:
        saved: list[Asset] = []
        for asset in assets:
            existing = self._workspace.get_asset(asset.id)
            if existing is not None:
                merged = existing.model_copy(
                    update={
                        "attributes": {**existing.attributes, **asset.attributes},
                        "last_seen": utc_now(),
                    }
                )
                self._workspace.save_asset(merged, investigation_id)
                saved.append(merged)
                continue
            self._workspace.save_asset(asset, investigation_id)
            saved.append(asset)
            self._bus.emit(
                "asset.created",
                f"Asset added: {asset.name}",
                source=f"module.{asset.module}",
                investigation_id=investigation_id,
                asset_id=asset.id,
                module=asset.module,
            )
        return saved

    def get(self, asset_id: str) -> Asset | None:
        return self._workspace.get_asset(asset_id)

    def list(self, investigation_id: str | None = None, module: str | None = None) -> list[Asset]:
        return self._workspace.list_assets(investigation_id, module=module)


class EvidenceManager:
    """Evidence store with integrity verification."""

    def __init__(self, workspace: Workspace, bus: EventBus) -> None:
        self._workspace = workspace
        self._bus = bus

    def ingest(self, evidence: Iterable[Evidence], investigation_id: str = "") -> list[Evidence]:
        saved: list[Evidence] = []
        for item in evidence:
            self._workspace.save_evidence(item, investigation_id)
            saved.append(item)
            self._bus.emit(
                "evidence.created",
                f"Evidence recorded: {item.kind} ({item.module})",
                source=f"module.{item.module}",
                investigation_id=investigation_id,
                evidence_id=item.id,
            )
        return saved

    def get(self, evidence_id: str) -> Evidence | None:
        return self._workspace.get_evidence(evidence_id)

    def list(self, investigation_id: str | None = None) -> list[Evidence]:
        return self._workspace.list_evidence(investigation_id)

    def for_finding(self, finding: Finding) -> list[Evidence]:
        out: list[Evidence] = []
        for ref in finding.evidence_refs:
            item = self.get(ref)
            if item is not None:
                out.append(item)
        return out

    def verify(self, investigation_id: str | None = None) -> EvidenceVerification:
        return self._workspace.verify_evidence(investigation_id)


class FindingsManager:
    """Normalised findings store."""

    def __init__(self, workspace: Workspace, bus: EventBus) -> None:
        self._workspace = workspace
        self._bus = bus

    def ingest(self, findings: Iterable[Finding], investigation_id: str = "") -> list[Finding]:
        saved: list[Finding] = []
        for finding in findings:
            self._workspace.save_finding(finding, investigation_id)
            saved.append(finding)
            self._bus.emit(
                "finding.created",
                f"[{finding.severity.value.upper()}] {finding.title} ({finding.module})",
                source=f"module.{finding.module}",
                investigation_id=investigation_id,
                finding_id=finding.id,
                module=finding.module,
                severity=finding.severity.value,
            )
        return saved

    def get(self, finding_id: str) -> Finding | None:
        return self._workspace.get_finding(finding_id)

    def list(
        self,
        investigation_id: str | None = None,
        *,
        module: str | None = None,
        severity: Severity | None = None,
    ) -> list[Finding]:
        items = self._workspace.list_findings(investigation_id, module=module)
        if severity is not None:
            items = [item for item in items if item.severity == severity]
        return items


class RelationshipManager:
    """Typed relationships between assets and findings."""

    def __init__(self, workspace: Workspace, bus: EventBus) -> None:
        self._workspace = workspace
        self._bus = bus

    def ingest(
        self, relationships: Iterable[Relationship], investigation_id: str = ""
    ) -> list[Relationship]:
        saved: list[Relationship] = []
        for item in relationships:
            self._workspace.save_relationship(item, investigation_id)
            saved.append(item)
            self._bus.emit(
                "relationship.created",
                f"Relationship: {item.label or item.type}",
                source=f"module.{item.module}",
                investigation_id=investigation_id,
                relationship_id=item.id,
            )
        return saved

    def list(self, investigation_id: str | None = None) -> list[Relationship]:
        return self._workspace.list_relationships(investigation_id)


class ReportManager:
    """Generate and store unified reports and analysis documents."""

    def __init__(
        self,
        workspace: Workspace,
        bus: EventBus,
        reports_dir: Path,
        evidence_dir: Path,
        native_dir: Path,
    ) -> None:
        self._workspace = workspace
        self._bus = bus
        self._reports_dir = reports_dir
        self._evidence_dir = evidence_dir
        self._native_dir = native_dir
        for directory in (reports_dir, evidence_dir, native_dir):
            directory.mkdir(parents=True, exist_ok=True)

    @property
    def native_dir(self) -> Path:
        return self._native_dir

    def _safe_stem(self, text: str) -> str:
        cleaned = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in text.lower())
        return "-".join(part for part in cleaned.split("-") if part)[:60] or "report"

    def _stamp(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

    def generate_unified(self, investigation_id: str) -> list[Report]:
        """Build JSON and Markdown reports for one investigation."""

        investigation = self._workspace.get_investigation(investigation_id)
        if investigation is None:
            raise WorkspaceError(f"investigation not found: {investigation_id}")
        findings = self._workspace.list_findings(investigation_id)
        assets = self._workspace.list_assets(investigation_id)
        evidence = self._workspace.list_evidence(investigation_id)
        relationships = self._workspace.list_relationships(investigation_id)
        verification = self._workspace.verify_evidence(investigation_id)
        runs = [run for run in self._workspace.list_runs(investigation_id)]

        severity_counts = {severity.value: 0 for severity in ORDERED_SEVERITIES}
        module_counts: dict[str, int] = {}
        claim_counts: dict[str, int] = {}
        for finding in findings:
            severity_counts[finding.severity.value] = (
                severity_counts.get(finding.severity.value, 0) + 1
            )
            module_counts[finding.module] = module_counts.get(finding.module, 0) + 1
            claim = finding.provenance.claim_type.value
            claim_counts[claim] = claim_counts.get(claim, 0) + 1

        assets_by_id = {asset.id: asset for asset in assets}
        document: dict[str, Any] = {
            "schema_version": "1.0",
            "document": "veltrix-unified-report",
            "generated_at": utc_now(),
            "investigation": investigation.model_dump(mode="json"),
            "summary": {
                "findings": len(findings),
                "severity": severity_counts,
                "by_module": module_counts,
                "by_claim_type": claim_counts,
                "assets": len(assets),
                "evidence": len(evidence),
                "evidence_integrity": verification.model_dump(mode="json"),
                "relationships": len(relationships),
            },
            "findings": [
                {
                    "id": f.id,
                    "module": f.module,
                    "native_id": f.native_id,
                    "title": f.title,
                    "description": f.description,
                    "severity": f.severity.value,
                    "confidence": f.confidence,
                    "verification": f.verification,
                    "claim_type": f.provenance.claim_type.value,
                    "asset": (
                        assets_by_id[f.asset_ref].model_dump(mode="json")
                        if f.asset_ref and f.asset_ref in assets_by_id
                        else None
                    ),
                    "evidence_refs": list(f.evidence_refs),
                    "timestamp": f.timestamp,
                    "impact": f.impact,
                    "remediation": f.remediation,
                    "provenance": f.provenance.model_dump(mode="json"),
                }
                for f in findings
            ],
            "assets": [asset.model_dump(mode="json") for asset in assets],
            "evidence": [
                {
                    **item.model_dump(mode="json"),
                    "integrity_ok": item.verify(),
                }
                for item in evidence
            ],
            "relationships": [r.model_dump(mode="json") for r in relationships],
            "module_runs": [run.model_dump(mode="json") for run in runs],
            "limitations": [
                "Findings are reported as their source engine produced them. "
                "Claim strength (observed / inferred / hypothesis) is recorded per finding.",
                "Evidence content is preserved as captured; SHA-256 digests allow integrity checks.",
            ],
        }
        # The random suffix keeps two reports generated in the same second from
        # overwriting each other's files.
        stem = f"report-{self._safe_stem(investigation.name)}-{self._stamp()}-{uuid.uuid4().hex[:6]}"
        json_path = self._reports_dir / f"{stem}.json"
        md_path = self._reports_dir / f"{stem}.md"
        json_path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        md_path.write_text(self._render_markdown(document), encoding="utf-8")

        reports: list[Report] = []
        for fmt, path in (("json", json_path), ("md", md_path)):
            report = Report(
                id=new_id("rpt"),
                investigation_id=investigation_id,
                kind="unified",
                title=f"Unified report: {investigation.name}",
                format=fmt,
                path=str(path),
                module="veltrix",
                summary={
                    "findings": len(findings),
                    "severity": severity_counts,
                    "assets": len(assets),
                    "evidence": len(evidence),
                    "relationships": len(relationships),
                },
            )
            self._workspace.save_report(report)
            reports.append(report)
        self._bus.emit(
            "report.generated",
            f"Unified report generated for {investigation.name} ({len(findings)} findings)",
            source="core.reports",
            investigation_id=investigation_id,
            path=str(json_path),
        )
        return reports

    def save_analysis_report(
        self,
        investigation_id: str,
        *,
        title: str,
        module: str,
        data: dict[str, Any],
        kind: str = "nexus_analysis",
    ) -> Report:
        """Persist an analysis document produced by a module as JSON and return its record."""

        stem = f"analysis-{self._safe_stem(title)}-{self._stamp()}-{uuid.uuid4().hex[:6]}"
        path = self._reports_dir / f"{stem}.json"
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        report = Report(
            id=new_id("rpt"),
            investigation_id=investigation_id,
            kind=kind or "nexus_analysis",
            title=title,
            format="json",
            path=str(path),
            module=module,
            summary={
                key: data.get(key)
                for key in ("summary",)
                if isinstance(data.get(key), dict)
            },
        )
        self._workspace.save_report(report)
        self._bus.emit(
            "report.generated",
            f"NEXUS analysis saved: {title}",
            source="core.reports",
            investigation_id=investigation_id,
            path=str(path),
        )
        return report

    def list(self, investigation_id: str | None = None) -> list[Report]:
        return self._workspace.list_reports(investigation_id)

    def get(self, report_id: str) -> Report | None:
        return self._workspace.get_report(report_id)

    def read(self, report: Report, limit: int = 400_000) -> str:
        """Read a report body as untrusted text, bounded in size."""

        try:
            path = Path(report.path).resolve()
            path.relative_to(self._reports_dir.resolve())
        except (OSError, ValueError):
            return "Report file is outside the workspace reports directory."
        if not path.is_file():
            return "Report file is missing."
        text = path.read_text(encoding="utf-8", errors="replace")
        return text[:limit]

    @staticmethod
    def _render_markdown(document: dict[str, Any]) -> str:
        inv = document["investigation"]
        summary = document["summary"]
        lines = [
            f"# VELTRIX-ISE unified report — {inv['name']}",
            "",
            f"- Generated: {document['generated_at']}",
            f"- Investigation: {inv['id']}",
            f"- Schema version: {document['schema_version']}",
            "",
            "## Summary",
            "",
            f"- Findings: {summary['findings']}",
            f"- Assets: {summary['assets']}",
            f"- Evidence items: {summary['evidence']} "
            f"(valid digests: {summary['evidence_integrity']['valid']}, "
            f"invalid: {summary['evidence_integrity']['invalid']})",
            f"- Relationships: {summary['relationships']}",
            "- Severity: "
            + ", ".join(f"{k} {v}" for k, v in summary["severity"].items() if v),
            "- By module: "
            + (", ".join(f"{k} {v}" for k, v in sorted(summary["by_module"].items())) or "none"),
            "- Claim types: "
            + (", ".join(f"{k} {v}" for k, v in sorted(summary["by_claim_type"].items())) or "none"),
            "",
            "## Findings",
            "",
        ]
        if not document["findings"]:
            lines.append("No findings recorded.")
        for number, finding in enumerate(document["findings"], start=1):
            asset = finding.get("asset") or {}
            lines += [
                f"### {number}. [{finding['severity'].upper()}] {finding['title']}",
                "",
                f"- Module: {finding['module']} (native id `{finding['native_id']}`)",
                f"- Claim type: {finding['claim_type']} (verification: {finding['verification'] or 'n/a'})",
                f"- Confidence: {finding['confidence']}",
                f"- Asset: {asset.get('name', finding.get('asset_ref') or 'n/a')}",
                f"- Timestamp: {finding['timestamp']}",
                f"- Evidence references: {', '.join(finding['evidence_refs']) or 'none'}",
                "",
                finding["description"] or "_No description._",
                "",
            ]
            if finding.get("impact"):
                lines += [f"**Impact:** {finding['impact']}", ""]
            if finding.get("remediation"):
                lines += ["**Remediation:**", "", finding["remediation"], ""]
            provenance = finding["provenance"]
            lines += [
                f"_Provenance: engine {provenance.get('engine') or provenance.get('module')} "
                f"{provenance.get('engine_version', '')}; method {provenance.get('method', '')}_",
                "",
            ]
        lines += ["## Limitations", ""]
        lines += [f"- {item}" for item in document.get("limitations", [])]
        lines.append("")
        return "\n".join(lines)

    @staticmethod
    def preview_html(report: Report, content: str) -> str:
        """Safe HTML preview text (escaped, never interpreted)."""

        escaped = html.escape(content[:200_000])
        return (
            f"<h3>{html.escape(report.title)}</h3>"
            f"<p><b>Kind:</b> {html.escape(report.kind)} · <b>Format:</b> {html.escape(report.format)}"
            f" · <b>Path:</b> {html.escape(report.path)}</p>"
            f"<pre style='white-space:pre-wrap'>{escaped}</pre>"
        )


def _safe_params(params: dict[str, Any] | None) -> dict[str, Any]:
    """Keep run parameters JSON-serialisable and bounded (no secrets by design)."""

    out: dict[str, Any] = {}
    for key, value in dict(params or {}).items():
        key_text = clean_text(key, 64)
        if isinstance(value, (str, int, float, bool)) or value is None:
            out[key_text] = value if not isinstance(value, str) else clean_text(value, 500)
        elif isinstance(value, (list, tuple)):
            out[key_text] = [clean_text(item, 500) for item in list(value)[:100]]
        else:
            out[key_text] = clean_text(value, 500)
    return out


class SharedServices:
    """Bundle of the shared managers."""

    def __init__(self, workspace: Workspace, bus: EventBus, home: Path) -> None:
        self.investigations = InvestigationManager(workspace, bus)
        self.assets = AssetInventory(workspace, bus)
        self.evidence = EvidenceManager(workspace, bus)
        self.findings = FindingsManager(workspace, bus)
        self.relationships = RelationshipManager(workspace, bus)
        self.reports = ReportManager(
            workspace,
            bus,
            home / "reports",
            home / "evidence",
            home / "reports" / "native",
        )

    def ingest_payload(self, payload: ModulePayload, investigation_id: str) -> dict[str, int]:
        """Persist all normalised entities of one payload.

        Order matters: assets first, then findings, evidence and relationships,
        so every reference resolves.
        """

        assets = self.assets.ingest(payload.assets, investigation_id)
        findings = self.findings.ingest(payload.findings, investigation_id)
        evidence = self.evidence.ingest(payload.evidence, investigation_id)
        relationships = self.relationships.ingest(payload.relationships, investigation_id)
        if investigation_id:
            investigation = self.investigations.get(investigation_id)
            if investigation is not None:
                merged_assets = list(dict.fromkeys(investigation.asset_ids + [a.id for a in assets]))
                merged_findings = list(
                    dict.fromkeys(investigation.finding_ids + [f.id for f in findings])
                )
                self.investigations.update(
                    investigation_id,
                    asset_ids=merged_assets,
                    finding_ids=merged_findings,
                )
        return {
            "assets": len(assets),
            "findings": len(findings),
            "evidence": len(evidence),
            "relationships": len(relationships),
        }

    def record_result(
        self,
        result: ModuleResult,
        investigation_id: str,
        params: dict[str, Any] | None = None,
    ) -> ModuleRun:
        payload = result.payload
        counts = {
            "assets": len(payload.assets) if payload else 0,
            "findings": len(payload.findings) if payload else 0,
            "evidence": len(payload.evidence) if payload else 0,
            "relationships": len(payload.relationships) if payload else 0,
        }
        artifacts = list(result.artifacts) + (list(payload.artifacts) if payload else [])
        run = ModuleRun(
            id=new_id("run"),
            investigation_id=investigation_id,
            module=result.module,
            operation=result.operation,
            params=_safe_params(params),
            status="ok" if result.ok else "failed",
            summary=result.summary,
            error=result.error,
            finished_at=utc_now(),
            artifacts=artifacts,
            finding_count=counts["findings"],
            asset_count=counts["assets"],
            evidence_count=counts["evidence"],
            relationship_count=counts["relationships"],
        )
        return self.investigations.record_run(run)
