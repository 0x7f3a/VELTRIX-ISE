"""Regression tests for defects found during code review."""

from __future__ import annotations

import json
import os
from pathlib import Path


def test_module_output_is_not_duplicated_on_the_event_bus(app) -> None:
    events = []
    app.bus.subscribe("*", events.append)
    assert app.start_modules() == {}
    # Module messages travel as module.output; the log handler must not forward
    # the same text a second time as a generic log event.
    outputs = [e for e in events if e.type == "module.output" and e.source == "module.netforge"]
    assert outputs, "expected NETFORGE start output on the bus"
    duplicates = [e for e in events if e.type == "log" and "[netforge]" in e.message]
    assert duplicates == []


def test_reports_generated_in_the_same_second_do_not_overwrite_files(app, tmp_path: Path) -> None:
    investigation = app.create_investigation("Collision check")
    assert app.run_module(
        "netforge", "analyze_sample", {"sample_id": "hardened-campus"}, investigation_id=investigation.id
    ).ok

    first = app.generate_report(investigation.id)
    second = app.generate_report(investigation.id)
    paths = [report.path for report in [*first, *second]]
    assert len(set(paths)) == 4, paths
    for path in paths:
        assert Path(path).is_file()
    for report in first + second:
        if report.format == "json":
            assert json.loads(Path(report.path).read_text(encoding="utf-8"))["document"] == (
                "veltrix-unified-report"
            )

    assert app.visualize_with_nexus(investigation.id).ok
    assert app.visualize_with_nexus(investigation.id).ok
    analyses = [r for r in app.services.reports.list(investigation.id) if r.kind == "nexus_analysis"]
    assert len(analyses) == 2
    assert analyses[0].path != analyses[1].path
    for report in analyses:
        assert Path(report.path).is_file()
        assert json.loads(Path(report.path).read_text(encoding="utf-8"))["document"] == (
            "veltrix-nexus-analysis"
        )


def test_netforge_uses_workspace_database_and_restores_environment(app) -> None:
    previous = os.environ.pop("NETFORGE_DB", None)
    try:
        assert app.start_modules(["netforge"]) == {}
        adapter = app.modules.adapter("netforge")
        expected = str(app.home / "engines" / "netforge" / "netforge.db")
        assert os.environ["NETFORGE_DB"] == expected
        assert adapter._db_path == expected
        app.modules.stop("netforge")
        assert "NETFORGE_DB" not in os.environ
        assert adapter._db_path is None
    finally:
        if previous is not None:
            os.environ["NETFORGE_DB"] = previous
