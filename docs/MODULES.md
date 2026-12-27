# Module integration

Each engine is wrapped by an adapter in `veltrix/modules/`. An adapter imports the engine lazily,
calls its real functions or binary, and maps the result into the shared data model. The engines
are never modified. Every operation is available from the GUI, the CLI (`veltrix run ...`) and the
API (`POST /modules/{name}/run`).

Common rules:

* **Parameters** are validated per operation (types, lengths, allowed values). Unknown extra keys
  are ignored.
* **Investigation** results are stored in the active investigation when one is given; otherwise the
  operation still runs and returns its payload, but nothing is persisted.
* **Shutdown**: `stop()` drops references, stops the subprocess (none is left running) and marks
  the module `stopped`. The embedded GUI windows are shut down by the GUI before the application
  exits.
* **Failure** is returned as `ModuleResult(ok=False, error=...)` with the engine's message; nothing
  is raised into the GUI.

Module names and kinds (`veltrix modules`):

| Name | Kind | Engine | Adapter |
|---|---|---|---|
| `aurora` | CLI (library used directly) | AURORA web assessment framework | `veltrix/modules/aurora.py` |
| `netforge` | HYBRID (CLI core + native GUI) | NETFORGE network security workstation | `veltrix/modules/netforge.py` |
| `adaudit` | CLI (library used directly) | AD-Audit Active Directory audit | `veltrix/modules/adaudit.py` |
| `privesc` | CLI (compiled binary) | Privesc-Audit `privesc-auditor` | `veltrix/modules/privesc.py` |
| `nexus` | HYBRID (intelligence library + native GUI) | NEXUS attack-path intelligence platform | `veltrix/modules/nexus.py` |

---

## AURORA — web application security assessment

* **Kind:** CLI / Python library (`engines/AURORA/src`, package `aurora`, standalone entry point
  `aurora = aurora.cli.main:entrypoint`).
* **Used API:** `aurora.core.client.create_client`, `aurora.core.scanner.run_scan`,
  `aurora.core.scope.ScopePolicy` / `ScopeRule`, `aurora.reporting.writer.write_reports`.
* **Operations:**
  * `version` — returns engine version, workspace and current scope rules.
  * `scope_add` — `{"target": "https://example.test/"}` or an exclusion prefixed with `!`.
  * `scan` — `{"target": URL, "max_pages": int=20, "max_active_requests": int=60,
    "allow_private": bool=false, "authorize": bool=false, "scope": [...]}`.
* **Authorisation:** with `require_authorization` on (default), `scan` requires `authorize: true`.
  A scope rule for the target is added to the AURORA scope only when `authorize` is true. Loopback
  and private addresses are rejected unless `allow_private` is true.
* **Data produced:** observed findings for the crawled web application (headers, cookies, forms,
  exposed paths, transport settings, ...), one asset per target/URL, HTTP request/response evidence
  captured by AURORA, and relationships finding→asset. AURORA's own HTML/JSON reports are written
  under `<home>/engines/aurora/reports`.
* **GUI:** `AURORA` view — target, max pages, active requests, `allow_private`, `authorize`
  checkboxes, scope add, run button, findings table and inspector. Runs in a worker thread.
* **Isolation:** AURORA's home/workspace is redirected into `<home>/engines/aurora` (or
  `aurora.home` in config).
* **Standalone entry point preserved:** `PYTHONPATH=engines/AURORA/src python -m aurora` still
  works, unchanged.

## NETFORGE — network security simulation and validation

* **Kind:** HYBRID — PySide6 desktop GUI plus a deterministic core library
  (`engines/NETFORGE`, package `netforge`, standalone entry point `netforge = netforge.ui.app:run`).
* **Used API:** `netforge.core.analysis.analyze_project`, `netforge.core.samples` (bundled projects
  `branch-flat`, `enterprise-dmz`, `hardened-campus`), `netforge.core.models.Project`,
  `netforge.core.reporting`.
