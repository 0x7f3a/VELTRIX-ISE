"""AD-Audit adapter: offline analysis of the bundled synthetic export."""

from __future__ import annotations

from pathlib import Path

from veltrix.core import engines
from veltrix.core.schemas import ClaimType


def _example_dir() -> str:
    return str(engines.engine_dir("AD-Audit") / "examples" / "corp-example")


def test_bundled_example_analysis(app) -> None:
    investigation = app.ensure_investigation()
    result = app.run_module(
        "adaudit",
        "analyse",
        {"inputs": [_example_dir()]},
        investigation_id=investigation.id,
    )
    assert result.ok, result.error
    payload = result.payload
    assert payload is not None
    assert len(payload.findings) == 11
    assert len(payload.relationships) >= 10
    assert len(payload.assets) >= 10

    severities = {finding.severity.value for finding in payload.findings}
    assert "high" in severities
    claims = {finding.provenance.claim_type for finding in payload.findings}
    assert ClaimType.OBSERVED in claims

    for finding in payload.findings:
        assert finding.module == "adaudit"
        assert finding.native_id.startswith("AD-")
        assert finding.provenance.engine == "AD-Audit"
        assert finding.evidence_refs
        assert finding.timestamp
    for item in payload.evidence:
        assert item.verify()
    for relationship in payload.relationships:
        assert relationship.module == "adaudit"
        assert relationship.type == "ad_relationship"
        assert relationship.label
        assert relationship.provenance.method
        assert relationship.source_ref != relationship.target_ref

    # Native reports were written to the workspace.
    assert len(result.artifacts) == 2
    for artifact in result.artifacts:
        path = Path(artifact)
        assert path.is_file()
        assert Path(app.home) in path.resolve().parents
    assert app.services.evidence.verify(investigation.id).invalid == 0


def test_info_findings_are_opt_in(app) -> None:
    default = app.run_module("adaudit", "analyse", {"inputs": [_example_dir()]})
    verbose = app.run_module("adaudit", "analyse", {"inputs": [_example_dir()], "verbose": True})
    assert default.ok and verbose.ok
    assert len(verbose.payload.findings) >= len(default.payload.findings)


def test_rejects_unreadable_input_and_bad_parameters(app, tmp_path: Path) -> None:
    outside = tmp_path / "outside-export.json"
    outside.write_text("{}", encoding="utf-8")
    denied = app.run_module("adaudit", "analyse", {"inputs": [str(outside)]})
    assert denied.ok is False
    assert "allowed roots" in denied.error or "read" in denied.error.lower()

    bad_format = app.run_module(
        "adaudit", "analyse", {"inputs": [_example_dir()], "format": "csv"}
    )
    assert bad_format.ok is False
    assert "format" in bad_format.error

    missing = app.run_module("adaudit", "analyse", {"inputs": []})
    assert missing.ok is False
    assert "input path is required" in missing.error


def test_invalid_dataset_is_rejected_cleanly(app, tmp_path: Path) -> None:
    bad = Path(app.home) / "broken.json"
    bad.write_text("{not valid json", encoding="utf-8")
    result = app.run_module("adaudit", "analyse", {"inputs": [str(bad)]})
    assert result.ok is False
    assert result.error
