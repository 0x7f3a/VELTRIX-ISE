"""Local API gateway (FastAPI).

The API exposes the same controller the GUI and CLI use. It binds to
``127.0.0.1`` by default. Permission checks still apply: module operations,
file reads and authorization are enforced by the core, not by the transport.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from veltrix import APP_NAME, SCHEMA_VERSION, __version__
from veltrix.app import VeltrixApp
from veltrix.core.errors import ModuleError, PermissionDenied, WorkspaceError

__all__ = ["create_api"]


class RunRequest(BaseModel):
    operation: str = Field(min_length=1, max_length=80)
    params: dict[str, Any] = Field(default_factory=dict)
    investigation_id: str | None = Field(default=None, max_length=80)


class InvestigationRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    scope: str = Field(default="", max_length=1000)


def _result_body(result: Any) -> dict[str, Any]:
    payload = result.payload
    return {
        "ok": result.ok,
        "module": result.module,
        "operation": result.operation,
        "summary": result.summary,
        "error": result.error,
        "duration_seconds": result.duration_seconds,
        "artifacts": list(result.artifacts) + (list(payload.artifacts) if payload else []),
        "counts": {
            "assets": len(payload.assets) if payload else 0,
            "findings": len(payload.findings) if payload else 0,
            "evidence": len(payload.evidence) if payload else 0,
            "relationships": len(payload.relationships) if payload else 0,
        },
        "report_kind": payload.report_kind if payload else "",
    }


def create_api(app: VeltrixApp) -> FastAPI:
    """Create the FastAPI application bound to *app*."""

    api = FastAPI(
        title=f"{APP_NAME} local API",
        version=__version__,
        description="Local automation gateway for VELTRIX-ISE. Uses the same permission checks as the GUI.",
    )

    @api.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "application": APP_NAME,
            "version": __version__,
            "schema_version": SCHEMA_VERSION,
            "workspace": str(app.home),
        }

    @api.get("/modules")
    def modules() -> dict[str, Any]:
        return {"modules": [info.to_dict() for info in app.module_infos()]}

    @api.post("/modules/{name}/start")
    def start_module(name: str) -> dict[str, Any]:
        try:
            info = app.modules.start(name)
        except ModuleError as exc:
            status = 404 if "unknown module" in str(exc) else 409
            raise HTTPException(status_code=status, detail=str(exc)) from exc
        return info.to_dict()

    @api.post("/modules/{name}/run")
    def run_module(name: str, request: RunRequest) -> dict[str, Any]:
        result = app.run_module(
            name,
            request.operation,
            request.params,
            investigation_id=request.investigation_id,
        )
        if not result.ok and result.error.startswith("unknown module"):
            raise HTTPException(status_code=404, detail=result.error)
        return _result_body(result)

    @api.get("/investigations")
    def list_investigations() -> dict[str, Any]:
        items = app.services.investigations.list()
        return {"investigations": [item.model_dump(mode="json") for item in items]}

    @api.post("/investigations", status_code=201)
    def create_investigation(request: InvestigationRequest) -> dict[str, Any]:
        item = app.create_investigation(request.name, request.description, request.scope)
        return item.model_dump(mode="json")

    @api.get("/investigations/{investigation_id}")
    def get_investigation(investigation_id: str) -> dict[str, Any]:
        item = app.services.investigations.get(investigation_id)
        if item is None:
            raise HTTPException(status_code=404, detail="investigation not found")
        return {
            "investigation": item.model_dump(mode="json"),
            "counts": {
                "findings": len(app.services.findings.list(investigation_id)),
                "assets": len(app.services.assets.list(investigation_id)),
                "evidence": len(app.services.evidence.list(investigation_id)),
                "relationships": len(app.services.relationships.list(investigation_id)),
                "reports": len(app.services.reports.list(investigation_id)),
            },
        }

    @api.get("/investigations/{investigation_id}/findings")
    def investigation_findings(
        investigation_id: str, module: str | None = None, severity: str | None = None
    ) -> dict[str, Any]:
        if app.services.investigations.get(investigation_id) is None:
            raise HTTPException(status_code=404, detail="investigation not found")
        items = app.services.findings.list(investigation_id, module=module)
        if severity:
            items = [item for item in items if item.severity.value == severity.lower()]
        return {"findings": [item.model_dump(mode="json") for item in items]}

    @api.get("/investigations/{investigation_id}/assets")
    def investigation_assets(investigation_id: str) -> dict[str, Any]:
        if app.services.investigations.get(investigation_id) is None:
            raise HTTPException(status_code=404, detail="investigation not found")
        return {
            "assets": [
                item.model_dump(mode="json")
                for item in app.services.assets.list(investigation_id)
            ]
        }

    @api.get("/investigations/{investigation_id}/relationships")
    def investigation_relationships(investigation_id: str) -> dict[str, Any]:
        if app.services.investigations.get(investigation_id) is None:
            raise HTTPException(status_code=404, detail="investigation not found")
        return {
            "relationships": [
                item.model_dump(mode="json")
                for item in app.services.relationships.list(investigation_id)
            ]
        }

    @api.get("/investigations/{investigation_id}/evidence")
    def investigation_evidence(investigation_id: str) -> dict[str, Any]:
        if app.services.investigations.get(investigation_id) is None:
            raise HTTPException(status_code=404, detail="investigation not found")
        items = app.services.evidence.list(investigation_id)
        return {
            "evidence": [
                {**item.model_dump(mode="json"), "integrity_ok": item.verify()} for item in items
            ]
        }

    @api.get("/investigations/{investigation_id}/evidence/verify")
    def verify_evidence(investigation_id: str) -> dict[str, Any]:
        if app.services.investigations.get(investigation_id) is None:
            raise HTTPException(status_code=404, detail="investigation not found")
        return app.services.evidence.verify(investigation_id).model_dump(mode="json")

    @api.post("/investigations/{investigation_id}/report")
    def generate_report(investigation_id: str) -> dict[str, Any]:
        try:
            reports = app.generate_report(investigation_id)
        except WorkspaceError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"reports": [item.model_dump(mode="json") for item in reports]}

    @api.post("/investigations/{investigation_id}/nexus")
    def nexus_analysis(investigation_id: str) -> dict[str, Any]:
        result = app.visualize_with_nexus(investigation_id)
        if not result.ok:
            raise HTTPException(status_code=409, detail=result.error or "NEXUS analysis failed")
        body = _result_body(result)
        raw = result.raw if isinstance(result.raw, dict) else {}
        body["summary_block"] = raw.get("summary", {})
        body["correlations"] = len(raw.get("correlations", []))
        return body

    @api.get("/findings")
    def all_findings(
        module: str | None = None,
        severity: str | None = None,
        investigation_id: str | None = Query(default=None),
    ) -> dict[str, Any]:
        items = app.services.findings.list(investigation_id, module=module)
        if severity:
            items = [item for item in items if item.severity.value == severity.lower()]
        return {"findings": [item.model_dump(mode="json") for item in items]}

    @api.get("/findings/{finding_id}")
    def finding_detail(finding_id: str) -> dict[str, Any]:
        item = app.services.findings.get(finding_id)
        if item is None:
            raise HTTPException(status_code=404, detail="finding not found")
        evidence = app.services.evidence.for_finding(item)
        return {
            "finding": item.model_dump(mode="json"),
            "evidence": [{**ev.model_dump(mode="json"), "integrity_ok": ev.verify()} for ev in evidence],
        }

    @api.get("/reports")
    def list_reports(investigation_id: str | None = None) -> dict[str, Any]:
        items = app.services.reports.list(investigation_id)
        return {"reports": [item.model_dump(mode="json") for item in items]}

    @api.get("/reports/{report_id}")
    def report_detail(report_id: str) -> dict[str, Any]:
        item = app.services.reports.get(report_id)
        if item is None:
            raise HTTPException(status_code=404, detail="report not found")
        return {**item.model_dump(mode="json"), "content": app.services.reports.read(item, 100_000)}

    @api.exception_handler(PermissionDenied)
    def permission_handler(_request: Any, exc: PermissionDenied) -> Any:  # pragma: no cover
        from fastapi.responses import JSONResponse

        return JSONResponse(status_code=403, content={"detail": str(exc)})

    return api
