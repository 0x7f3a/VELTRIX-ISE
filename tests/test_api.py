"""Local API gateway: health, modules, operations, investigations and reports."""

from __future__ import annotations

from fastapi.testclient import TestClient

from veltrix.core.api import create_api


def test_health_and_modules(app) -> None:
    client = TestClient(create_api(app))
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["schema_version"] == "1.0"

    modules = client.get("/modules").json()["modules"]
    assert {item["name"] for item in modules} == {"aurora", "netforge", "adaudit", "privesc", "nexus"}


def test_run_operation_and_read_shared_data(app) -> None:
    client = TestClient(create_api(app))
    created = client.post("/investigations", json={"name": "API investigation", "scope": "lab"})
    assert created.status_code == 201
    inv_id = created.json()["id"]

    started = client.post("/modules/netforge/start")
    assert started.status_code == 200
    assert started.json()["state"] == "ready"

    run = client.post(
        "/modules/netforge/run",
        json={
            "operation": "analyze_sample",
            "params": {"sample_id": "hardened-campus"},
            "investigation_id": inv_id,
        },
    )
    assert run.status_code == 200
    body = run.json()
    assert body["ok"] is True
    assert body["counts"]["findings"] == 4

    findings = client.get(f"/investigations/{inv_id}/findings").json()["findings"]
    assert len(findings) == 4
    assert all(item["module"] == "netforge" for item in findings)
    assert all(item["provenance"]["claim_type"] == "inferred" for item in findings)

    detail = client.get(f"/findings/{findings[0]['id']}").json()
    assert detail["finding"]["id"] == findings[0]["id"]
    assert detail["evidence"] and all(item["integrity_ok"] for item in detail["evidence"])

    verify = client.get(f"/investigations/{inv_id}/evidence/verify").json()
    assert verify["invalid"] == 0 and verify["total"] == 4

    assets = client.get(f"/investigations/{inv_id}/assets").json()["assets"]
    assert len(assets) >= 4

    nexus = client.post(f"/investigations/{inv_id}/nexus")
    assert nexus.status_code == 200
    nexus_body = nexus.json()
    assert nexus_body["ok"] is True
    assert nexus_body["summary_block"]["nodes"] > 0

    report = client.post(f"/investigations/{inv_id}/report")
    assert report.status_code == 200
    kinds = {(item["kind"], item["format"]) for item in report.json()["reports"]}
    assert ("unified", "json") in kinds and ("unified", "md") in kinds

    reports = client.get(f"/reports?investigation_id={inv_id}").json()["reports"]
    assert any(item["kind"] == "nexus_analysis" for item in reports)


def test_api_error_handling(app) -> None:
    client = TestClient(create_api(app))
    assert client.post("/modules/unknown/start").status_code == 404
    missing = client.get("/investigations/inv-missing")
    assert missing.status_code == 404
    bad_op = client.post(
        "/modules/aurora/run", json={"operation": "not-real", "params": {}}
    ).json()
    assert bad_op["ok"] is False
    denied = client.post(
        "/modules/adaudit/run",
        json={"operation": "analyse", "params": {"inputs": ["/etc/passwd"]}},
    ).json()
    assert denied["ok"] is False
    nexus = client.post("/investigations/inv-missing/nexus")
    assert nexus.status_code == 409
    assert "investigation not found" in nexus.json()["detail"]
