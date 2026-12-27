"""PrivAudit adapter — Linux privilege-escalation audit (C CLI binary).

Upstream: https://github.com/0x7f3a/Privesc-Audit (MIT)

Classification: **CLI** — a single self-contained C11 binary
(``engines/Privesc-Audit/privesc-auditor``) built by ``make`` from ``main.c``.
Entry point: ``./privesc-auditor [--json] [--check CATEGORY] ...``.

Integration: VELTRIX-ISE does not compile or edit the engine. The adapter runs
the existing binary through :func:`veltrix.core.subprocess_safe.run_safe`
(no shell, fixed argv, minimal environment, timeout, output bound) and parses
its documented JSON report into the shared data model. Every finding keeps its
``check_id``, category, confidence and next-step actions as remediation.

The binary only enumerates the host read-only. It does not exploit anything.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from veltrix.core import engines
from veltrix.core.errors import PermissionDenied, SubprocessError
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
from veltrix.core.subprocess_safe import run_safe

__all__ = ["PrivescAdapter", "CHECKS"]

#: Check categories from the upstream README / docs/checks.md.
CHECKS: tuple[str, ...] = (
    "system",
    "suid",
    "capabilities",
    "sudo",
    "cron",
    "services",
    "processes",
    "filesystem",
    "package",
    "autostart",
    "privileges",
)

_CLAIM_BY_CONFIDENCE = {
    "CONFIRMED": ClaimType.OBSERVED,
    "LIKELY": ClaimType.INFERRED,
    "POSSIBLE": ClaimType.HYPOTHESIS,
}

_OPERATIONS: dict[str, OperationSpec] = {
    "scan": OperationSpec(
        name="scan",
        description="Enumerate the local host for privilege-escalation misconfigurations (read-only).",
        params=("checks", "include_actions", "timeout"),
    ),
}


class PrivescAdapter(ModuleAdapter):
    name = "privesc"
    title = "PrivAudit"
    description = "Local privilege-escalation audit: SUID, sudoers, cron, capabilities, services, PATH."
    kind = ModuleKind.CLI
    engine_repo = "Privesc-Audit"
    entry_point = "./privesc-auditor --json (C11 binary built by make)"

    def __init__(self) -> None:
        self._started = False
        self._version = ""
        self._binary: Path | None = None

    @property
    def operations(self) -> dict[str, OperationSpec]:
        return _OPERATIONS

    def _binary_path(self) -> Path:
        return engines.engine_dir("Privesc-Audit") / "privesc-auditor"

    def probe(self) -> ProbeResult:
        try:
            binary = self._binary_path()
        except Exception as exc:  # noqa: BLE001
            return ProbeResult(available=False, reason=str(exc))
        if not binary.is_file():
            return ProbeResult(
                available=False,
                reason=(
                    f"compiled binary not found at {binary}. Build it read-only with "
                    "`make` in engines/Privesc-Audit (needs a C11 compiler such as cc)."
                ),
            )
        try:
            result = run_safe([str(binary), "--version"], timeout=10)
        except SubprocessError as exc:
            return ProbeResult(available=False, reason=str(exc))
        version = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
        if result.returncode != 0 or not version:
            return ProbeResult(
                available=False,
                reason=f"privesc-auditor --version failed: {result.stderr.strip() or result.returncode}",
            )
        return ProbeResult(
            available=True,
            version=version,
            entry_point=self.entry_point,
            details={"binary": str(binary)},
        )

    def start(self, ctx: ModuleContext) -> None:
        probe = self.probe()
        if not probe.available:
            raise RuntimeError(probe.reason)
        binary = self._binary_path()
        ctx.permissions.check_executable(binary)
        self._binary = binary
        self._version = probe.version
        self._started = True
        ctx.emit(self.name, f"{probe.version} ready ({binary})")

    def stop(self) -> None:
        self._started = False
        self._binary = None

    def run(self, operation: str, params: dict[str, Any], ctx: ModuleContext) -> ModuleResult:
        if not self._started or self._binary is None:
            return failure(self.name, operation, "Privesc-Audit adapter is not started")
        if operation != "scan":
            return failure(self.name, operation, f"unknown operation {operation!r}")

        raw_checks = params.get("checks")
        if isinstance(raw_checks, str):
            raw_checks = [part.strip() for part in raw_checks.split(",") if part.strip()]
        checks: list[str] = []
        if isinstance(raw_checks, (list, tuple)):
            for item in raw_checks:
                name = clean_text(item, 40).lower()
                if name and name not in checks:
                    checks.append(name)
        unknown = [name for name in checks if name not in CHECKS]
        if unknown:
            return failure(
                self.name,
                "scan",
                f"unknown check category: {', '.join(unknown)} (valid: {', '.join(CHECKS)})",
            )
        include_actions = bool(params.get("include_actions", True))
        timeout = _clamp(params.get("timeout", ctx.config.subprocess_timeout_seconds), 5, 3600)

        argv = [str(self._binary), "--json", "--no-color"]
        for name in checks:
            argv += ["--check", name]
        try:
            ctx.permissions.check_executable(self._binary)
        except PermissionDenied as exc:
            return failure(self.name, "scan", str(exc))

        ctx.emit(
            self.name,
            "running privesc-auditor "
            + (f"for categories: {', '.join(checks)}" if checks else "(all categories)"),
        )
        try:
            completed = run_safe(argv, timeout=timeout, max_output_bytes=8_000_000)
        except SubprocessError as exc:
            return failure(self.name, "scan", str(exc))
        if completed.timed_out:
            return failure(self.name, "scan", f"privesc-auditor timed out after {timeout}s")
        if not completed.stdout.strip():
            return failure(
                self.name,
                "scan",
                f"privesc-auditor returned no report (exit {completed.returncode}): "
                f"{completed.stderr.strip()[:500]}",
            )
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            return failure(
                self.name,
                "scan",
                f"privesc-auditor output is not valid JSON (exit {completed.returncode}): {exc}",
            )
        if not isinstance(payload, dict) or not isinstance(payload.get("findings"), list):
            return failure(self.name, "scan", "privesc-auditor JSON report has an unexpected shape")
        if completed.returncode not in (0, 1, 2, 3):
            return failure(
                self.name,
                "scan",
                f"privesc-auditor failed with exit code {completed.returncode}: "
                f"{completed.stderr.strip()[:500]}",
            )

        normalised = self._normalise(payload, include_actions)
        summary_block = payload.get("summary", {})
        host = payload.get("host", {})
        summary = (
            f"Privesc audit on {clean_text(host.get('user'), 80)}@{clean_text(host.get('platform'), 40)}: "
            f"{summary_block.get('total', len(normalised.findings))} finding(s) "
            f"(critical {summary_block.get('critical', 0)}, high {summary_block.get('high', 0)}, "
            f"medium {summary_block.get('medium', 0)}, low {summary_block.get('low', 0)}, "
            f"info {summary_block.get('info', 0)}; exit {completed.returncode})"
        )
        ctx.emit(self.name, summary)
        ctx.audit.record(
            "privesc.scan",
            allowed=True,
            checks=checks,
            exit_code=completed.returncode,
            findings=len(normalised.findings),
        )
        return ModuleResult(
            ok=True,
            module=self.name,
            operation="scan",
            summary=summary,
            payload=normalised,
            raw={
                "host": payload.get("host", {}),
                "coverage": payload.get("coverage", {}),
                "summary": summary_block,
                "version": payload.get("version", self._version),
            },
        )

    # -- normalisation ----------------------------------------------------

    def _normalise(self, payload: dict[str, Any], include_actions: bool) -> ModulePayload:
        captured_at = _now()
        host = payload.get("host", {}) if isinstance(payload.get("host"), dict) else {}
        platform = clean_text(host.get("platform"), 40) or "host"
        user = clean_text(host.get("user"), 80) or "unknown"
        uid = host.get("uid", "")
        host_attributes = {
            key: clean_text(host.get(key), 200) if isinstance(host.get(key), str) else host.get(key)
            for key in ("platform", "elevated", "user", "uid", "distro", "kernel", "arch")
            if key in host
        }
        coverage = payload.get("coverage", {}) if isinstance(payload.get("coverage"), dict) else {}
        host_asset = Asset(
            id=stable_id("ast", self.name, "host", platform, user, str(uid)),
            module=self.name,
            type="host",
            name=f"{user}@{platform}",
            attributes={"host": host_attributes, "coverage": coverage},
            first_seen=captured_at,
            last_seen=captured_at,
            provenance=Provenance(
                module=self.name,
                engine="Privesc-Audit",
                engine_version=self._version,
                method="host enumeration",
                claim_type=ClaimType.OBSERVED,
                native_id=f"{user}@{platform}",
                native={},
                captured_at=captured_at,
            ),
        )

        findings: list[Finding] = []
        evidence: list[Evidence] = []
        for entry in payload.get("findings", []):
            if not isinstance(entry, dict):
                continue
            check_id = clean_text(entry.get("check_id"), 120) or "privesc.unknown"
            category = clean_text(entry.get("category"), 60) or "unknown"
            path = clean_text(entry.get("path"), 1000)
            title = clean_text(entry.get("title"), 400) or check_id
            detail = clean_text(entry.get("detail"), 8000)
            confidence_label = clean_text(entry.get("confidence"), 40).upper()
            claim = _CLAIM_BY_CONFIDENCE.get(confidence_label, ClaimType.INFERRED)
            actions = [
                clean_text(action, 1000)
                for action in (entry.get("actions") or [])
                if clean_text(action, 1000)
            ]
            native_id = f"{check_id}|{path}"
            finding_id = stable_id("fnd", self.name, native_id)
            remediation = "\n".join(f"- {action}" for action in actions) if include_actions and actions else (
                "Review the observed condition and confirm it with a human check." if not actions else
                "Next-step commands omitted (include_actions is off)."
            )
            evidence_item = make_evidence(
                module=self.name,
                kind="host_observation",
                description=title,
                content=f"path: {path or '(host)'}\ncheck: {check_id}\ncategory: {category}\ndetail: {detail}",
                uri=path,
                finding_refs=[finding_id],
                evidence_id=stable_id("ev", self.name, finding_id),
                captured_at=captured_at,
                provenance=Provenance(
                    module=self.name,
                    engine="Privesc-Audit",
                    engine_version=self._version,
                    method=f"read-only host enumeration ({category})",
                    claim_type=claim,
                    native_id=check_id,
                    native={"category": category, "path": path},
                    captured_at=captured_at,
                ),
                attributes={"check_id": check_id, "category": category, "path": path},
            )
            evidence.append(evidence_item)
            findings.append(
                Finding(
                    id=finding_id,
                    module=self.name,
                    native_id=native_id,
                    asset_ref=host_asset.id,
                    title=title,
                    description=detail,
                    severity=normalize_severity(entry.get("severity")),
                    confidence=confidence_from_label(confidence_label, 0.5),
                    verification="",
                    evidence_refs=[evidence_item.id],
                    timestamp=captured_at,
                    remediation=remediation,
                    impact="",
                    provenance=Provenance(
                        module=self.name,
                        engine="Privesc-Audit",
                        engine_version=self._version,
                        method=f"{check_id} ({category})",
                        claim_type=claim,
                        native_id=check_id,
                        native={
                            "check_id": check_id,
                            "category": category,
                            "confidence": confidence_label,
                            "path": path,
                            "actions": actions[:20] if include_actions else [],
                        },
                        captured_at=captured_at,
                    ),
                    attributes={
                        "category": category,
                        "path": path,
                        "actions": actions[:20] if include_actions else [],
                    },
                )
            )

        return ModulePayload(
            assets=[host_asset],
            findings=findings,
            evidence=evidence,
            raw=payload,
        )


def _clamp(value: Any, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = low
    return max(low, min(high, number))


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
