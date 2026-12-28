# Architecture

VELTRIX-ISE is a modular desktop application, not a microservice system. One Python process hosts
the core, the GUI (PySide6), the CLI and an optional local HTTP API. Five adapters isolate the five
engines. The engines stay untouched under `engines/` and keep their own standalone entry points.

## 1. Layers

```
+-----------------------------------------------------------------------------+
| Interface          GUI (veltrix/gui)   CLI (veltrix/cli.py)   API (core/api.py) |
+-----------------------------------------------------------------------------+
| Controller         VeltrixApp (veltrix/app.py)                               |
|                    run_module, visualize_with_nexus, generate_report, close  |
+-----------------------------------------------------------------------------+
| Core               ModuleManager · SharedServices · PermissionManager        |
|                    Workspace (SQLite) · EventBus · Config · Logging/Audit    |
+-----------------------------------------------------------------------------+
| Adapters           modules/aurora · netforge · adaudit · privesc · nexus     |
+-----------------------------------------------------------------------------+
| Engines            engines/AURORA · NETFORGE · AD-Audit · Privesc-Audit · NEXUS |
+-----------------------------------------------------------------------------+
```

**One controller, three front ends.** `VeltrixApp` owns the workspace, config, logger, permissions,
module manager and shared services. The GUI, the CLI and the FastAPI gateway call the same methods,
so permission checks and audit logging are identical on every path. The API binds to `127.0.0.1`
by default; it is not a remote service.

**Adapters are the only engine-aware code.** `veltrix/core` and `veltrix/gui` never import engine
packages directly. Each adapter imports its engine lazily inside `probe`/`start`/operation methods,
so a broken or missing engine degrades to "module unavailable" with a reason instead of blocking
application startup.

## 2. Module contract (`veltrix/core/module_api.py`)

Every adapter subclasses `ModuleAdapter` and declares:

| Member | Purpose |
|---|---|
| `name`, `title`, `kind` (`CLI`, `HYBRID`), `description` | Identity; `kind` classifies how the engine is normally driven |
| `operations() -> list[OperationSpec]` | Named operations with parameter schema, whether they are long-running and whether they need authorisation |
| `probe() -> ProbeResult` | Is the engine importable/runnable? Version and reason if not |
| `start() / stop()` | Lifecycle hooks (lazy imports, isolated engine paths, cleanup) |
| `execute(operation, params, ctx) -> ModuleResult` | Runs one operation and returns normalised `ModulePayload` |
| `apply_theme / create_gui_widget / shutdown_gui_widget` | Optional native GUI embedding (NETFORGE, NEXUS) |

`ModuleContext` carries the investigation id, workspace paths and `SharedServices` (used by NEXUS
to read the shared data model). `ModulePayload` is the normalised output: `assets`, `findings`,
`evidence`, `relationships`, `report_kind`, `artifacts`, `summary`, `raw`. `ModuleResult` wraps
success/failure, duration, events and the payload. Adapters report failure with `failure(...)`; the
manager never raises into the UI.

`ModuleManager` discovers adapters from the `veltrix.modules` package, guards state transitions
(`registered → ready → stopped`), records the state in the event bus and audit log, and refuses
operations for disabled or unavailable modules. Modules start lazily on first use and all run that
were started are stopped during `VeltrixApp.close()`.

## 3. Shared data model (`veltrix/core/schemas.py`, `workspace.py`, `services.py`)

Pydantic v2 models, schema version `1.0`:

* `Investigation`, `Asset`, `Finding`, `Evidence`, `Relationship`, `ReportRecord`, `Event`,
  `Remediation`, `ClaimType {observed, inferred, hypothesis}`, `Severity`, `Provenance`.
* IDs are deterministic where possible (`stable_id`) so re-running an operation updates rather than
  duplicates rows.
* `Finding` references its asset, evidence ids, module, native id, severity, confidence, timeline
  timestamp, remediation, impact and provenance.
* `Evidence` stores the original artefact text/JSON, media type and SHA-256 digest.
  `Evidence.verify()` recomputes the digest; `Workspace.verify_evidence(investigation)` reports
  totals and invalid items. Nothing executes evidence content.
* Text from engines or files passes through `clean_text` (control characters stripped, length
  bounded) and is only ever rendered as text in the GUI (HTML is escaped in rich-text views).

