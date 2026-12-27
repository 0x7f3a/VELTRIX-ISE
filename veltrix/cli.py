"""Command line entry point for VELTRIX-ISE (``veltrix``).

Examples::

    veltrix                         launch the unified desktop workspace
    veltrix modules                 list modules, kinds and availability
    veltrix investigations          list investigations
    veltrix new-investigation NAME  create an investigation
    veltrix run MODULE OPERATION --params '{"sample_id": "branch-flat"}'
    veltrix nexus INVESTIGATION_ID  run NEXUS analysis on an investigation
    veltrix report INVESTIGATION_ID generate unified reports
    veltrix serve                   start the local API (default 127.0.0.1:8765)
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from veltrix import APP_NAME, __version__
from veltrix.app import VeltrixApp


def _print(payload: object) -> None:
    if isinstance(payload, str):
        print(payload)
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="veltrix",
        description=f"{APP_NAME} — Integrated Security Engineering Environment",
    )
    parser.add_argument("--home", default=None, help="workspace directory (default: $VELTRIX_HOME or ~/.local/share/veltrix)")
    parser.add_argument("--version", action="store_true", help="print the VELTRIX-ISE version and exit")
    parser.add_argument("-v", "--verbose", action="store_true", help="verbose logging to stderr")
    sub = parser.add_subparsers(dest="command")

    gui = sub.add_parser("gui", help="launch the unified desktop workspace")
    gui.add_argument("--smoke", action="store_true", help="start the window, process events once and exit (CI check)")

    modules = sub.add_parser("modules", help="list modules, kinds and availability")
    modules.add_argument("--json", action="store_true", help="machine-readable output")

    run = sub.add_parser("run", help="run one module operation")
    run.add_argument("module")
    run.add_argument("operation")
    run.add_argument("--params", default="{}", help="JSON object with operation parameters")
    run.add_argument("--investigation", default=None, help="investigation id (or name) to store results in")
    run.add_argument("--create-investigation", default=None, help="create this investigation first")
    run.add_argument("--json", action="store_true", help="machine-readable output")

    sub.add_parser("investigations", help="list investigations").add_argument("--json", action="store_true")

    new_inv = sub.add_parser("new-investigation", help="create an investigation")
    new_inv.add_argument("name")
    new_inv.add_argument("--description", default="")

    report = sub.add_parser("report", help="generate unified JSON and Markdown reports")
    report.add_argument("investigation")
    report.add_argument("--json", action="store_true")

    nexus = sub.add_parser("nexus", help="run NEXUS analysis on an investigation")
    nexus.add_argument("investigation")
    nexus.add_argument("--json", action="store_true")

    serve = sub.add_parser("serve", help="start the local API gateway")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)
    return parser


def _resolve_investigation(app: VeltrixApp, reference: str | None, create: str | None) -> str | None:
    if create:
        return app.create_investigation(create).id
    if not reference:
        return None
    direct = app.services.investigations.get(reference)
    if direct is not None:
        return direct.id
    for item in app.services.investigations.list():
        if item.name == reference or item.name.lower() == reference.lower():
            return item.id
    raise SystemExit(f"investigation not found: {reference}")


def _cmd_modules(app: VeltrixApp, as_json: bool) -> int:
    rows = []
    for info in app.module_infos():
        probe = app.modules.refresh_probe(info.name)
        rows.append(
            {
                **info.to_dict(),
                "available": probe.available,
                "version": probe.version or info.version,
                "reason": probe.reason,
                "operations": info.operations,
            }
        )
    if as_json:
        _print(rows)
    else:
        for row in rows:
            state = "available" if row["available"] else f"unavailable ({row['reason']})"
            print(f"{row['name']:<9} {row['kind']:<7} {state:<20} {row['version']}")
            for operation, description in row["operations"].items():
                print(f"    {operation:<16} {description}")
    return 0


def _cmd_run(app: VeltrixApp, args: argparse.Namespace) -> int:
    try:
        params = json.loads(args.params)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"--params is not valid JSON: {exc}")
    if not isinstance(params, dict):
        raise SystemExit("--params must be a JSON object")
    investigation_id = _resolve_investigation(app, args.investigation, args.create_investigation)
    result = app.run_module(args.module, args.operation, params, investigation_id=investigation_id)
    if args.json:
        _print(
            {
                "ok": result.ok,
                "module": result.module,
                "operation": result.operation,
                "summary": result.summary,
                "error": result.error,
                "duration_seconds": result.duration_seconds,
                "artifacts": list(result.artifacts),
                "counts": {
                    "findings": len(result.payload.findings) if result.payload else 0,
                    "assets": len(result.payload.assets) if result.payload else 0,
                    "evidence": len(result.payload.evidence) if result.payload else 0,
                    "relationships": len(result.payload.relationships) if result.payload else 0,
                },
            }
        )
    else:
        print(result.summary or ("ok" if result.ok else "failed"))
        if not result.ok:
            print(f"error: {result.error}", file=sys.stderr)
        for path in result.artifacts:
            print(f"artifact: {path}")
    return 0 if result.ok else 1


def _cmd_serve(app: VeltrixApp, args: argparse.Namespace) -> int:
    import uvicorn

    from veltrix.core.api import create_api

    host = args.host or app.config.api_host
    port = args.port or app.config.api_port
    print(f"VELTRIX-ISE local API on http://{host}:{port} (workspace {app.home})")
    uvicorn.run(create_api(app), host=host, port=port, log_level="warning")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if args.version:
        print(f"{APP_NAME} {__version__}")
        return 0

    command = args.command or "gui"

    with VeltrixApp(args.home, verbose=args.verbose) as app:
        if command == "gui":
            from veltrix.gui.app import run_gui

            return run_gui(app, smoke=bool(getattr(args, "smoke", False)))
        if command == "modules":
            return _cmd_modules(app, bool(getattr(args, "json", False)))
        if command == "run":
            return _cmd_run(app, args)
        if command == "investigations":
            items = [item.model_dump(mode="json") for item in app.services.investigations.list()]
            if args.json:
                _print(items)
            else:
                for item in items:
                    findings = len(app.services.findings.list(item["id"]))
                    print(f"{item['id']}  {item['name']}  ({findings} findings)")
                if not items:
                    print("No investigations yet.")
            return 0
        if command == "new-investigation":
            item = app.create_investigation(args.name, args.description)
            _print(item.model_dump(mode="json"))
            return 0
        if command == "report":
            investigation_id = _resolve_investigation(app, args.investigation, None)
            if not investigation_id:
                raise SystemExit("investigation not found")
            reports = app.generate_report(investigation_id)
            if args.json:
                _print([item.model_dump(mode="json") for item in reports])
            else:
                for item in reports:
                    print(f"{item.format}: {item.path}")
            return 0
        if command == "nexus":
            investigation_id = _resolve_investigation(app, args.investigation, None)
            if not investigation_id:
                raise SystemExit("investigation not found")
            result = app.visualize_with_nexus(investigation_id)
            if args.json:
                _print(
                    {
                        "ok": result.ok,
                        "summary": result.summary,
                        "error": result.error,
                        "document": result.raw if result.ok else {},
                    }
                )
            else:
                print(result.summary or ("ok" if result.ok else "failed"))
                if not result.ok:
                    print(f"error: {result.error}", file=sys.stderr)
                else:
                    raw = result.raw or {}
                    block = raw.get("summary", {})
                    print(
                        f"nodes {block.get('nodes', 0)} · edges {block.get('edges', 0)} · "
                        f"correlations {block.get('correlations', 0)} · "
                        f"recommendations {block.get('recommendations', 0)} ({block.get('nexus_method', '')})"
                    )
            return 0 if result.ok else 1
        if command == "serve":
            return _cmd_serve(app, args)
        parser.print_help()
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
