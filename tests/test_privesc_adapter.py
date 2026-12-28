"""Privesc-Audit adapter: safe execution of the compiled C binary."""

from __future__ import annotations

from veltrix.core.schemas import ClaimType


def test_binary_probe_reports_version_and_entry_point(app) -> None:
    probe = app.modules.refresh_probe("privesc")
    assert probe.available, probe.reason
    assert probe.version.startswith("privesc-auditor")
    assert "privesc-auditor" in probe.details["binary"]


def test_scan_runs_read_only_and_normalises_json(app) -> None:
    investigation = app.ensure_investigation()
    result = app.run_module(
        "privesc",
        "scan",
        {"checks": ["sudo", "cron", "filesystem"], "include_actions": True},
        investigation_id=investigation.id,
    )
    assert result.ok, result.error
    payload = result.payload
    assert payload is not None
    assert len(payload.assets) == 1
    host = payload.assets[0]
    assert host.type == "host"
    assert "platform" in host.attributes["host"]
    assert "kernel" in host.attributes["host"]

    raw = payload.raw
    assert raw["tool"] == "privesc-auditor"
    assert isinstance(raw["findings"], list)
    assert len(payload.findings) == len(raw["findings"])

    for finding in payload.findings:
        assert finding.module == "privesc"
        assert finding.asset_ref == host.id
        assert finding.provenance.engine == "Privesc-Audit"
        assert finding.provenance.claim_type in (
            ClaimType.OBSERVED,
            ClaimType.INFERRED,
            ClaimType.HYPOTHESIS,
        )
        assert finding.evidence_refs
    for item in payload.evidence:
        assert item.verify()

    # Structured summary is returned and stored.
    assert "finding(s)" in result.summary
    stored_assets = app.services.assets.list(investigation.id, module="privesc")
    assert len(stored_assets) == 1


def test_actions_can_be_omitted_from_remediation(app) -> None:
    with_actions = app.run_module("privesc", "scan", {"checks": ["filesystem"], "include_actions": True})
    without_actions = app.run_module(
        "privesc", "scan", {"checks": ["filesystem"], "include_actions": False}
    )
    assert with_actions.ok and without_actions.ok
    for finding in without_actions.payload.findings:
        assert finding.attributes["actions"] == []
        assert "omitted" in finding.remediation
    assert {f.id for f in with_actions.payload.findings} == {
        f.id for f in without_actions.payload.findings
    }


def test_unknown_category_is_rejected_before_running(app) -> None:
    result = app.run_module("privesc", "scan", {"checks": ["shell-out"]})
    assert result.ok is False
    assert "unknown check category" in result.error