`SharedServices.ingest_payload(investigation_id, module, payload)` is the single ingestion point:
it upserts assets, evidence, findings, relationships and remediation records in one transaction and
emits events. All four scanner adapters produce the same payload shape, so the same ingestion path
works for AURORA, NETFORGE, AD-Audit and PrivAudit. Reports are generated from the stored model, not
from live engine objects, so a report always reflects what is in the investigation.

`Workspace` is a thin SQLite layer (WAL, foreign keys, one connection guarded by a lock). Schema
migrations are keyed by `PRAGMA user_version`. The same `workspace.db` can be reopened by a later
process; an investigation, its findings, evidence and reports survive restart (covered by
`tests/test_end_to_end.py`).

## 4. NEXUS as shared intelligence (`veltrix/modules/nexus.py`, `VeltrixApp.visualize_with_nexus`)

1. The user (or CLI/API) selects **Visualize with NEXUS** / `veltrix nexus <investigation>`.
2. The adapter reads findings, assets and relationships for the investigation from
   `SharedServices` and builds NEXUS's own `Project` model: one node per finding and per asset,
   `affects` edges finding→asset with per-edge provenance, and module relationship edges.
3. It runs NEXUS's `nexus.core.analysis.analyze_project` (the DONE workflow) with
   `MitreClient(allow_network=False)` against the bundled MITRE ATT&CK snapshot and the local tool
   catalog. No network access is required or used.
4. The result document (`veltrix-nexus-analysis`) contains the graph, summary, correlations,
   timeline, recommendations, validation and limitations. Correlations are produced only from
   findings that share an `asset_ref` in the stored data; every correlation and edge keeps its
   provenance and is marked `inferred`.
5. Advisory recommendations are tagged `hypothesis` and stay inside the document. NEXUS creates no
   findings and no shared-data relationships except `correlates_with` links between findings that
   the shared-asset rule already supports.
6. The document is saved as a report of kind `nexus_analysis`. The NEXUS view renders the graph,
   summary, correlations, timeline, recommendations and validation; later sessions load the latest
   saved analysis.

## 5. GUI architecture (`veltrix/gui/`)

* `MainWindow`: persistent sidebar (nine entries), top bar with investigation selector, central
  `QStackedWidget` of views, bottom `TerminalPanel`, right `Inspector`. Views are created lazily on
  first navigation and kept alive afterwards, so module state survives navigation.
* `BaseView`: build/refresh lifecycle; `on_activated()` triggers lazy work (for example creating the
  embedded NETFORGE window the first time the view is shown).
* `FunctionWorker(QThread)`: module runs, NEXUS analysis and report generation execute off the UI
  thread; results return through signals to `run_async` callbacks. Errors go to the terminal,
  inspector and status bar — never a blocking modal dialog.
* Theme: a single application stylesheet in `theme.py` (black `#0a0a0c`, gold `#e7b64f`, neutral
  greys). NETFORGE and NEXUS native windows apply their own engine stylesheet to the application
  while shown. `MainWindow.ensure_theme(owner)` re-applies the VELTRIX stylesheet only when the
  current owner differs, avoiding stylesheet churn on every navigation.
* Embedded engines: `NetforgeView` hosts NETFORGE's `MainWindow` and `NexusView` (second tab) hosts
  NEXUS's `MainWindow`. The adapters convert the engine window into a child widget
  (`Qt.Widget` flag + `setParent`) without changing engine code, so it renders inside the workspace
  rather than as a second OS window.
* `GraphCanvas`: a QGraphicsView canvas drawing the NEXUS graph from the analysis document
  (assets and findings as nodes, edges coloured by provenance/relationship type).

## 6. Security boundaries

| Boundary | Implementation |
|---|---|
| Active scanning authorisation | `require_authorization` config; AURORA and NETFORGE test operations refuse when it is missing; AURORA scope rules are only added when `authorize` is set. |
| Target scope | AURORA scope policy (allow/exclude rules) is created by the adapter; private/loopback targets need `allow_private`. |
| File reads | AD-Audit dataset paths and NETFORGE project files must be inside operator-granted read roots, the workspace, or the engine directory (`PermissionManager`, `veltrix/core/permissions.py`). Path traversal is rejected after `resolve()`. |
| Subprocess | `subprocess_safe.run_safe`: argv list, no shell, absolute executable inside the engines directory, clean environment with an allow-list, rejects `LD_PRELOAD`-style overrides, timeout in seconds, captured stdout/stderr. Used by PrivAudit and by `probe` checks. |
| Untrusted input | Parameter dictionaries are type/size validated per operation. Engine text is sanitised, never executed. Reports/evidence are parsed with `json.loads`, not `eval`. |
| Imported project documents | NETFORGE `analyze_file` validates JSON and the project's `schema_version` before constructing the model. |
| Audit | Every start/run/stop, NEXUS analysis, report generation, permission grant and config save writes a JSON line to `<home>/logs/audit.log`. |
| Dependency isolation | Each engine keeps its own data directory under `<home>/engines/<name>/`; NETFORGE's SQLite DB and NEXUS's paths are redirected there via environment/`Paths`; AURORA workspace and reports stay inside the VELTRIX workspace. |

