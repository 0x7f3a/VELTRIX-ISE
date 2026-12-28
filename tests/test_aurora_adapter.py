"""AURORA adapter: real scans against a local HTTP fixture, scope and evidence."""

from __future__ import annotations

import json
from pathlib import Path

from veltrix.core.schemas import ClaimType


def test_version_and_scope_management(app) -> None:
    version = app.run_module("aurora", "version")
    assert version.ok
    assert "AURORA" in version.summary
    added = app.run_module("aurora", "scope_add", {"url": "https://lab.test/app"})
    assert added.ok
    assert "added" in added.summary
    again = app.run_module("aurora", "scope_add", {"url": "https://lab.test/app"})
    assert again.ok
    assert "already present" in again.summary
    bad = app.run_module("aurora", "scope_add", {"url": "https://lab.test/app?x=1"})
    assert bad.ok is False


def test_scan_requires_authorization_for_out_of_scope_target(app, lab_server: str) -> None:
    denied = app.run_module("aurora", "scan", {"target": lab_server})
    assert denied.ok is False
    assert "authoriz" in denied.error.lower() or "scope" in denied.error.lower()
    # No scope rule was added by the refused request.
    version = app.run_module("aurora", "version")
    assert "0 rule" in version.summary


def test_real_scan_produces_normalised_findings_and_evidence(app, lab_server: str) -> None:
    investigation = app.ensure_investigation()
    params = {
        "target": lab_server,
        "max_pages": 3,
        "max_active_requests": 6,
        "allow_private": True,
        "authorize": True,
    }
    result = app.run_module("aurora", "scan", params, investigation_id=investigation.id)
    assert result.ok, result.error
    payload = result.payload
    assert payload is not None
    assert len(payload.findings) >= 5
    assert len(payload.assets) >= 1
    assert len(payload.evidence) >= len(payload.findings)

    checks = {finding.native_id for finding in payload.findings}
    assert any("header" in check_id or "cookie" in check_id for check_id in checks)

    for finding in payload.findings:
        assert finding.module == "aurora"
        assert finding.provenance.engine == "AURORA"
        assert finding.asset_ref in {asset.id for asset in payload.assets}
        assert finding.evidence_refs, "every finding needs evidence"
        assert finding.provenance.claim_type in (ClaimType.OBSERVED, ClaimType.INFERRED)
        if finding.verification == "CONFIRMED":
            assert finding.provenance.claim_type is ClaimType.OBSERVED
        if finding.verification == "POTENTIAL":
            assert finding.provenance.claim_type is ClaimType.INFERRED

    # Every evidence item verifies and is linked to a finding.
    for item in payload.evidence:
        assert item.verify()
        assert item.finding_refs

    # Native reports are written inside the workspace.
    assert len(payload.artifacts) == 2
    for artifact in payload.artifacts:
        path = Path(artifact)
        assert path.is_file()
        assert Path(app.home) in path.resolve().parents
    report = json.loads(Path(payload.artifacts[0]).read_text(encoding="utf-8"))
    assert report["schema"] == "aurora.report/1"
    assert report["target"] == lab_server

    # The results are stored in the shared data model and pass integrity checks.
    stored = app.services.findings.list(investigation.id, module="aurora")
    assert len(stored) == len(payload.findings)
    verification = app.services.evidence.verify(investigation.id)
    assert verification.invalid == 0
    assert verification.total == len(payload.evidence)

    # Repeating the scan deduplicates onto the same finding identifiers.
    repeat = app.run_module("aurora", "scan", params, investigation_id=investigation.id)
    assert repeat.ok
    assert {f.id for f in repeat.payload.findings} == {f.id for f in payload.findings}
    assert len(app.services.findings.list(investigation.id, module="aurora")) == len(payload.findings)


def test_scan_without_target_reports_usage_error(app) -> None:
    result = app.run_module("aurora", "scan", {})
    assert result.ok is False
    assert "target URL is required" in result.error
