"""AURORA adapter — web application security assessment engine.

Upstream: https://github.com/0x7f3a/AURORA (MIT, 0x7f3a)

Classification: **CLI / library** (Python, ``src/aurora``). Entry points:
``aurora`` console script (``aurora.cli.main:entrypoint``) and ``run.py``.

Integration: this adapter imports AURORA's public library API directly
(``aurora.scope``, ``aurora.config``, ``aurora.net.factory``,
``aurora.assessment.runner``, ``aurora.reporting.report``). It does not edit
the engine and it does not re-implement its checks. The engine is used in
process, so the same scope engine, bounded transport, checks, deduplication,
CVSS scoring and report writers run inside the VELTRIX-ISE GUI.

Authorization: a scan target must be inside AURORA's configured scope. An
out-of-scope target is refused unless the request carries ``authorize=True``,
which the permission manager audits and which adds an explicit scope rule.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from veltrix.core import engines
from veltrix.core.errors import PermissionDenied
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
    clean_text,
    confidence_from_label,
    make_evidence,
    normalize_severity,
    stable_id,
)

__all__ = ["AuroraAdapter"]

_CLAIM_BY_VERIFICATION = {
    "CONFIRMED": ClaimType.OBSERVED,
    "POTENTIAL": ClaimType.INFERRED,
    "INCONCLUSIVE": ClaimType.INFERRED,
}

_OPERATIONS: dict[str, OperationSpec] = {
    "version": OperationSpec(
        name="version",
        description="Report the AURORA engine version, workspace and configured scope rules.",
    ),
    "scope_add": OperationSpec(
        name="scope_add",
        description="Add a URL target (or '!URL' exclusion) to the AURORA scope.",
        params=("url", "allow_private"),
    ),
    "scan": OperationSpec(
        name="scan",
        description="Crawl an authorised target, run AURORA's checks, write reports and return findings.",
        params=(
            "target",
            "max_pages",
            "max_active_requests",
            "passive_only",
            "allow_private",
            "authorize",
            "submit_forms",
        ),
    ),
}


class AuroraAdapter(ModuleAdapter):
    name = "aurora"
    title = "AURORA"
    description = "Web application security assessment engine (crawl, baseline checks, active validation)."
    kind = ModuleKind.CLI
    engine_repo = "AURORA"
    entry_point = "aurora (aurora.cli.main:entrypoint) / python3 run.py"

    def __init__(self) -> None:
        self._started = False
        self._paths: Any = None
        self._version = ""

    @property
    def operations(self) -> dict[str, OperationSpec]:
        return _OPERATIONS

    # -- lifecycle --------------------------------------------------------

    def probe(self) -> ProbeResult:
        try:
            root = engines.engine_import_root("AURORA")
        except Exception as exc:  # noqa: BLE001
            return ProbeResult(available=False, reason=str(exc))
        if not (root / "aurora").is_dir():
            return ProbeResult(
                available=False,
                reason=f"AURORA source not found at {root}. Clone the repository into engines/AURORA.",
            )
        try:
            engines.ensure_engine_path("AURORA")
            import aurora
            from aurora.cli.main import main as _cli_main  # noqa: F401

            from aurora.assessment.runner import run_scan as _run_scan  # noqa: F401

            return ProbeResult(
                available=True,
                version=aurora.DISPLAY_VERSION,
                entry_point=self.entry_point,
                details={"import_root": str(root), "package_version": aurora.__version__},
            )
        except Exception as exc:  # noqa: BLE001 - report the exact blocker
            return ProbeResult(available=False, reason=f"{type(exc).__name__}: {exc}")

    def _aurora_home(self, ctx: ModuleContext) -> Path:
        configured = (ctx.config.aurora_home or "").strip()
        if configured:
            return ctx.permissions.check_write_path(configured)
        return ctx.engine_home("aurora")

    def start(self, ctx: ModuleContext) -> None:
        engines.ensure_engine_path("AURORA")
        from aurora.config.loader import default_config, write_config
        from aurora.paths import AppPaths

        home = self._aurora_home(ctx)
        paths = AppPaths.resolve(home_override=str(home))
        paths.ensure_layout()
        if not paths.config_file.exists():
            write_config(default_config(), paths.config_file)
        self._paths = paths
        import aurora

        self._version = aurora.DISPLAY_VERSION
        self._started = True
        ctx.emit(self.name, f"AURORA {self._version} ready (workspace {home})")

    def stop(self) -> None:
        self._started = False
        self._paths = None

    # -- execution --------------------------------------------------------

    def run(
        self, operation: str, params: dict[str, Any], ctx: ModuleContext
    ) -> ModuleResult:
        if not self._started or self._paths is None:
            return failure(self.name, operation, "AURORA adapter is not started")
        if operation == "version":
            return self._run_version(ctx)
        if operation == "scope_add":
            return self._run_scope_add(params, ctx)
        if operation == "scan":
            return self._run_scan(params, ctx)
        return failure(self.name, operation, f"unknown operation {operation!r}")

    def _run_version(self, ctx: ModuleContext) -> ModuleResult:
        from aurora.config.loader import load_config

        config = load_config(self._paths.config_file)
        targets = [rule.describe() for rule in config.scope.targets]
        lines = [
            f"AURORA {self._version}",
            f"workspace   {self._paths.home}",
            f"config      {self._paths.config_file}",
            f"scope       {len(targets)} rule(s)",
        ]
        lines += [f"  {rule}" for rule in targets]
        summary = "\n".join(lines)
        ctx.emit(self.name, summary)
        return ModuleResult(
            ok=True,
            module=self.name,
            operation="version",
            summary=summary,
            raw={"version": self._version, "workspace": str(self._paths.home), "scope": targets},
        )

    def _run_scope_add(self, params: dict[str, Any], ctx: ModuleContext) -> ModuleResult:
        from aurora.config.loader import load_config, write_config
        from aurora.errors import AuroraError
        from aurora.scope.models import ScopeRule, ScopeSettings
        from aurora.scope.urls import normalize_url

        raw_url = clean_text(params.get("url", ""), 2048)
        if not raw_url:
            return failure(self.name, "scope_add", "a URL is required")
        if "://" not in raw_url:
            raw_url = "https://" + raw_url
        allow_private = bool(params.get("allow_private", False))
        try:
            target = normalize_url(raw_url)
        except (AuroraError, ValueError) as exc:
            return failure(self.name, "scope_add", f"invalid URL: {exc}")
        config = load_config(self._paths.config_file)
        try:
            rule = ScopeRule.from_url(target.to_url(), allow_private=allow_private)
        except Exception as exc:  # noqa: BLE001 - AURORA validation error
            return failure(self.name, "scope_add", f"invalid scope rule: {exc}")
        targets = tuple(config.scope.targets)
        added = rule not in targets
        if added:
            write_config(
                config.model_copy(update={"scope": ScopeSettings(targets=targets + (rule,))}),
                self._paths.config_file,
            )
        ctx.audit.record("aurora.scope_add", allowed=True, rule=rule.describe(), added=added)
        message = f"scope {'added' if added else 'already present'}: {rule.describe()}"
        ctx.emit(self.name, message)
        return ModuleResult(
            ok=True,
            module=self.name,
            operation="scope_add",
            summary=message,
            raw={"rule": rule.describe(), "added": added},
        )

    def _run_scan(self, params: dict[str, Any], ctx: ModuleContext) -> ModuleResult:
        from aurora.assessment.runner import ScanOptions, run_scan, with_request_count
        from aurora.config.loader import load_config, write_config
        from aurora.errors import AuroraError
        from aurora.net.factory import create_client
        from aurora.reporting.report import ReportContext, render_json, write_reports
        from aurora.scope.models import ScopeRule, ScopeSettings
        from aurora.scope.policy import ScopePolicy
        from aurora.scope.urls import normalize_path_prefix, normalize_url

        raw_target = clean_text(params.get("target", ""), 2048)
        if not raw_target:
            return failure(self.name, "scan", "a target URL is required (for example https://lab.test/)")
        if "://" not in raw_target:
            raw_target = "https://" + raw_target
        try:
            target = normalize_url(raw_target)
        except (AuroraError, ValueError) as exc:
            return failure(self.name, "scan", f"invalid target URL: {exc}")

        max_pages = _clamp(params.get("max_pages", ctx.config.aurora_max_pages), 1, 200)
        max_active = _clamp(
            params.get("max_active_requests", ctx.config.aurora_max_active_requests), 0, 2000
        )
        max_forms = _clamp(params.get("max_form_submissions", 5), 0, 50)
        passive_only = bool(params.get("passive_only", False))
        allow_private = bool(params.get("allow_private", ctx.config.aurora_allow_private))
        submit_forms = bool(params.get("submit_forms", False))
        authorize = bool(params.get("authorize", False))

        config = load_config(self._paths.config_file)
        policy = ScopePolicy.from_settings(config.scope)
        decision = policy.evaluate(target)
        if not decision.allowed:
            # Active testing of an out-of-scope target needs explicit authorisation.
            ctx.permissions.require_authorization(
                authorized=authorize, target=target.to_url(), module=self.name
            )
            path = target.path
            prefix = (
                normalize_path_prefix(path)
                if path.endswith("/")
                else normalize_path_prefix(path.rsplit("/", 1)[0] + "/" if "/" in path else "/")
            )
            rule = ScopeRule(
                kind="include",
                scheme=target.scheme,
                host=target.host,
                port=target.port,
                path_prefix=prefix,
                allow_private=allow_private,
            )
            targets = tuple(config.scope.targets)
            if rule not in targets:
                write_config(
                    config.model_copy(update={"scope": ScopeSettings(targets=targets + (rule,))}),
                    self._paths.config_file,
                )
                config = load_config(self._paths.config_file)
                policy = ScopePolicy.from_settings(config.scope)
                ctx.emit(self.name, f"scope added: {rule.describe()}")
            decision = policy.evaluate(target)
            if not decision.allowed:
                return failure(
                    self.name,
                    "scan",
                    f"target {target.to_url()} is still outside scope: {decision.reason}",
                )
        rule_text = decision.rule.describe() if decision.rule is not None else "custom policy"

        options = ScanOptions(
            max_pages=max_pages,
            max_active_requests=max_active,
            active=not passive_only,
            submit_forms=submit_forms,
            max_form_submissions=max_forms,
        )
        ctx.emit(self.name, f"scan start: {target.to_url()} (scope: {rule_text})")
        ctx.audit.record(
            "aurora.scan.start",
            allowed=True,
            target=target.to_url(),
            scope=rule_text,
            passive_only=passive_only,
        )

        async def _execute():  # noqa: ANN202 - local coroutine owning the client
            async with create_client(
                policy=policy,
                network_limits=config.network,
                run_limits=config.run,
                user_agent=config.user_agent,
            ) as client:
                result = await run_scan(
                    client,
                    policy,
                    target,
                    options=options,
                    on_event=lambda message: ctx.emit(self.name, message),
                )
                return with_request_count(result, client.requests_made)

        try:
            scan = asyncio.run(_execute())
        except AuroraError as exc:
            return failure(self.name, "scan", f"AURORA error: {exc}")
        except Exception as exc:  # noqa: BLE001 - network or transport failure
            return failure(self.name, "scan", f"{type(exc).__name__}: {exc}")

        context = ReportContext(operator=ctx.config.operator)
        report_dir = self._paths.reports_dir
        try:
            written = write_reports(scan, report_dir, context, formats=("json", "md"))
        except OSError as exc:
            return failure(self.name, "scan", f"cannot write the report: {exc}")
        report = json.loads(render_json(scan, context))
        payload = self._normalise(report, target.to_url())
        payload.artifacts = [str(path) for path in written]
        counts = report.get("summary", {}).get("severity", {})
        summary = (
            f"AURORA scanned {target.to_url()}: {len(payload.findings)} finding(s) "
            f"across {len(report.get('coverage', {}).get('pages', []))} page(s) "
            f"({report.get('requests_made', 0)} request(s); "
            + ", ".join(f"{key} {value}" for key, value in counts.items() if value)
            + ")"
        )
        ctx.audit.record(
            "aurora.scan.finish",
            allowed=True,
            target=target.to_url(),
            findings=len(payload.findings),
        )
        ctx.emit(self.name, summary)
        for path in written:
            ctx.emit(self.name, f"report written: {path}")
        return ModuleResult(
            ok=True,
            module=self.name,
            operation="scan",
            summary=summary,
            payload=payload,
            artifacts=payload.artifacts,
            raw={"target": target.to_url(), "scope_rule": report.get("scope_rule", "")},
        )

    # -- normalisation ----------------------------------------------------

    def _normalise(self, report: dict[str, Any], target_url: str) -> ModulePayload:
        captured_at = clean_text(report.get("finished_at") or _now(), 40)
        assets: dict[str, Asset] = {}
        findings: list[Finding] = []
        evidence: list[Evidence] = []

        for entry in report.get("findings", []):
            if not isinstance(entry, dict):
                continue
            url = clean_text(entry.get("url"), 2000) or target_url
            if url not in assets:
                assets[url] = Asset(
                    id=stable_id("ast", self.name, "url", url),
                    module=self.name,
                    type="url",
                    name=url,
                    attributes={"target": target_url},
                    first_seen=captured_at,
                    last_seen=captured_at,
                    provenance=Provenance(
                        module=self.name,
                        engine="AURORA",
                        engine_version=self._version,
                        method="URL target",
                        claim_type=ClaimType.OBSERVED,
                        native_id=url,
                        native={},
                        captured_at=captured_at,
                    ),
                )
            asset = assets[url]
            check_id = clean_text(entry.get("check_id"), 120) or "aurora.unknown"
            verification = clean_text(entry.get("verification"), 40).upper()
            claim = _CLAIM_BY_VERIFICATION.get(verification, ClaimType.INFERRED)
            finding_id = stable_id("fnd", self.name, check_id, url)
            evidence_block = entry.get("evidence") if isinstance(entry.get("evidence"), dict) else {}
            requests = evidence_block.get("requests") if isinstance(evidence_block, dict) else []
            evidence_refs: list[str] = []
            if isinstance(requests, list) and requests:
                for index, record in enumerate(requests):
                    if not isinstance(record, dict):
                        continue
                    request_url = clean_text(record.get("url"), 2000)
                    status = record.get("status_code", 0)
                    method = clean_text(record.get("method"), 12) or "GET"
                    content_type = clean_text(record.get("content_type"), 200)
                    observed = clean_text(record.get("observed"), 2000)
                    label = clean_text(record.get("label"), 200) or f"request {index + 1}"
                    content = (
                        f"{label}: {method} {request_url} -> {status} "
                        f"({content_type}, {record.get('bytes_received', 0)} bytes, "
                        f"{record.get('elapsed_seconds', 0)}s)"
                    )
                    if observed:
                        content += f"\nobserved: {observed}"
                    item = make_evidence(
                        module=self.name,
                        kind="http_request",
                        description=f"{label}: {method} {request_url}",
                        content=content,
                        uri=request_url,
                        finding_refs=[finding_id],
                        evidence_id=stable_id(
                            "ev", self.name, finding_id, label, method, request_url, str(status), str(index)
                        ),
                        captured_at=captured_at,
                        provenance=Provenance(
                            module=self.name,
                            engine="AURORA",
                            engine_version=self._version,
                            method="pinned HTTP request",
                            claim_type=ClaimType.OBSERVED,
                            native_id=f"{check_id}:request:{index}",
                            native={},
                            captured_at=captured_at,
                        ),
                        attributes={
                            "method": method,
                            "status_code": status,
                            "content_type": content_type,
                            "bytes_received": record.get("bytes_received", 0),
                            "elapsed_seconds": record.get("elapsed_seconds", 0),
                            "observed": observed,
                        },
                    )
                    evidence.append(item)
                    evidence_refs.append(item.id)
            if not evidence_refs:
                summary_text = clean_text(evidence_block.get("summary"), 4000) if isinstance(evidence_block, dict) else ""
                item = make_evidence(
                    module=self.name,
                    kind="check_summary",
                    description=f"{check_id} on {url}",
                    content=summary_text or clean_text(entry.get("description"), 4000),
                    uri=url,
                    finding_refs=[finding_id],
                    evidence_id=stable_id("ev", self.name, finding_id, "summary"),
                    captured_at=captured_at,
                    provenance=Provenance(
                        module=self.name,
                        engine="AURORA",
                        engine_version=self._version,
                        method=check_id,
                        claim_type=claim,
                        native_id=check_id,
                        native={},
                        captured_at=captured_at,
                    ),
                )
                evidence.append(item)
                evidence_refs.append(item.id)

            cvss = entry.get("cvss") if isinstance(entry.get("cvss"), dict) else {}
            finding = Finding(
                id=finding_id,
                module=self.name,
                native_id=check_id,
                asset_ref=asset.id,
                title=clean_text(entry.get("title"), 300) or check_id,
                description=clean_text(entry.get("description"), 4000),
                severity=normalize_severity(entry.get("severity")),
                confidence=confidence_from_label(entry.get("confidence"), 0.5),
                verification=verification,
                evidence_refs=evidence_refs,
                timestamp=captured_at,
                remediation=clean_text(entry.get("remediation"), 4000),
                impact=clean_text(entry.get("impact"), 4000),
                attributes={"cvss_vector": clean_text(cvss.get("vector"), 200), "cvss_score": cvss.get("score", 0.0)},
                provenance=Provenance(
                    module=self.name,
                    engine="AURORA",
                    engine_version=self._version,
                    method=check_id,
                    claim_type=claim,
                    native_id=check_id,
                    native={
                        "check_id": check_id,
                        "verification": verification,
                        "confidence": clean_text(entry.get("confidence"), 40),
                        "cvss": {"vector": clean_text(cvss.get("vector"), 200), "score": cvss.get("score", 0.0)},
                    },
                    captured_at=captured_at,
                ),
            )
            findings.append(finding)

        return ModulePayload(
            assets=list(assets.values()),
            findings=findings,
            evidence=evidence,
            raw=report,
        )


def _clamp(value: Any, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = low
    return max(low, min(high, number))


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