* **Operations:**
  * `list_samples` — list bundled sample topologies.
  * `analyze_sample` — `{"sample_id": "branch-flat" | "enterprise-dmz" | "hardened-campus"}`.
  * `analyze_project` — `{"project": <NETFORGE project dict>}` (the JSON form of a NETFORGE
    project; used by the GUI bridge on the project open in the native designer).
  * `analyze_file` — `{"path": "/abs/or/relative/project.json"}`; the path must lie inside an
    operator-granted read root, the workspace or the engine directory. JSON and the project's
    `schema_version` are validated.
* **Data produced:** devices, links, zones, subnets and services as assets; findings from the Red
  (attacker) and Blue (defender) perspectives with severity, score, category, remediation and
  evidence; connectivity/trust relationships. Raw analysis (posture scores, grades) is kept in
  `raw`.
* **GUI:** `NETFORGE` view embeds NETFORGE's own `MainWindow` (Overview, Designer, Analysis,
  Simulation, Findings, Reports, Settings — untouched). A thin strip above it adds **Import current
  findings into investigation** (analyses the open project via the adapter and ingests it) and
  **Visualize with NEXUS**.
* **Embedding:** the adapter creates `netforge.ui.main_window.MainWindow` with the holder widget as
  parent and converts it to an embedded child (`Qt.Widget` window flag, `setMinimumSize` reset).
  No engine file is edited.
* **Isolation:** `NETFORGE_DB` points at `<home>/engines/netforge/netforge.db`, so the embedded
  workstation uses a workspace-local project database.
* **GUI theme:** the engine's own `netforge.ui.theme.apply_theme` is applied while the view is
  active; VELTRIX restores its theme on other views.
* **Failure mode:** if Qt cannot load, the view shows the exact error and the core operations remain
  available via CLI/API.

## AD-Audit — Active Directory privilege-path audit

* **Kind:** CLI / Python library (`engines/AD-Audit`, package `adaudit`, standalone entry points
  `adaudit` / `ad-audit` = `adaudit.cli:main`).
* **Used API:** `adaudit.ingest.collectors.load_dataset` (or the package's `load_dataset` export),
  `adaudit.core.analysis.analyse`, `adaudit.report.json_report.build`,
  `adaudit.report.text.render`.
* **Operations:**
  * `analyse` — `{"inputs": ["<path>", ...], "format": "auto|zip|dir|json"?}`. Accepts a
    BloodHound/SharpHound ZIP or directory, an AD-Audit JSON export, or a directory of those. The
    bundled synthetic dataset `engines/AD-Audit/examples/corp-example` is readable by default.
    Any path outside granted read roots is refused with a permission error.
* **Data produced:** users, groups, computers, domains, GPOs and OUs as assets; findings for
  privilege paths, risky ACLs, Kerberos exposure and hygiene issues with severity, confidence,
  impact, remediation and evidence; relationships between AD objects (member-of, admin-to, etc.)
  with provenance.
* **GUI:** `AD-Audit` view — dataset path, format, run button, summary counts, findings table and
  inspector. The operator can grant a read root for a dataset directory from Settings.
* **Read-only:** AD-Audit never contacts a domain controller in this integration; it analyses
  exported data only.

## PrivAudit — local privilege-escalation audit

* **Kind:** CLI — compiled C binary `engines/Privesc-Audit/privesc-auditor` (v2.1.0, built from
  `main.c`). The binary is the engine's entry point; no library API exists.
* **Invocation:** `run_safe([privesc-auditor, "--json", "--no-color", "--check", <id>, ...])` —
  argv list, no shell, clean environment, timeout from `subprocess.timeout_seconds` (default 120),
  executable resolved inside `engines/`. Exit codes: 0 clean, 1 usage/internal, 2 findings (high or
  medium), 3 findings (critical). Exit codes 0–3 are treated as successful audits.
* **Operations:**
  * `list_checks` — the engine's check ids with titles and descriptions (from the binary / docs;
    the docs check reports 113 check ids matching `docs/checks.md` in the engine repository).
  * `scan` — `{"checks": ["filesystem", "sudo", ...]}` or `{}` for all checks.
* **Data produced:** observed findings for the local host (one asset for the host), evidence
  containing the engine's JSON entry for each finding, severity, remediation and check id. Only
  read-only checks are run; the binary is never asked to modify the system.
