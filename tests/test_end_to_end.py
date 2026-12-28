"""End-to-end workflow across all five engines and the shared services."""

from __future__ import annotations

import json
from pathlib import Path

from veltrix.app import VeltrixApp
from veltrix.core import engines


def test_full_workflow_all_modules_exchange_data_and_shutdown(tmp_path: Path, lab_server: str) -> None:
    home = tmp_path / "workspace"
    with VeltrixApp(home) as app:
        investigation = app.create_investigation("Full assessment", "End-to-end test")
        errors = app.start_modules()
        assert errors == {}

        # 1. AURORA: real web scan of the local lab fixture.
        aurora = app.run_module(
            "aurora",
            "scan",
            {
                "target": lab_server,
                "max_pages": 2,
                "max_active_requests": 4,
                "allow_private": True,
                "authorize": True,
            },
            investigation_id=investigation.id,
        )
        assert aurora.ok, aurora.error

        # 2. NETFORGE: sample topology analysis.
        netforge = app.run_module(
            "netforge",
            "analyze_sample",
            {"sample_id": "branch-flat"},
            investigation_id=investigation.id,
        )
        assert netforge.ok, netforge.error

        # 3. AD-Audit: bundled synthetic Active Directory export.
        adaudit = app.run_module(
            "adaudit",
            "analyse",
            {"inputs": [str(engines.engine_dir("AD-Audit") / "examples" / "corp-example")]},
            investigation_id=investigation.id,
        )
        assert adaudit.ok, adaudit.error

        # 4. PrivAudit: real read-only host audit.
        privesc = app.run_module(
            "privesc",
            "scan",
            {"checks": ["filesystem"]},
            investigation_id=investigation.id,
        )
        assert privesc.ok, privesc.error

        findings = app.services.findings.list(investigation.id)
        modules = {finding.module for finding in findings}
        assert modules == {"aurora", "netforge", "adaudit", "privesc"}
        assert len(findings) == (
            len(aurora.payload.findings)
            + len(netforge.payload.findings)
            + len(adaudit.payload.findings)
            + len(privesc.payload.findings)
        )
        for finding in findings:
            assert finding.provenance.engine
            assert finding.evidence_refs
            assert finding.provenance.claim_type.value in ("observed", "inferred", "hypothesis")

        # 5. NEXUS analyses the combined findings of all modules.
        nexus = app.visualize_with_nexus(investigation.id)
        assert nexus.ok, nexus.error
        document = nexus.raw
        assert set(document["summary"]["by_module"]) == modules
        assert document["summary"]["nodes"] >= len(findings)
        assert document["engine"]["advisory_only"] is True
        assert len(document["graph"]["edges"]) >= len(findings)

        # 6. Unified reports include every module and valid evidence digests.
        reports = app.generate_report(investigation.id)
        formats = {report.format: report for report in reports}
        assert set(formats) == {"json", "md"}
        report_doc = json.loads(Path(formats["json"].path).read_text(encoding="utf-8"))
        assert report_doc["document"] == "veltrix-unified-report"
        assert report_doc["summary"]["findings"] == len(findings)
        assert set(report_doc["summary"]["by_module"]) == modules
        assert report_doc["summary"]["evidence_integrity"]["invalid"] == 0
        assert report_doc["summary"]["by_claim_type"]["observed"] >= 1
        assert report_doc["summary"]["by_claim_type"]["inferred"] >= 1
        assert all(item["integrity_ok"] for item in report_doc["evidence"])
        markdown = Path(formats["md"].path).read_text(encoding="utf-8")
        assert "VELTRIX-ISE unified report" in markdown
        assert "AURORA" in markdown and "NETFORGE" in markdown and "AD-Audit" in markdown

        # 7. Audit log recorded the lifecycle.
        actions = {entry["action"] for entry in app.audit.entries(400)}
        for expected in ("app.start", "module.start", "module.run", "aurora.scan.start", "nexus.analyze"):
            assert expected in actions
        audit_file = home / "logs" / "audit.log"
        assert audit_file.exists() and audit_file.stat().st_size > 0
        assert (home / "logs" / "veltrix.log").exists()

    # 8. Shutdown happened (module states stopped, workspace closed) and data persists.
    with VeltrixApp(home) as reopened:
        stored = reopened.services.investigations.list()
        assert any(item.id == investigation.id for item in stored)
        persisted = reopened.services.findings.list(investigation.id)
        assert len(persisted) == len(findings)
        assert reopened.services.evidence.verify(investigation.id).invalid == 0
        assert any(
            report.kind == "nexus_analysis" for report in reopened.services.reports.list(investigation.id)
        )
        for info in reopened.module_infos():
            assert info.state == "registered"  # fresh process: modules start lazily
        assert reopened.modules.start_all() == {}
        assert reopened.modules.is_started("nexus")
