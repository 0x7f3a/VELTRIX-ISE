"""NETFORGE adapter — network security simulation and validation.

Upstream: https://github.com/0x7f3a/NETFORGE (MIT, NETFORGE contributors)

Classification: **GUI + library** (hybrid). The PySide6 desktop application is
the native entry point (``netforge`` / ``netforge.ui.app:run``); the engine
(topology model, reachability, simulation, analysis, findings, storage,
reporting) is pure standard-library Python under ``netforge.core``.

Integration:

* The core engine runs in process through its public functions
  (``netforge.core.models.Project``, ``netforge.core.samples``,
  ``netforge.core.analysis.analyze_project``, ``netforge.core.reporting``).
  Sample projects, user JSON projects and the live project of the embedded GUI
  can all be analysed and sent to the shared findings system.
* The native NETFORGE window is embedded unchanged as a widget inside the
  VELTRIX-ISE workspace (``create_gui_widget``). It keeps its own logic, views,
  undo/redo, simulation, report export and theme.
* Storage is isolated: the adapter points NETFORGE's SQLite store at
  ``<veltrix home>/engines/netforge/netforge.db`` through the engine's own
  documented ``NETFORGE_DB`` environment variable.

Safety scope: NETFORGE is an abstract, non-destructive model. It sends no
packets and touches no network. Findings derived from the model are recorded
with claim type ``inferred``.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

from veltrix.core import engines
from veltrix.core.module_api import (
    ModuleAdapter,
    ModuleContext,
    ModuleKind,
    ModulePayload,
    ModuleResult,
    OperationSpec,
    ProbeResult,
    failure,
)
from veltrix.core.schemas import (
    Asset,
    ClaimType,
    Evidence,
    Finding,
    Provenance,
    Relationship,
    clean_text,
    make_evidence,
    normalize_severity,
    stable_id,
)

__all__ = ["NetforgeAdapter"]

_OPERATIONS: dict[str, OperationSpec] = {
    "list_samples": OperationSpec(
        name="list_samples",
        description="List the bundled NETFORGE sample topologies.",
    ),
    "analyze_sample": OperationSpec(
        name="analyze_sample",
        description="Run NETFORGE analysis on a bundled sample topology (branch-flat, enterprise-dmz, hardened-campus).",
        params=("sample_id",),
    ),
    "analyze_project": OperationSpec(
        name="analyze_project",
        description="Run NETFORGE analysis on a project document (the JSON form of a NETFORGE project).",
        params=("project",),
    ),
    "analyze_file": OperationSpec(
        name="analyze_file",
        description="Run NETFORGE analysis on an exported project JSON file.",
        params=("path",),
    ),
}


class NetforgeAdapter(ModuleAdapter):
    name = "netforge"
    title = "NETFORGE"
    description = "Network security simulation and validation workstation (topology, reachability, scenarios, findings)."
    kind = ModuleKind.HYBRID
    engine_repo = "NETFORGE"
    entry_point = "netforge (netforge.ui.app:run) / python -m netforge"

    def __init__(self) -> None:
        self._started = False
        self._version = ""
        self._models: Any = None
        self._samples: Any = None
        self._analysis: Any = None
        self._reporting: Any = None
        self._previous_db_env: str | None = None
        self._db_path: str | None = None
        self._gui_window: Any = None

    @property
    def operations(self) -> dict[str, OperationSpec]:
        return _OPERATIONS

    def probe(self) -> ProbeResult:
        try:
            root = engines.engine_import_root("NETFORGE")
        except Exception as exc:  # noqa: BLE001
            return ProbeResult(available=False, reason=str(exc))
        if not (root / "netforge" / "core").is_dir():
            return ProbeResult(
                available=False,
                reason=f"NETFORGE package not found at {root}. Clone the repository into engines/NETFORGE.",
            )
        try:
            engines.ensure_engine_path("NETFORGE")
            import netforge
            from netforge.core.analysis import analyze_project as _analyze  # noqa: F401
            from netforge.core.samples import get_sample as _sample  # noqa: F401

            details: dict[str, Any] = {"import_root": str(root), "engine": "core library"}
            try:
                import PySide6  # noqa: F401
                from netforge.ui import main_window as _mw  # noqa: F401

                details["gui_available"] = True
            except Exception as gui_exc:  # noqa: BLE001 - GUI may be unavailable headless
                details["gui_available"] = False
                details["gui_reason"] = f"{type(gui_exc).__name__}: {gui_exc}"
            return ProbeResult(
                available=True,
                version=netforge.__version__,
                entry_point=self.entry_point,
                details=details,
            )
        except Exception as exc:  # noqa: BLE001
            return ProbeResult(available=False, reason=f"{type(exc).__name__}: {exc}")

    def start(self, ctx: ModuleContext) -> None:
        engines.ensure_engine_path("NETFORGE")
        import netforge
        from netforge.core import analysis, models, reporting, samples

        self._models = models
        self._samples = samples
        self._analysis = analysis
        self._reporting = reporting
        self._version = netforge.__version__
        self._previous_db_env = os.environ.get("NETFORGE_DB")
        self._db_path = str(ctx.engine_home("netforge") / "netforge.db")
        os.environ["NETFORGE_DB"] = self._db_path
        self._started = True
        ctx.emit(self.name, f"NETFORGE {self._version} ready (core engine + native GUI)")

    def stop(self) -> None:
        if self._previous_db_env is None:
            os.environ.pop("NETFORGE_DB", None)
        else:
            os.environ["NETFORGE_DB"] = self._previous_db_env
        self._started = False
        self._db_path = None
        self._gui_window = None

    # -- execution --------------------------------------------------------

    def run(self, operation: str, params: dict[str, Any], ctx: ModuleContext) -> ModuleResult:
        if not self._started:
            return failure(self.name, operation, "NETFORGE adapter is not started")
        if operation == "list_samples":
            samples = [
                {"id": item["id"], "name": item["name"], "summary": item["summary"]}
                for item in self._samples.SAMPLES
            ]
            return ModuleResult(
                ok=True,
                module=self.name,
                operation=operation,
                summary=f"{len(samples)} bundled sample topology(ies)",
                raw={"samples": samples},
            )
        if operation == "analyze_sample":
            sample_id = clean_text(params.get("sample_id", "branch-flat"), 60)
            valid = {item["id"] for item in self._samples.SAMPLES}
            if sample_id not in valid:
                return failure(
                    self.name,
                    operation,
                    f"unknown sample {sample_id!r} (valid: {', '.join(sorted(valid))})",
                )
            project = self._samples.get_sample(sample_id)
            return self._analyze_project(project, ctx, operation, source=f"sample {sample_id}")
        if operation == "analyze_project":
            data = params.get("project")
            if not isinstance(data, dict):
                return failure(self.name, operation, "project must be a JSON object (NETFORGE project document)")
            try:
                project = self._models.Project.from_dict(data)
            except Exception as exc:  # noqa: BLE001 - untrusted imported project
                return failure(self.name, operation, f"invalid NETFORGE project: {exc}")
            return self._analyze_project(project, ctx, operation, source="project document")
        if operation == "analyze_file":
            raw_path = clean_text(params.get("path", ""), 2048)
            if not raw_path:
                return failure(self.name, operation, "a project file path is required")
            try:
                path = ctx.permissions.check_read_path(raw_path)
            except Exception as exc:  # noqa: BLE001
                return failure(self.name, operation, str(exc))
            if not path.is_file():
                return failure(self.name, operation, f"not a file: {path}")
            if path.stat().st_size > 8 * 1024 * 1024:
                return failure(self.name, operation, "project file is too large (limit 8 MB)")
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001 - unreadable or malformed JSON
                return failure(self.name, operation, f"cannot load NETFORGE project: {exc}")
            try:
                project = self._models.Project.from_dict(data)
            except Exception as exc:  # noqa: BLE001 - unsupported project document
                return failure(self.name, operation, f"invalid NETFORGE project: {exc}")
            return self._analyze_project(project, ctx, operation, source=f"file {path.name}")
        return failure(self.name, operation, f"unknown operation {operation!r}")

    def _analyze_project(
        self, project: Any, ctx: ModuleContext, operation: str, *, source: str
    ) -> ModuleResult:
        try:
            problems = project.validate() if hasattr(project, "validate") else []
        except Exception:  # noqa: BLE001
            problems = []
        bundle = self._analysis.analyze_project(project)
        report = self._reporting.build_report(project, bundle, "combined")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")[:-3]
        artifacts: list[str] = []
        try:
            native = ctx.artifacts_dir / f"netforge-{stamp}.json"
            native.write_text(
                self._reporting.report_to_json(report), encoding="utf-8"
            )
            artifacts.append(str(native))
        except OSError as exc:
            ctx.logger.warning("could not write NETFORGE native report: %s", exc)

        normalised = self._normalise(project, bundle, report)
        normalised.artifacts = artifacts
        red_score, red_grade = bundle.posture_for("red")
        blue_score, blue_grade = bundle.posture_for("blue")
        summary = (
            f"NETFORGE analysed '{clean_text(project.name, 120)}' ({source}): "
            f"Red {red_score}/100 ({red_grade}), Blue {blue_score}/100 ({blue_grade}), "
            f"{len(normalised.findings)} finding(s), {len(project.devices)} device(s), "
            f"{len(project.links)} link(s)"
        )
        ctx.emit(self.name, summary)
        for problem in problems[:10]:
            ctx.emit(self.name, f"validation: {clean_text(problem, 300)}", level="warning")
        ctx.audit.record(
            "netforge.analyze",
            allowed=True,
            project=clean_text(project.name, 120),
            source=source,
            findings=len(normalised.findings),
        )
        return ModuleResult(
            ok=True,
            module=self.name,
            operation=operation,
            summary=summary,
            payload=normalised,
            artifacts=artifacts,
            raw={
                "project": clean_text(project.name, 120),
                "red": {"score": red_score, "grade": red_grade},
                "blue": {"score": blue_score, "grade": blue_grade},
                "findings": len(normalised.findings),
            },
        )

    # -- normalisation ----------------------------------------------------

    def _normalise(self, project: Any, bundle: Any, report: dict[str, Any]) -> ModulePayload:
        captured_at = clean_text(bundle.generated_at or _now(), 40)
        project_name = clean_text(project.name, 120)

        assets: dict[str, Asset] = {}
        device_asset: dict[str, Asset] = {}

        for device in project.devices:
            name = clean_text(device.name, 200) or clean_text(device.id, 100)
            zone_name = clean_text(project.zone_name(device.zone), 200) if hasattr(project, "zone_name") else ""
            asset = Asset(
                id=stable_id("ast", self.name, "device", project_name, name),
                module=self.name,
                type="device",
                name=name,
                attributes={
                    "kind": clean_text(device.kind, 40),
                    "zone": zone_name,
                    "criticality": clean_text(device.criticality, 40),
                    "project": project_name,
                },
                first_seen=captured_at,
                last_seen=captured_at,
                provenance=Provenance(
                    module=self.name,
                    engine="NETFORGE",
                    engine_version=self._version,
                    method="abstract topology model",
                    claim_type=ClaimType.INFERRED,
                    native_id=clean_text(device.id, 100),
                    native={},
                    captured_at=captured_at,
                ),
            )
            assets[asset.id] = asset
            device_asset[device.id] = asset

        evidence: list[Evidence] = []
        findings: list[Finding] = []
        unique: dict[str, Any] = {}
        for mode in ("red", "blue"):
            for item in bundle.findings_for(mode):
                unique.setdefault(item.fingerprint or item.id, item)

        for item in unique.values():
            affected_assets = [device_asset[did] for did in item.affected_devices if did in device_asset]
            asset_ref = affected_assets[0].id if affected_assets else None
            finding_id = stable_id("fnd", self.name, item.code, item.fingerprint or item.id)
            content = json.dumps(
                {
                    "project": project_name,
                    "evidence": list(item.evidence),
                    "score_breakdown": list(item.score_breakdown),
                    "risk_score": item.risk_score,
                    "perspective": item.perspective,
                },
                ensure_ascii=False,
                indent=2,
            )
            record = make_evidence(
                module=self.name,
                kind="model_evidence",
                description=f"NETFORGE model and simulation evidence for {clean_text(item.code, 80)}",
                content=content,
                uri=f"netforge://project/{clean_text(project.id, 80)}/finding/{clean_text(item.id, 80)}",
                finding_refs=[finding_id],
                evidence_id=stable_id("ev", self.name, finding_id),
                captured_at=captured_at,
                provenance=Provenance(
                    module=self.name,
                    engine="NETFORGE",
                    engine_version=self._version,
                    method="model evidence and deterministic simulation",
                    claim_type=ClaimType.INFERRED,
                    native_id=clean_text(item.id, 80),
                    native={},
                    captured_at=captured_at,
                ),
                attributes={
                    "risk_score": item.risk_score,
                    "perspective": clean_text(item.perspective, 20),
                    "category": clean_text(item.category, 80),
                },
            )
            evidence.append(record)
            findings.append(
                Finding(
                    id=finding_id,
                    module=self.name,
                    native_id=clean_text(item.id, 80) or clean_text(item.code, 80),
                    asset_ref=asset_ref,
                    title=clean_text(item.title, 400),
                    description=clean_text(item.description, 8000),
                    severity=normalize_severity(item.severity),
                    confidence=max(0.0, min(1.0, float(item.risk_score) / 100.0)),
                    verification="",
                    evidence_refs=[record.id],
                    timestamp=captured_at,
                    remediation=clean_text(item.remediation, 4000),
                    impact=clean_text(item.why_it_matters, 4000),
                    provenance=Provenance(
                        module=self.name,
                        engine="NETFORGE",
                        engine_version=self._version,
                        method=f"abstract network model analysis ({clean_text(item.category, 80)})",
                        claim_type=ClaimType.INFERRED,
                        native_id=clean_text(item.id, 80),
                        native={
                            "id": clean_text(item.id, 80),
                            "code": clean_text(item.code, 80),
                            "category": clean_text(item.category, 80),
                            "perspective": clean_text(item.perspective, 20),
                            "risk_score": item.risk_score,
                            "score_breakdown": [clean_text(line, 300) for line in item.score_breakdown][:20],
                            "affected_devices": [clean_text(device_asset[did].name, 200) for did in item.affected_devices if did in device_asset][:50],
                            "affected_segments": [clean_text(seg, 200) for seg in item.affected_segments][:50],
                        },
                        captured_at=captured_at,
                    ),
                    attributes={
                        "code": clean_text(item.code, 80),
                        "risk_score": item.risk_score,
                        "perspective": clean_text(item.perspective, 20),
                        "category": clean_text(item.category, 80),
                    },
                )
            )

        relationships: dict[str, Relationship] = {}
        for link in project.links:
            if not link.enabled:
                continue
            source_asset = device_asset.get(link.a_device)
            target_asset = device_asset.get(link.b_device)
            if source_asset is None or target_asset is None or source_asset.id == target_asset.id:
                continue
            rel_id = stable_id("rel", self.name, "link", source_asset.id, target_asset.id)
            label = clean_text(link.label, 120) or "network link"
            relationships[rel_id] = Relationship(
                id=rel_id,
                module=self.name,
                type="network_link",
                source_ref=source_asset.id,
                target_ref=target_asset.id,
                label=label,
                provenance=Provenance(
                    module=self.name,
                    engine="NETFORGE",
                    engine_version=self._version,
                    method="topology link",
                    claim_type=ClaimType.INFERRED,
                    native_id=clean_text(link.id, 80),
                    native={"a_iface": clean_text(link.a_iface, 60), "b_iface": clean_text(link.b_iface, 60)},
                    captured_at=captured_at,
                ),
                created_at=captured_at,
            )

        for path in bundle.flows:
            if not path.reachable:
                continue
            source_asset = device_asset.get(path.entry_device)
            target_asset = device_asset.get(path.target_device)
            if source_asset is None or target_asset is None or source_asset.id == target_asset.id:
                continue
            rel_id = stable_id(
                "rel",
                self.name,
                "attack_path",
                clean_text(path.scenario_id, 60),
                source_asset.id,
                target_asset.id,
                clean_text(path.service, 40),
            )
            if rel_id in relationships:
                continue
            label = (
                f"reachable: {clean_text(path.scenario_id, 60)} — {source_asset.name} -> "
                f"{target_asset.name} ({clean_text(path.service_label, 60)})"
            )
            relationships[rel_id] = Relationship(
                id=rel_id,
                module=self.name,
                type="attack_path",
                source_ref=source_asset.id,
                target_ref=target_asset.id,
                label=label,
                provenance=Provenance(
                    module=self.name,
                    engine="NETFORGE",
                    engine_version=self._version,
                    method=f"reachability simulation scenario {clean_text(path.scenario_id, 60)}",
                    claim_type=ClaimType.INFERRED,
                    native_id=rel_id,
                    native={
                        "scenario_id": clean_text(path.scenario_id, 60),
                        "service": clean_text(path.service, 40),
                        "exposure": clean_text(path.exposure, 40),
                        "risk": path.risk,
                        "inspected": bool(path.inspected),
                        "monitored": bool(path.monitored),
                        "logged": bool(path.logged),
                    },
                    captured_at=captured_at,
                ),
                created_at=captured_at,
            )

        return ModulePayload(
            assets=list(assets.values()),
            findings=findings,
            evidence=evidence,
            relationships=list(relationships.values()),
            raw=report,
        )

    # -- embedded GUI -----------------------------------------------------

    def apply_theme(self, app: Any) -> None:
        try:
            from netforge.ui import theme

            theme.apply_theme(app)
        except Exception:  # noqa: BLE001 - theme is optional
            pass

    def create_gui_widget(self, app: Any, parent: Any = None) -> Any:
        engines.ensure_engine_path("NETFORGE")
        # Never let the embedded workstation write its SQLite store into the
        # engine checkout: it must use the workspace database prepared by start().
        if self._db_path:
            os.environ["NETFORGE_DB"] = self._db_path
        from netforge.ui import theme

        theme.apply_theme(app)
        from netforge.ui.main_window import MainWindow

        window = MainWindow(parent if parent is not None else None)
        if parent is not None:
            # The engine constructs its main window as a top-level window. Turn it into an
            # ordinary child widget so it lives inside the VELTRIX workspace, not in its own
            # OS window. The engine code itself is not modified.
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QWidget

            window.setWindowFlags(Qt.WindowType.Widget)
            window.setParent(parent, Qt.WindowType.Widget)
            window.setMinimumSize(QWidget().minimumSize())
        self._gui_window = window
        return window

    def shutdown_gui_widget(self, widget: Any) -> None:
        if widget is self._gui_window:
            self._gui_window = None
        try:
            if getattr(widget, "store", None) is not None:
                pass
            widget.dirty = False  # avoid a blocking save prompt during shutdown
        except Exception:  # noqa: BLE001
            pass
        super().shutdown_gui_widget(widget)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