* **GUI:** `PrivAudit` view — check list (selectable, default read-only subset), run button,
  severity counters, findings table and inspector. The scan runs off the UI thread.
* **Blocked/notes:** the binary is Linux-specific and must exist; per-check output parsing is
  tolerant of unknown extra fields.

## NEXUS — attack-path intelligence and visualisation

* **Kind:** HYBRID — PySide6 desktop GUI plus a library (`engines/NEXUS`, package `nexus`,
  standalone entry point `nexus = nexus.desktop.launcher:main`).
* **Used API:** `nexus.catalog.load_catalog` (tool catalog), `nexus.core.analysis.analyze_project`,
  `nexus.reporting` `build_report_payload`, `nexus.mitre.client.MitreClient(allow_network=False)`,
  and the `Project`/node/edge models to construct the analysis input from shared data.
* **Isolation:** NEXUS `Paths` and `Settings(allow_network=False)` point at
  `<home>/engines/nexus/{config,data,cache,models,logs}` and a workspace-local SQLite file.
  Analysis is fully offline; no model downloads, no network calls.
* **Operations:**
  * `status` — catalog size, MITRE snapshot size, engine version and method.
  * `analyze` — `{"investigation_id": "inv-..."}` (the investigation of the active context is used
    when omitted). Reads the investigation's findings, assets and relationships from
    `SharedServices` and never from arbitrary files.
* **Output document** (`veltrix-nexus-analysis`, saved as report kind `nexus_analysis`):
  * `engine` — engine name/version, method (e.g. "Deterministic baseline"), `advisory_only: true`,
    `claim_type: "hypothesis"`.
  * `summary` — finding, asset, node, edge, correlation counts, severity breakdown, counts by
    module, validation totals, method.
  * `graph` — nodes (kind `asset`/`finding`, label, severity, module, provenance, claim type) and
    edges (source, target, type, provenance).
  * `correlations` — groups of findings that share an asset (`asset_ref`, `asset_name`,
    `finding_ids`, modules, provenance with `claim_type: inferred` and the rule used).
  * `timeline` — every finding ordered by timestamp.
  * `recommendations` — per node, ranked advisory recommendations from NEXUS's recommender with
    score and reasons. They are hypotheses, not findings.
  * `validation` — NEXUS's project validation result; `limitations` — plain-language scope notes.
* **Shared-data writes by NEXUS:** it creates `correlates_with` relationships only between findings
  that the shared-asset rule supports (each with provenance, `claim_type: inferred`). It does **not**
  create findings, assets or evidence.
* **GUI:** `NEXUS` view has two tabs:
  * **Intelligence** — graph canvas, summary/correlations/timeline/recommendations/validation
    panel and **Run NEXUS analysis**. The latest saved analysis for the investigation is loaded on
    open.
  * **NEXUS Workspace** — the native NEXUS `MainWindow` embedded as a child widget (project
    manager, graph editor, MITRE ATT&CK views, catalog, reports — unchanged). Loaded when the tab
    is first opened.
* **Theme switching:** the native workspace applies `nexus.desktop.theme.apply_theme`; switching
  back to the Intelligence tab restores the VELTRIX theme.
* **Shutdown:** closing the window shuts down the embedded NEXUS widget and NEXUS's context before
  the workspace closes.

## Cross-module workflow

1. Run AURORA, NETFORGE, AD-Audit and/or PrivAudit inside one investigation — via the module views,
   the CLI or the API.
2. All results are ingested through `SharedServices.ingest_payload`: assets are normalised so the
   same host, domain or dataset referenced by different modules resolves to the same asset id.
3. Select **Visualize with NEXUS** (Dashboard toolbar, Investigations view, any module view, or
   `veltrix nexus <investigation>`). NEXUS reads the shared model, produces the advisory analysis
   and stores it as a report.
4. Generate the unified report (Reports view, `veltrix report`, or the API): JSON and Markdown
   contain every module's findings, assets, relationships, evidence integrity status and claim-type
   breakdown, and embed the latest NEXUS analysis summary.
