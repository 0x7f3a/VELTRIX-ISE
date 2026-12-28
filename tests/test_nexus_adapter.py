"""NEXUS adapter: shared intelligence over combined findings."""

from __future__ import annotations

from veltrix.core import engines
from veltrix.core.schemas import ClaimType


def _seed(app, investigation_id: str) -> None:
    assert app.run_module(
        "netforge", "analyze_sample", {"sample_id": "enterprise-dmz"}, investigation_id=investigation_id
    ).ok
    assert app.run_module(
        "adaudit",
        "analyse",
        {"inputs": [str(engines.engine_dir("AD-Audit") / "examples" / "corp-example")]},
        investigation_id=investigation_id,
    ).ok


def test_status_reports_engine_details(app) -> None:
    result = app.run_module("nexus", "status")
    assert result.ok
    assert result.raw["catalog_tools"] >= 20
    assert result.raw["mitre_techniques"] > 500


def test_analyze_requires_findings(app) -> None:
    investigation = app.ensure_investigation()
    result = app.visualize_with_nexus(investigation.id)
    assert result.ok is False
    assert "no findings" in result.error


def test_nexus_analyzes_findings_from_multiple_modules(app) -> None:
    investigation = app.ensure_investigation()
    _seed(app, investigation.id)
    before = len(app.services.findings.list(investigation.id))

    result = app.visualize_with_nexus(investigation.id)
    assert result.ok, result.error
    document = result.raw
    assert document["document"] == "veltrix-nexus-analysis"
    assert document["engine"]["engine"] == "NEXUS"
    assert document["engine"]["advisory_only"] is True
    assert document["engine"]["claim_type"] == "hypothesis"
    assert document["engine"]["method"]

    summary = document["summary"]
    assert summary["findings"] == before
    assert summary["by_module"] == {"netforge": 13, "adaudit": 11}
    assert summary["nodes"] == len(document["graph"]["nodes"])
    asset_nodes = [node for node in document["graph"]["nodes"] if node["kind"] == "asset"]
    assert summary["assets"] == len(asset_nodes)
    assert summary["edges"] == len(document["graph"]["edges"])
    assert summary["nodes"] > 0 and summary["edges"] > 0
    assert summary["recommendations"] > 0
    assert summary["validation"]["valid"] is True

    # Every node and edge carries provenance.
    node_ids = {node["id"] for node in document["graph"]["nodes"]}
    assert len(node_ids) == len(document["graph"]["nodes"])
    for node in document["graph"]["nodes"]:
        assert node["provenance"], node
        assert node["claim_type"] in ("observed", "inferred")
        assert node["kind"] in ("asset", "finding")
    for edge in document["graph"]["edges"]:
        assert edge["provenance"], edge
        assert edge["source"] in node_ids and edge["target"] in node_ids

    # Correlations are derived only from shared asset references in the data.
    findings_by_id = {f.id: f for f in app.services.findings.list(investigation.id)}
    for correlation in document["correlations"]:
        assert correlation["kind"] == "shared_asset"
        members = [findings_by_id[fid] for fid in correlation["finding_ids"]]
        assert len(members) >= 2
        assert {m.asset_ref for m in members} == {correlation["asset_ref"]}
        assert correlation["provenance"]["claim_type"] == "inferred"
        assert correlation["provenance"]["method"]
    assert len(document["correlations"]) >= 1

    nexus_relationships = [r for r in app.services.relationships.list(investigation.id) if r.module == "nexus"]
    assert nexus_relationships, "NEXUS relationships must be stored with provenance"
    for relationship in nexus_relationships:
        assert relationship.type == "correlates_with"
        assert relationship.provenance.claim_type is ClaimType.INFERRED
        assert relationship.provenance.engine == "NEXUS"
        assert relationship.provenance.method
        assert relationship.source_ref in findings_by_id and relationship.target_ref in findings_by_id

    # Advisory recommendations are NEXUS hypotheses and never become findings.
    assert len(app.services.findings.list(investigation.id)) == before
    assert any(node.get("recommendations") for node in document["recommendations"])

    # Timeline covers every finding with its timestamp.
    assert len(document["timeline"]) == before
    timestamps = [item["timestamp"] for item in document["timeline"]]
    assert timestamps == sorted(timestamps)

    # The analysis was saved as a report record.
    reports = app.services.reports.list(investigation.id)
    nexus_reports = [r for r in reports if r.kind == "nexus_analysis"]
    assert len(nexus_reports) == 1
    saved_text = app.services.reports.read(nexus_reports[0])
    assert "veltrix-nexus-analysis" in saved_text
    assert result.payload.report_kind == "nexus_analysis"
