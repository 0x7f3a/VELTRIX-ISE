"""Shared data model: validation, claim types, evidence integrity, versioning."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from veltrix import SCHEMA_VERSION
from veltrix.core.schemas import (
    Asset,
    ClaimType,
    Evidence,
    Finding,
    Provenance,
    Severity,
    clean_text,
    confidence_from_label,
    make_evidence,
    normalize_severity,
    stable_id,
)


def test_schema_version_is_declared() -> None:
    assert SCHEMA_VERSION == "1.0"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("CRITICAL", Severity.CRITICAL),
        ("high", Severity.HIGH),
        ("Medium", Severity.MEDIUM),
        ("informational", Severity.INFO),
        ("unknown-level", Severity.INFO),
        (Severity.LOW, Severity.LOW),
    ],
)
def test_severity_normalisation(raw, expected) -> None:
    assert normalize_severity(raw) is expected


def test_confidence_labels_map_to_range() -> None:
    assert confidence_from_label("CONFIRMED") == pytest.approx(0.9)
    assert confidence_from_label("likely") == pytest.approx(0.65)
    assert confidence_from_label("possible") == pytest.approx(0.4)
    assert confidence_from_label(0.5) == pytest.approx(0.5)
    assert confidence_from_label(7) == 1.0
    assert confidence_from_label("nonsense") == 0.5


def test_clean_text_removes_control_characters_and_clips() -> None:
    assert clean_text("  hello\x00world\x07  ") == "helloworld"
    assert clean_text("x" * 50, limit=10) == "x" * 9 + "…"
    assert clean_text(None) == ""
    assert clean_text(123) == "123"


def test_stable_id_is_deterministic_and_distinct() -> None:
    first = stable_id("fnd", "aurora", "check", "url")
    assert first == stable_id("fnd", "aurora", "check", "url")
    assert first != stable_id("fnd", "aurora", "check", "other-url")
    assert first.startswith("fnd-")


def test_evidence_digest_detects_tampering() -> None:
    provenance = Provenance(module="aurora", engine="AURORA", claim_type=ClaimType.OBSERVED)
    evidence = make_evidence(
        module="aurora",
        kind="http_request",
        description="GET /",
        content="GET http://lab.test/ -> 200",
        provenance=provenance,
    )
    assert evidence.verify() is True
    assert len(evidence.content_sha256) == 64
    tampered = evidence.model_copy(update={"content": "GET http://lab.test/ -> 500"})
    assert tampered.verify() is False


def test_finding_requires_provenance_and_cleans_text() -> None:
    with pytest.raises(ValidationError):
        Finding(module="aurora", title="x")  # type: ignore[call-arg]
    provenance = Provenance(module="aurora", claim_type=ClaimType.INFERRED, method="check")
    finding = Finding(
        module="aurora",
        title="  Missing header\x00  ",
        severity=Severity.MEDIUM,
        confidence=1.7,
        provenance=provenance,
    )
    assert finding.title == "Missing header"
    assert finding.confidence == 1.0
    assert finding.claim_type is ClaimType.INFERRED


def test_asset_and_finding_round_trip_json() -> None:
    provenance = Provenance(module="netforge", engine="NETFORGE", method="model")
    asset = Asset(module="netforge", type="device", name="Edge-FW", provenance=provenance)
    payload = json.loads(asset.model_dump_json())
    assert Asset.model_validate(payload) == asset
    evidence = make_evidence(
        module="netforge",
        kind="model_evidence",
        description="evidence",
        content="model output",
        provenance=provenance,
    )
    restored = Evidence.model_validate_json(evidence.model_dump_json())
    assert restored.verify() is True
