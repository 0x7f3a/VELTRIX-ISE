"""NEXUS adapter — shared intelligence and visualisation engine.

Upstream: https://github.com/0x7f3a/NEXUS (MIT, 0x7f3a)

Classification: **GUI + library** (hybrid). Native entry point: ``nexus`` /
``nexus.desktop.launcher:main`` (PySide6 desktop application). The engine
layer (``nexus.core``, ``nexus.catalog``, ``nexus.mitre``, ``nexus.recommender``,
``nexus.reporting``) is a Python library that works without Qt.

Integration:

* **Intelligence engine** (``analyze``): VELTRIX-ISE builds a NEXUS
  ``Project`` from the normalised findings, assets and relationships of an
  investigation and runs NEXUS's own DONE workflow
  (``nexus.core.analysis.analyze_project``: validation, graph statistics,
  explainable recommendations from the curated catalog). NEXUS returns a
  graph, correlations, a timeline, a summary and advisory recommendations.
  Recommendations are stored with claim type ``hypothesis``. Correlations are
  derived only from shared asset references present in the data; no
  relationship is invented. The MITRE ATT&CK index is loaded from NEXUS's
  bundled offline snapshot (network refresh stays disabled).
* **Native workspace** (``create_gui_widget``): NEXUS's own desktop window is
  embedded unchanged as a widget. Its state lives under
  ``<veltrix home>/engines/nexus``. NEXUS stays advisory: it never executes a
  recommended tool.
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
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
    Finding,
    Provenance,
    Relationship,
    clean_text,
    stable_id,
    utc_now,
)

__all__ = ["NexusAdapter"]

_OPERATIONS: dict[str, OperationSpec] = {
    "status": OperationSpec(
        name="status",
        description="Report the NEXUS engine version, catalog size, ATT&CK snapshot and analysis method.",
    ),
    "analyze": OperationSpec(
        name="analyze",
        description="Build a NEXUS project from an investigation's findings and return graph, correlations, timeline and advisory recommendations.",
        params=("investigation_id", "finding_ids"),
    ),
}

_NODE_ID = 60


def _node_id(prefix: str, value: str) -> str:
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}-{digest}"


class NexusAdapter(ModuleAdapter):
    name = "nexus"
    title = "NEXUS"
    description = "Attack-path intelligence and visualisation engine: graph analysis, correlations, MITRE ATT&CK and explainable recommendations."
    kind = ModuleKind.HYBRID
    engine_repo = "NEXUS"
    entry_point = "nexus (nexus.desktop.launcher:main) / python -m nexus"

    def __init__(self) -> None:
        self._started = False
        self._version = ""
        self._settings: Any = None
        self._paths: Any = None
        self._catalog: Any = None
        self._mitre: Any = None
        self._method_label = ""
        self._gui_window: Any = None

    @property
    def operations(self) -> dict[str, OperationSpec]:
        return _OPERATIONS

    def probe(self) -> ProbeResult:
        try:
            root = engines.engine_import_root("NEXUS")
        except Exception as exc:  # noqa: BLE001
            return ProbeResult(available=False, reason=str(exc))
        if not (root / "nexus" / "core").is_dir():
            return ProbeResult(
                available=False,
                reason=f"NEXUS package not found at {root}. Clone the repository into engines/NEXUS.",
            )
        try:
            engines.ensure_engine_path("NEXUS")
            import nexus
            from nexus.catalog.loader import load_catalog as _load_catalog  # noqa: F401
            from nexus.core.analysis import analyze_project as _analyze  # noqa: F401

            details: dict[str, Any] = {"import_root": str(root), "engine": "core library"}
            try:
                import PySide6  # noqa: F401
                from nexus.desktop import main_window as _mw  # noqa: F401

                details["gui_available"] = True
            except Exception as gui_exc:  # noqa: BLE001
                details["gui_available"] = False
                details["gui_reason"] = f"{type(gui_exc).__name__}: {gui_exc}"
            return ProbeResult(
                available=True,
                version=nexus.__version__,
                entry_point=self.entry_point,
                details=details,
            )
        except Exception as exc:  # noqa: BLE001
            return ProbeResult(available=False, reason=f"{type(exc).__name__}: {exc}")

    def start(self, ctx: ModuleContext) -> None:
        engines.ensure_engine_path("NEXUS")
        import nexus
        from nexus.catalog.loader import load_catalog
        from nexus.config.settings import Paths, Settings
        from nexus.core.analysis import analyze_project  # noqa: F401
        from nexus.core.models import GraphEdge, GraphNode, NodeCategory, NodeStatus, Project
        from nexus.mitre.cache import MitreCache
        from nexus.mitre.client import MitreClient
        from nexus.reporting.json_export import build_report_payload

        base = ctx.engine_home("nexus")
        paths = Paths(
            config_dir=base / "config",
            config_file=base / "config" / "config.toml",
            data_dir=base / "data",
            cache_dir=base / "cache",
            database_file=base / "data" / "nexus.db",
            models_dir=base / "data" / "models",
            log_file=base / "data" / "nexus.log",
        ).ensure()
        settings = Settings(paths=paths, allow_network=False)
        catalog = load_catalog()
        mitre_client = MitreClient(
            cache=MitreCache(paths.cache_dir, settings.mitre_cache_ttl_days),
            allow_network=False,
        )
        try:
            mitre = mitre_client.index
        except Exception as exc:  # noqa: BLE001 - ATT&CK index is optional enrichment
            ctx.logger.warning("NEXUS ATT&CK snapshot unavailable: %s", exc)
            mitre = None

        self._paths = paths
        self._settings = settings
        self._catalog = catalog
        self._mitre = mitre
        self._version = nexus.__version__
        self._model_classes = {
            "Project": Project,
            "GraphNode": GraphNode,
            "GraphEdge": GraphEdge,
            "NodeCategory": NodeCategory,
            "NodeStatus": NodeStatus,
        }
        self._build_report_payload = build_report_payload
        self._started = True
        ctx.emit(
            self.name,
            f"NEXUS {self._version} ready (catalog {len(catalog.tools)} tools, "
            f"ATT&CK {len(mitre.techniques) if mitre is not None else 0} techniques, offline)",
        )

    def stop(self) -> None:
        self._started = False
        self._gui_window = None

    # -- execution --------------------------------------------------------

    def run(self, operation: str, params: dict[str, Any], ctx: ModuleContext) -> ModuleResult:
        if not self._started:
            return failure(self.name, operation, "NEXUS adapter is not started")
        if operation == "status":
            summary = (
                f"NEXUS {self._version}: catalog {len(self._catalog.tools)} tools, "
                f"ATT&CK {len(self._mitre.techniques) if self._mitre is not None else 0} techniques"
            )
            return ModuleResult(
                ok=True,
                module=self.name,
                operation=operation,
                summary=summary,
                raw={
                    "version": self._version,
                    "catalog_tools": len(self._catalog.tools),
                    "mitre_techniques": len(self._mitre.techniques) if self._mitre is not None else 0,
                },
            )
        if operation == "analyze":
            return self._run_analyze(params, ctx)
        return failure(self.name, operation, f"unknown operation {operation!r}")

    def _run_analyze(self, params: dict[str, Any], ctx: ModuleContext) -> ModuleResult:
        investigation_id = clean_text(params.get("investigation_id", ""), 80)
        if not investigation_id:
            return failure(self.name, "analyze", "investigation_id is required")
        services = getattr(ctx, "services", None)
        if services is None:
            return failure(self.name, "analyze", "shared services are not available in this context")
        investigation = services.investigations.get(investigation_id)
        if investigation is None:
            return failure(self.name, "analyze", f"investigation not found: {investigation_id}")
        findings = services.findings.list(investigation_id)
        assets = services.assets.list(investigation_id)
        relationships = services.relationships.list(investigation_id)
        raw_ids = params.get("finding_ids")
        if isinstance(raw_ids, (list, tuple)) and raw_ids:
            wanted = {clean_text(str(item), 80) for item in raw_ids}
            findings = [item for item in findings if item.id in wanted]
        if not findings:
            return failure(
                self.name,
                "analyze",
                "the investigation has no findings to analyse yet; run a module first",
            )

        assets_by_id: dict[str, Asset] = {asset.id: asset for asset in assets}
        included: list[Finding] = list(findings)
        included_ids = {f.id for f in included}
        relations = [
            rel
            for rel in relationships
            if rel.module in {f.module for f in included}
            and rel.source_ref in assets_by_id
            and rel.target_ref in assets_by_id
        ]

        # --- build the NEXUS project -------------------------------------
        ProjectCls = self._model_classes["Project"]
        GraphNode = self._model_classes["GraphNode"]
        GraphEdge = self._model_classes["GraphEdge"]
        NodeCategory = self._model_classes["NodeCategory"]
        NodeStatus = self._model_classes["NodeStatus"]

        project = ProjectCls(
            id=_node_id("vp", investigation_id),
            name=clean_text(f"VELTRIX: {investigation.name}", 120),
            description=clean_text(
                f"Investigation {investigation_id} — {len(findings)} finding(s), "
                f"{len(assets)} asset(s). Generated by VELTRIX-ISE for NEXUS analysis.",
                4000,
            ),
            metadata={
                "veltrix_investigation_id": investigation_id,
                "generated_by": "veltrix-ise",
                "schema_version": "1.0",
            },
        )
        node_ids: dict[str, str] = {}
        node_meta: dict[str, dict[str, Any]] = {}
        edge_meta: dict[str, dict[str, Any]] = {}

        referenced_asset_ids = {f.asset_ref for f in included if f.asset_ref}
        for rel in relations:
            referenced_asset_ids.add(rel.source_ref)
            referenced_asset_ids.add(rel.target_ref)

        asset_node_count = 0
        for asset_id in sorted(referenced_asset_ids):
            asset = assets_by_id.get(asset_id)
            if asset is None:
                continue
            nid = _node_id("a", asset.id)
            node_ids[asset.id] = nid
            asset_node_count += 1
            label = clean_text(asset.name, 120) or asset.id
            description = clean_text(
                f"Asset ({asset.type}) from {asset.module}. Id: {asset.id}. "
                f"Attributes: {_short_mapping(asset.attributes)}",
                3900,
            )
            project.add_node(
                GraphNode(
                    id=nid,
                    name=label,
                    description=description,
                    category=NodeCategory.ASSET_DISCOVERY,
                    objectives=clean_text(f"Assess asset: {asset.name}", 1900),
                    operating_system="any",
                    environment=clean_text("VELTRIX asset inventory", 120),
                    evidence=clean_text(", ".join(asset.attributes.keys())[:1000], 1900),
                    notes=clean_text(
                        f"Claim: {asset.provenance.claim_type.value}. Method: {asset.provenance.method}",
                        3900,
                    ),
                    status=NodeStatus.DEFINED,
                )
            )
            node_meta[nid] = {
                "id": nid,
                "label": label,
                "kind": "asset",
                "module": asset.module,
                "asset_type": asset.type,
                "category": "Asset Discovery",
                "claim_type": asset.provenance.claim_type.value,
                "severity": "",
                "detail": description,
                "provenance": f"{asset.module}: {asset.provenance.method}",
            }

        module_category = {
            "aurora": "VULNERABILITY_ASSESSMENT",
            "netforge": "VULNERABILITY_ASSESSMENT",
            "adaudit": "PRIVILEGE_ESCALATION",
            "privesc": "PRIVILEGE_ESCALATION",
        }
        for finding in included:
            nid = _node_id("f", finding.id)
            node_ids[finding.id] = nid
            category = getattr(
                NodeCategory, module_category.get(finding.module, "CUSTOM"), NodeCategory.CUSTOM
            )
            description = clean_text(
                f"[{finding.severity.value.upper()}] {finding.title}\n\n{finding.description}",
                3900,
            )
            evidence_text = clean_text(
                f"Finding {finding.id} (native {finding.native_id or 'n/a'}); claim "
                f"{finding.provenance.claim_type.value}; confidence {finding.confidence:.2f}; "
                f"evidence refs: {', '.join(finding.evidence_refs[:10]) or 'none'}",
                1900,
            )
            project.add_node(
                GraphNode(
                    id=nid,
                    name=clean_text(f"[{finding.severity.value.upper()}] {finding.title}", 120),
                    description=description,
                    category=category,
                    objectives=clean_text(
                        finding.remediation or f"Review and validate finding: {finding.title}", 1900
                    ),
                    operating_system="any",
                    environment=clean_text(f"VELTRIX module: {finding.module}", 120),
                    evidence=evidence_text,
                    notes=clean_text(
                        f"Provenance: {finding.provenance.engine or finding.module} "
                        f"{finding.provenance.engine_version}; method: {finding.provenance.method}. "
                        "Advisory output from NEXUS is a hypothesis and needs human verification.",
                        3900,
                    ),
                    status=(
                        NodeStatus.DRAFT
                        if finding.provenance.claim_type is ClaimType.HYPOTHESIS
                        else NodeStatus.DEFINED
                    ),
                )
            )
            node_meta[nid] = {
                "id": nid,
                "label": clean_text(finding.title, 120),
                "kind": "finding",
                "module": finding.module,
                "severity": finding.severity.value,
                "category": getattr(category, "label", str(category)),
                "claim_type": finding.provenance.claim_type.value,
                "finding_id": finding.id,
                "detail": clean_text(finding.description, 1500),
                "provenance": (
                    f"{finding.module}: {finding.provenance.method} "
                    f"({finding.provenance.claim_type.value})"
                ),
            }
            asset_node = node_ids.get(finding.asset_ref or "")
            if asset_node and not project.is_connected(nid, asset_node):
                edge_id = "e-" + hashlib.sha1(f"{nid}->{asset_node}".encode()).hexdigest()[:16]
                project.add_edge(GraphEdge(id=edge_id, source=nid, target=asset_node, label="affects"))
                edge_meta[edge_id] = {
                    "source": nid,
                    "target": asset_node,
                    "label": "affects",
                    "provenance": (
                        f"{finding.module}: finding references asset via asset_ref "
                        f"({finding.provenance.claim_type.value})"
                    ),
                }

        for rel in relations:
            source_node = node_ids.get(rel.source_ref)
            target_node = node_ids.get(rel.target_ref)
            if not source_node or not target_node or source_node == target_node:
                continue
            if project.is_connected(source_node, target_node):
                continue
            edge_id = "e-" + hashlib.sha1(
                f"{source_node}->{target_node}:{rel.id}".encode()
            ).hexdigest()[:16]
            label = clean_text(rel.label or rel.type, 80)
            project.add_edge(GraphEdge(id=edge_id, source=source_node, target=target_node, label=label))
            edge_meta[edge_id] = {
                "source": source_node,
                "target": target_node,
                "label": label,
                "provenance": (
                    f"{rel.module}: {rel.provenance.method} "
                    f"({rel.provenance.claim_type.value})"
                ),
                "relationship_id": rel.id,
            }

        # --- run NEXUS's own DONE analysis -------------------------------
        from nexus.core.analysis import analyze_project

        try:
            analysis = analyze_project(
                project,
                self._catalog,
                self._settings,
                mitre=self._mitre,
            )
            nexus_report = self._build_report_payload(project, analysis)
        except Exception as exc:  # noqa: BLE001 - engine failure is reported, not hidden
            return failure(self.name, "analyze", f"NEXUS analysis failed: {type(exc).__name__}: {exc}")

        # --- correlations (derived from shared asset references only) -----
        by_asset: dict[str, list[Finding]] = defaultdict(list)
        for finding in included:
            if finding.asset_ref:
                by_asset[finding.asset_ref].append(finding)
        correlations: list[dict[str, Any]] = []
        nexus_relationships: list[Relationship] = []
        for asset_id, group in sorted(by_asset.items()):
            distinct = list({f.id: f for f in group}.values())
            if len(distinct) < 2:
                continue
            asset = assets_by_id.get(asset_id)
            asset_name = asset.name if asset is not None else asset_id
            modules = sorted({f.module for f in distinct})
            corr_prov = Provenance(
                module=self.name,
                engine="NEXUS",
                engine_version=self._version,
                method="shared asset reference across findings",
                claim_type=ClaimType.INFERRED,
                native_id=_node_id("corr", asset_id),
                native={"asset_ref": asset_id, "finding_ids": [f.id for f in distinct]},
                captured_at=utc_now(),
            )
            correlations.append(
                {
                    "id": _node_id("corr", asset_id),
                    "kind": "shared_asset",
                    "asset_ref": asset_id,
                    "asset_name": asset_name,
                    "finding_ids": [f.id for f in distinct],
                    "finding_titles": [clean_text(f.title, 200) for f in distinct],
                    "modules": modules,
                    "provenance": corr_prov.model_dump(mode="json"),
                }
            )
            anchor = distinct[0]
            for other in distinct[1:]:
                nexus_relationships.append(
                    Relationship(
                        id=stable_id("rel", self.name, "shared_asset", asset_id, anchor.id, other.id),
                        module=self.name,
                        type="correlates_with",
                        source_ref=anchor.id,
                        target_ref=other.id,
                        label=f"shared asset: {clean_text(asset_name, 160)}",
                        provenance=corr_prov,
                        created_at=utc_now(),
                    )
                )

        timeline = [
            {
                "timestamp": f.timestamp,
                "finding_id": f.id,
                "title": f.title,
                "severity": f.severity.value,
                "module": f.module,
                "claim_type": f.provenance.claim_type.value,
            }
            for f in sorted(included, key=lambda item: (item.timestamp, item.id))
        ]

        severity_counts = Counter(f.severity.value for f in included)
        module_counts = Counter(f.module for f in included)
        claim_counts = Counter(f.provenance.claim_type.value for f in included)
        graph_payload = {
            "nodes": [node_meta[node.id] for node in project.nodes if node.id in node_meta],
            "edges": [
                edge_meta[edge.id] for edge in project.edges if edge.id in edge_meta
            ],
        }
        analysis_dict = analysis.to_dict()
        recommendation_count = int(analysis.recommendation_count)
        summary_block = {
            "findings": len(included),
            "assets": asset_node_count,
            "relationships": len(relations),
            "correlations": len(correlations),
            "nodes": int(analysis.statistics.get("nodes", len(project.nodes))),
            "edges": int(analysis.statistics.get("edges", len(project.edges))),
            "severity": dict(severity_counts),
            "by_module": dict(module_counts),
            "by_claim_type": dict(claim_counts),
            "recommendations": recommendation_count,
            "nexus_method": analysis.method,
            "nexus_semantic_method": analysis.semantic_method,
            "validation": {
                "valid": analysis.validation.get("valid"),
                "errors": analysis.validation.get("errors"),
                "warnings": analysis.validation.get("warnings"),
            },
        }

        document = {
            "schema_version": "1.0",
            "document": "veltrix-nexus-analysis",
            "generated_at": utc_now(),
            "investigation": {"id": investigation_id, "name": investigation.name},
            "engine": {
                "module": self.name,
                "engine": "NEXUS",
                "engine_version": self._version,
                "method": analysis.method,
                "semantic_method": analysis.semantic_method,
                "advisory_only": True,
                "claim_type": ClaimType.HYPOTHESIS.value,
            },
            "summary": summary_block,
            "graph": graph_payload,
            "correlations": correlations,
            "timeline": timeline,
            "recommendations": analysis_dict["nodes"],
            "validation": analysis.validation,
            "nexus_report": nexus_report,
            "relationships": [rel.model_dump(mode="json") for rel in nexus_relationships],
            "limitations": [
                "NEXUS recommendations are advisory hypotheses. NEXUS never installs, starts or executes a tool.",
                "Correlations are derived only from shared asset references already present in the data.",
                "Graph edges record their source and method; nothing is inferred without provenance.",
            ],
        }

        payload = ModulePayload(
            relationships=nexus_relationships,
            raw=document,
            report_kind="nexus_analysis",
        )
        summary = (
            f"NEXUS analysed {len(included)} finding(s) from {investigation.name}: "
            f"{len(graph_payload['nodes'])} node(s), {len(graph_payload['edges'])} edge(s), "
            f"{len(correlations)} correlation(s), {recommendation_count} advisory recommendation(s) "
            f"({analysis.method})"
        )
        ctx.emit(self.name, summary)
        ctx.audit.record(
            "nexus.analyze",
            allowed=True,
            investigation_id=investigation_id,
            findings=len(included),
            nodes=len(graph_payload["nodes"]),
            edges=len(graph_payload["edges"]),
            recommendations=recommendation_count,
        )
        return ModuleResult(
            ok=True,
            module=self.name,
            operation="analyze",
            summary=summary,
            payload=payload,
            raw=document,
            artifacts=[],
        )

    # -- embedded GUI -----------------------------------------------------

    def apply_theme(self, app: Any) -> None:
        try:
            from nexus.desktop.theme import apply_theme

            apply_theme(app)
        except Exception:  # noqa: BLE001 - theme is optional
            pass

    def create_gui_widget(self, app: Any, parent: Any = None) -> Any:
        engines.ensure_engine_path("NEXUS")
        from nexus.desktop.context import AppContext
        from nexus.desktop.main_window import MainWindow
        from nexus.desktop.theme import apply_theme

        typography = apply_theme(app)
        context = AppContext(self._settings)
        window = MainWindow(context, typography)
        if parent is not None:
            # Turn the top-level engine window into a child widget of the VELTRIX workspace.
            # The engine code itself is not modified.
            from PySide6.QtCore import Qt

            window.setWindowFlags(Qt.WindowType.Widget)
            window.setParent(parent, Qt.WindowType.Widget)
            window.setMinimumSize(640, 480)
        self._gui_window = window
        return window

    def shutdown_gui_widget(self, widget: Any) -> None:
        if widget is self._gui_window:
            self._gui_window = None
        try:
            widget.blockSignals(True)
        except Exception:  # noqa: BLE001
            pass
        super().shutdown_gui_widget(widget)


# --- helpers ---------------------------------------------------------------


def _short_mapping(values: dict[str, Any], limit: int = 400) -> str:
    parts = []
    for key in sorted(values)[:12]:
        text = clean_text(values[key], 80)
        parts.append(f"{clean_text(key, 40)}={text}")
    return clean_text("; ".join(parts), limit)

