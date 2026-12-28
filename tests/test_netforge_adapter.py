"""NETFORGE adapter: core engine analysis and project interchange."""

from __future__ import annotations

from pathlib import Path

from veltrix.core.schemas import ClaimType


def test_lists_bundled_samples(app) -> None:
    result = app.run_module("netforge", "list_samples")
    assert result.ok
    ids = [item["id"] for item in result.raw["samples"]]
    assert ids == ["branch-flat", "enterprise-dmz", "hardened-campus"]


def test_analyze_sample_matches_engine_posture(app) -> None:
    investigation = app.ensure_investigation()
    result = app.run_module(
        "netforge", "analyze_sample", {"sample_id": "branch-flat"}, investigation_id=investigation.id
    )
    assert result.ok, result.error
    payload = result.payload
    assert payload is not None
    assert len(payload.findings) == 18
    assert len(payload.assets) == 10
    assert len(payload.relationships) >= 9  # topology links at minimum
    assert result.raw["red"] == {"score": 0, "grade": "F"}
    assert result.raw["blue"] == {"score": 57, "grade": "C"}

    for finding in payload.findings:
        assert finding.module == "netforge"
        assert finding.provenance.claim_type is ClaimType.INFERRED
        assert finding.provenance.engine == "NETFORGE"
        assert finding.evidence_refs
        assert finding.severity.value in ("critical", "high", "medium", "low", "info")
    for item in payload.evidence:
        assert item.verify()
    for relationship in payload.relationships:
        assert relationship.provenance.claim_type is ClaimType.INFERRED
        assert relationship.provenance.method

    assert len(result.artifacts) == 1
    artifact = Path(result.artifacts[0])
    assert artifact.is_file()
    assert Path(app.home) in artifact.resolve().parents


def test_analyze_project_document_round_trip(app) -> None:
    # Round-trip a sample project through its JSON document (as the embedded GUI does).
    list_result = app.run_module("netforge", "list_samples")
    assert list_result.ok
    from veltrix.core import engines

    engines.ensure_engine_path("NETFORGE")
    from netforge.core.models import new_project
    from netforge.core.samples import get_sample

    project = get_sample("hardened-campus")
    document = project.to_dict()
    result = app.run_module("netforge", "analyze_project", {"project": document})
    assert result.ok, result.error
    assert len(result.payload.findings) == 4
    assert result.raw["red"]["score"] == 91
    assert result.raw["blue"]["score"] == 98

    empty = new_project("Empty network")
    empty_result = app.run_module("netforge", "analyze_project", {"project": empty.to_dict()})
    assert empty_result.ok, empty_result.error
    # An empty topology is valid: the engine analyses it with the same rules as any project.
    assert empty_result.raw["project"] == "Empty network"
    assert not empty_result.payload.assets


def test_invalid_project_and_unknown_sample_are_reported(app) -> None:
    result = app.run_module("netforge", "analyze_project", {"project": {"schema_version": 999}})
    assert result.ok is False
    bad_sample = app.run_module("netforge", "analyze_sample", {"sample_id": "nope"})
    assert bad_sample.ok is False
    assert "unknown sample" in bad_sample.error


def test_analyze_file_requires_allowed_path(app, tmp_path: Path) -> None:
    outside = tmp_path / "project.json"
    outside.write_text("{}", encoding="utf-8")
    denied = app.run_module("netforge", "analyze_file", {"path": str(outside)})
    assert denied.ok is False
    assert "allowed roots" in denied.error or "read" in denied.error.lower()

    # Once the operator selects the path, the adapter reads it.
    app.permissions.grant_read_root(outside)
    invalid_schema = tmp_path / "future.json"
    invalid_schema.write_text('{"schema_version": 999}', encoding="utf-8")
    app.permissions.grant_read_root(invalid_schema)
    invalid = app.run_module("netforge", "analyze_file", {"path": str(invalid_schema)})
    assert invalid.ok is False
    assert "invalid NETFORGE project" in invalid.error
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    app.permissions.grant_read_root(broken)
    unreadable = app.run_module("netforge", "analyze_file", {"path": str(broken)})
    assert unreadable.ok is False
    assert "cannot load" in unreadable.error
    # The earlier {""} document is a valid empty project document.
    valid = app.run_module("netforge", "analyze_file", {"path": str(outside)})
    assert valid.ok, valid.error
