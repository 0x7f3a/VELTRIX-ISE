"""AD-Audit adapter — Active Directory privilege-path auditing.

Upstream: https://github.com/0x7f3a/AD-Audit (MIT, contributors)

Classification: **CLI / library** (Python, ``adaudit``). Entry points:
``python3 main.py -i <input>``, ``adaudit`` / ``ad-audit`` console scripts
(``adaudit.cli:main``).

Integration: the adapter calls the engine's public library API
(``adaudit.importers.load_dataset``, ``adaudit.analysis.analyse``,
``adaudit.report.json_report.build`` and ``adaudit.report.text.render``). It
analyses data that is already collected; live LDAP collection stays available
through the original CLI and is not triggered from VELTRIX-ISE.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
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
    Evidence,
    Finding,
    Provenance,
    Relationship,
    clean_text,
    confidence_from_label,
    make_evidence,
    normalize_severity,
    stable_id,
)

__all__ = ["AdAuditAdapter"]

_CLAIM_BY_CONFIDENCE = {
    "CONFIRMED": ClaimType.OBSERVED,
    "LIKELY": ClaimType.INFERRED,
    "POSSIBLE": ClaimType.HYPOTHESIS,
}

_QUALITY_CLAIM = {
    "explicit": ClaimType.OBSERVED,
    "inherited": ClaimType.INFERRED,
    "derived": ClaimType.INFERRED,
}

_OPERATIONS: dict[str, OperationSpec] = {
    "analyse": OperationSpec(
        name="analyse",
        description="Analyse a BloodHound/SharpHound export or AD-Audit export (ZIP, directory, JSON).",
        params=(
            "inputs",
            "format",
            "max_depth",
            "max_paths",
            "max_sources",
            "max_paths_per_pair",
            "budget",
            "start",
            "target",
            "no_default_targets",
            "allow_container_hops",
            "verbose",
        ),
    ),
}


class AdAuditAdapter(ModuleAdapter):
    name = "adaudit"
    title = "AD-Audit"
    description = "Read-only Active Directory privilege-path analysis with evidence-backed findings."
    kind = ModuleKind.CLI
    engine_repo = "AD-Audit"
    entry_point = "python3 main.py / adaudit (adaudit.cli:main)"

    def __init__(self) -> None:
        self._started = False
        self._version = ""

    @property
    def operations(self) -> dict[str, OperationSpec]:
        return _OPERATIONS

    def probe(self) -> ProbeResult:
        try:
            root = engines.engine_import_root("AD-Audit")
        except Exception as exc:  # noqa: BLE001
            return ProbeResult(available=False, reason=str(exc))
        if not (root / "adaudit").is_dir():
            return ProbeResult(
                available=False,
                reason=f"AD-Audit package not found at {root}. Clone the repository into engines/AD-Audit.",
            )
        try:
            engines.ensure_engine_path("AD-Audit")
            import adaudit
            from adaudit.analysis import analyse as _analyse  # noqa: F401
            from adaudit.importers import load_dataset as _load  # noqa: F401
            from adaudit.report import json_report as _json  # noqa: F401

            return ProbeResult(
                available=True,
                version=adaudit.__version__,
                entry_point=self.entry_point,
                details={"import_root": str(root), "schema_version": adaudit.SCHEMA_VERSION},
            )
        except Exception as exc:  # noqa: BLE001
            return ProbeResult(available=False, reason=f"{type(exc).__name__}: {exc}")

    def start(self, ctx: ModuleContext) -> None:
        engines.ensure_engine_path("AD-Audit")
        import adaudit
        from adaudit import analysis, importers  # noqa: F401
        from adaudit.report import json_report, text  # noqa: F401

        self._version = adaudit.__version__
        self._started = True
        ctx.emit(self.name, f"AD-Audit {self._version} ready")

    def stop(self) -> None:
        self._started = False

    def run(self, operation: str, params: dict[str, Any], ctx: ModuleContext) -> ModuleResult:
        if not self._started:
            return failure(self.name, operation, "AD-Audit adapter is not started")
        if operation != "analyse":
            return failure(self.name, operation, f"unknown operation {operation!r}")
        return self._run_analyse(params, ctx)

    def _run_analyse(self, params: dict[str, Any], ctx: ModuleContext) -> ModuleResult:
        from adaudit.analysis import AnalysisConfig, analyse
        from adaudit.importers import DatasetImportError, load_dataset
        from adaudit.report import json_report, text as text_report

        raw_inputs = params.get("inputs")
        if isinstance(raw_inputs, str):
            inputs = [part.strip() for part in raw_inputs.split(",") if part.strip()]
        elif isinstance(raw_inputs, (list, tuple)):
            inputs = [str(item).strip() for item in raw_inputs if str(item).strip()]
        else:
            inputs = []
        if not inputs:
            return failure(self.name, "analyse", "an input path is required (ZIP, directory or JSON export)")

        resolved: list[str] = []
        for raw in inputs:
            try:
                resolved.append(str(ctx.permissions.check_read_path(raw)))
            except Exception as exc:  # noqa: BLE001 - PermissionDenied / missing path
                return failure(self.name, "analyse", str(exc))
            path = Path(resolved[-1])
            if path.is_file() and path.stat().st_size > 256 * 1024 * 1024:
                return failure(self.name, "analyse", f"input file is too large (limit 256 MB): {path.name}")

        fmt = clean_text(params.get("format", "auto"), 20).lower()
        if fmt not in {"auto", "bloodhound", "adaudit"}:
            return failure(self.name, "analyse", "format must be auto, bloodhound or adaudit")

        max_depth = _clamp(params.get("max_depth", 6), 1, 20)
        max_paths = _clamp(params.get("max_paths", 50), 1, 1000)
        max_sources = _clamp(params.get("max_sources", 500), 1, 5000)
        max_paths_per_pair = _clamp(params.get("max_paths_per_pair", 3), 1, 20)
        budget = _clamp(params.get("budget", 200_000), 1, 2_000_000)
        starts = _list(params.get("start")) or _split_list(params.get("starts"))
        targets = _list(params.get("target")) or _split_list(params.get("targets"))
        include_default_targets = not bool(params.get("no_default_targets", False))
        allow_container_hops = bool(params.get("allow_container_hops", False))
        verbose = bool(params.get("verbose", False))

        try:
            dataset = load_dataset(resolved, fmt=fmt)
        except DatasetImportError as exc:
            return failure(self.name, "analyse", f"cannot import dataset: {exc}")
        except Exception as exc:  # noqa: BLE001 - malformed untrusted input
            return failure(self.name, "analyse", f"cannot import dataset: {type(exc).__name__}: {exc}")

        config = AnalysisConfig(
            max_depth=max_depth,
            max_paths=max_paths,
            max_sources=max_sources,
            max_paths_per_pair=max_paths_per_pair,
            budget=budget,
            starts=tuple(starts),
            targets=tuple(targets),
            include_default_targets=include_default_targets,
            skip_container_hops=not allow_container_hops,
        )
        ctx.emit(self.name, f"analysing {len(dataset.objects)} object(s), {len(dataset.edges)} relationship(s)")
        try:
            result = analyse(dataset, config)
        except Exception as exc:  # noqa: BLE001
            return failure(self.name, "analyse", f"analysis failed: {type(exc).__name__}: {exc}")

        payload_json = json_report.build(result, verbose=verbose)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")[:-3]
        artifacts: list[str] = []
        try:
            native_json = ctx.artifacts_dir / f"adaudit-{stamp}.json"
            native_json.write_text(json.dumps(payload_json, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            artifacts.append(str(native_json))
            native_text = ctx.artifacts_dir / f"adaudit-{stamp}.txt"
            native_text.write_text(
                text_report.render(result, verbose=verbose, use_color=False, show_banner=False),
                encoding="utf-8",
            )
            artifacts.append(str(native_text))
        except OSError as exc:
            ctx.logger.warning("could not write AD-Audit native report: %s", exc)

        normalised = self._normalise(result, payload_json)
        normalised.artifacts = artifacts
        counts = payload_json.get("summary", {})
        summary = (
            f"AD-Audit analysed {payload_json.get('collection', {}).get('object_total', 0)} object(s) "
            f"and {payload_json.get('collection', {}).get('relationships', 0)} relationship(s): "
            f"{counts.get('total', 0)} finding(s) "
            f"(critical {counts.get('critical', 0)}, high {counts.get('high', 0)}, "
            f"medium {counts.get('medium', 0)}, low {counts.get('low', 0)})"
        )
        ctx.emit(self.name, summary)
        ctx.audit.record(
            "adaudit.analyse",
            allowed=True,
            inputs=resolved,
            findings=len(normalised.findings),
            relationships=len(normalised.relationships),
        )
        return ModuleResult(
            ok=True,
            module=self.name,
            operation="analyse",
            summary=summary,
            payload=normalised,
            artifacts=artifacts,
            raw={
                "target_domain": payload_json.get("assessment", {}).get("target_domain", ""),
                "summary": counts,
            },
        )

    # -- normalisation ----------------------------------------------------

    def _normalise(self, result: Any, payload: dict[str, Any]) -> ModulePayload:
        generated_at = clean_text(payload.get("generated_at") or _now(), 40)
        domain = clean_text(payload.get("assessment", {}).get("target_domain"), 200)

        labels: dict[str, str] = {}
        try:
            labels = dict(result.labels)
        except Exception:  # noqa: BLE001 - labels are decorative for assets
            labels = {}
        type_by_label: dict[str, str] = {}
        for object_id, label in labels.items():
            obj = result.dataset.objects.get(object_id)
            if obj is not None:
                type_by_label[label] = str(getattr(obj.type, "value", obj.type))

        assets: dict[str, Asset] = {}

        def asset_for(label: str) -> Asset:
            text = clean_text(label, 400) or "unknown object"
            object_type = type_by_label.get(text, "object")
            asset_id = stable_id("ast", self.name, object_type, text)
            if asset_id not in assets:
                assets[asset_id] = Asset(
                    id=asset_id,
                    module=self.name,
                    type=object_type,
                    name=text,
                    attributes={"object_type": object_type, "domain": domain},
                    first_seen=generated_at,
                    last_seen=generated_at,
                    provenance=Provenance(
                        module=self.name,
                        engine="AD-Audit",
                        engine_version=self._version,
                        method="collected directory object",
                        claim_type=ClaimType.OBSERVED,
                        native_id=text,
                        native={},
                        captured_at=generated_at,
                    ),
                )
            return assets[asset_id]

        domain_asset: Asset | None = None
        if domain:
            domain_asset = asset_for(domain)

        findings: list[Finding] = []
        evidence: list[Evidence] = []
        relationships: dict[str, Relationship] = {}

        for entry in payload.get("findings", []):
            if not isinstance(entry, dict):
                continue
            native_id = clean_text(entry.get("id"), 120) or "AD-UNKNOWN"
            check_id = clean_text(entry.get("check_id"), 80)
            category = clean_text(entry.get("category"), 80)
            confidence_label = clean_text(entry.get("confidence"), 40).upper()
            claim = _CLAIM_BY_CONFIDENCE.get(confidence_label, ClaimType.INFERRED)
            target_labels = [clean_text(item, 400) for item in entry.get("target_objects", []) if item]
            source_labels = [clean_text(item, 400) for item in entry.get("source_objects", []) if item]
            primary_asset = asset_for(target_labels[0]) if target_labels else domain_asset
            for label in target_labels + source_labels:
                asset_for(label)
            finding_id = stable_id("fnd", self.name, native_id, primary_asset.id if primary_asset else "none")

            evidence_refs: list[str] = []
            for index, item in enumerate(entry.get("evidence", []) or []):
                if not isinstance(item, dict):
                    continue
                detail = clean_text(item.get("detail"), 2000)
                reference = clean_text(item.get("reference"), 400)
                quality = clean_text(item.get("quality"), 40).lower() or "explicit"
                record = make_evidence(
                    module=self.name,
                    kind="ad_audit_evidence",
                    description=detail or "Directory relationship",
                    content=json.dumps(
                        {"detail": detail, "quality": quality, "reference": reference},
                        sort_keys=True,
                        ensure_ascii=False,
                    ),
                    uri=reference,
                    finding_refs=[finding_id],
                    evidence_id=stable_id("ev", self.name, finding_id, str(index), detail),
                    captured_at=generated_at,
                    provenance=Provenance(
                        module=self.name,
                        engine="AD-Audit",
                        engine_version=self._version,
                        method=f"collected relationship evidence ({quality})",
                        claim_type=_QUALITY_CLAIM.get(quality, ClaimType.INFERRED),
                        native_id=native_id,
                        native={"quality": quality, "reference": reference},
                        captured_at=generated_at,
                    ),
                    attributes={"quality": quality, "reference": reference},
                )
                evidence.append(record)
                evidence_refs.append(record.id)

            remediation_parts = []
            if entry.get("recommendation"):
                remediation_parts.append(clean_text(entry.get("recommendation"), 2000))
            for step in entry.get("recommendations", []) or []:
                cleaned = clean_text(step, 1000)
                if cleaned and cleaned not in remediation_parts:
                    remediation_parts.append(cleaned)
            remediation = "\n".join(f"- {part}" for part in remediation_parts)

            path_info = entry.get("path") if isinstance(entry.get("path"), dict) else {}
            findings.append(
                Finding(
                    id=finding_id,
                    module=self.name,
                    native_id=native_id,
                    asset_ref=primary_asset.id if primary_asset else None,
                    title=clean_text(entry.get("title"), 400) or native_id,
                    description=clean_text(entry.get("description"), 8000),
                    severity=normalize_severity(entry.get("severity")),
                    confidence=confidence_from_label(confidence_label, 0.5),
                    verification="",
                    evidence_refs=evidence_refs,
                    timestamp=generated_at,
                    remediation=remediation,
                    impact=clean_text(entry.get("impact"), 4000),
                    provenance=Provenance(
                        module=self.name,
                        engine="AD-Audit",
                        engine_version=self._version,
                        method=f"{check_id} ({category})".strip(),
                        claim_type=claim,
                        native_id=native_id,
                        native={
                            "check_id": check_id,
                            "category": category,
                            "confidence": confidence_label,
                            "affected_count": entry.get("affected_count", 1),
                            "source_objects": source_labels[:50],
                            "target_objects": target_labels[:20],
                            "path_length": path_info.get("length"),
                            "prerequisites": [clean_text(p, 500) for p in (entry.get("prerequisites") or [])][:20],
                            "limitations": [clean_text(p, 500) for p in (entry.get("limitations") or [])][:20],
                            "references": [clean_text(p, 300) for p in (entry.get("references") or [])][:20],
                        },
                        captured_at=generated_at,
                    ),
                    attributes={"category": category, "claim_confidence": confidence_label},
                )
            )

        for path in payload.get("privilege_paths", []) or []:
            if not isinstance(path, dict):
                continue
            for label in path.get("nodes", []) or []:
                if isinstance(label, str):
                    asset_for(label)
            for step in path.get("steps", []) or []:
                if not isinstance(step, dict):
                    continue
                source_label = clean_text(step.get("from"), 400)
                target_label = clean_text(step.get("to"), 400)
                relationship_type = clean_text(step.get("relationship"), 80) or "relationship"
                if not source_label or not target_label or source_label == target_label:
                    continue
                source_asset = asset_for(source_label)
                target_asset = asset_for(target_label)
                rel_id = stable_id("rel", self.name, relationship_type, source_asset.id, target_asset.id)
                if rel_id in relationships:
                    continue
                step_confidence = clean_text(step.get("confidence"), 40).upper()
                relationships[rel_id] = Relationship(
                    id=rel_id,
                    module=self.name,
                    type="ad_relationship",
                    source_ref=source_asset.id,
                    target_ref=target_asset.id,
                    label=relationship_type,
                    provenance=Provenance(
                        module=self.name,
                        engine="AD-Audit",
                        engine_version=self._version,
                        method=f"privilege path step: {relationship_type}",
                        claim_type=_CLAIM_BY_CONFIDENCE.get(step_confidence, ClaimType.INFERRED),
                        native_id=rel_id,
                        native={
                            "relationship": relationship_type,
                            "confidence": step_confidence,
                            "evidence": [
                                clean_text(item.get("detail"), 300)
                                for item in (step.get("evidence") or [])
                                if isinstance(item, dict)
                            ][:10],
                        },
                        captured_at=generated_at,
                    ),
                    created_at=generated_at,
                )

        return ModulePayload(
            assets=list(assets.values()),
            findings=findings,
            evidence=evidence,
            relationships=list(relationships.values()),
            raw=payload,
        )


def _clamp(value: Any, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = low
    return max(low, min(high, number))


def _list(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        return [clean_text(item, 200) for item in value if clean_text(item, 200)]
    if isinstance(value, str) and value.strip():
        return [clean_text(value, 200)]
    return []


def _split_list(value: Any) -> list[str]:
    if isinstance(value, str) and value.strip():
        return [part.strip() for part in value.split(",") if part.strip()]
    return []


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