The engines are not sandboxed from the process (they are libraries in-process, except the PrivAudit
binary which runs as a subprocess). See "Known limitations" in the final report.

## 7. Configuration and logging

`veltrix/core/config.py`: TOML at `<home>/config.toml`, parsed with `tomllib`, validated with
bounded integers and strict types; unknown top-level tables are ignored, invalid values raise
`ConfigError`. Defaults are written on first start. See [CONFIGURATION.md](CONFIGURATION.md).

`veltrix/core/logging_setup.py`: rotating application log `<home>/logs/veltrix.log`, console/stderr
in verbose mode, and the JSONL audit log. The GUI terminal panel mirrors `veltrix.*` logger records.
Engine loggers stay under their own names (`netforge.*`, `nexus.*`, `adaudit.*`, `aurora.*`).

## 8. Architectural decisions (ADR summary)

| # | Decision | Reason |
|---|---|---|
| 1 | Keep engines as unmodified checkouts under `engines/` (separate repositories, not committed here), loaded via `sys.path` append (`VELTRIX_ENGINES_DIR` overrides) | Preserves upstream repos, licences and standalone use; no packaging fork. |
| 2 | Python + PySide6 desktop shell; engines loaded in-process except PrivAudit | All Python engines expose importable APIs; PySide6 is already required by NETFORGE and NEXUS. |
| 3 | FastAPI + uvicorn for an optional local API, same controller as GUI/CLI | Cheap automation path without a second business layer; binds to loopback. |
| 4 | SQLite workspace with a normalised Pydantic model and one ingestion point | Local persistence with zero services; modules exchange data through the model, not direct imports. |
| 5 | Embedded GUI engines are their real `MainWindow` objects reparented as child widgets | No rewrite, full feature parity (designer, simulation, reports, NEXUS graph editor). |
| 6 | NEXUS builds its project from shared data; its output is an advisory report, never findings | "Do not invent findings or relationships"; hypotheses stay distinguishable. |
| 7 | Evidence is stored with SHA-256 and verified on demand | Integrity requirement; tamper-evident reports. |
| 8 | Claim types observed/inferred/hypothesis on findings, relationships, evidence provenance and NEXUS output | Separates facts from conclusions from AI advisory text. |
| 9 | Subprocess only through `run_safe`, absolute executable restricted to `engines/` | Shell-free, env-controlled; the only binary engine is PrivAudit. |
| 10 | Stylesheet owner tracking (`"veltrix"`, `"netforge"`, `"nexus"`) | Engine GUIs apply app-wide stylesheets; without owner tracking every navigation re-polished the whole app (~2 s). |
| 11 | GUI operations run in `FunctionWorker` threads; errors are non-modal | Keeps the window responsive during scans and report generation. |
| 12 | AD-Audit, AURORA, NETFORGE get dedicated form views; PrivAudit gets a check-selector view | Each CLI engine is presented as a GUI workflow while its engine logic and CLI entry points remain intact. |

## 9. Error handling

* Engine import or probe failures return `ProbeResult(available=False, reason=...)`; the module is
  listed as unavailable with the reason and the other four modules keep working.
* Operation failures return `ModuleResult(ok=False, error=...)`; the GUI shows the error in the
  terminal, inspector and status bar; the CLI exits 1 with the error on stderr; the API returns
  `ok: false` (or 404/409/403 for transport-level errors).
* Missing investigations, unknown modules, unknown operations, disallowed paths and missing
  authorisation are explicit errors (`PermissionDenied`, `ModuleError`, `WorkspaceError`).
* On shutdown, `VeltrixApp.close()` saves nothing that was not saved, stops started modules, shuts
  down embedded engine widgets and closes the SQLite connection.
