# Integration inventory

Reconnaissance of the five upstream repositories as they were inspected before integration.
Nothing under `engines/` was modified. All five are MIT-licensed and stay in their own repositories.

| | AURORA | NETFORGE | AD-Audit | Privesc-Audit | NEXUS |
|---|---|---|---|---|---|
| Repository | `0x7f3a/AURORA` | `0x7f3a/NETFORGE` | `0x7f3a/AD-Audit` | `0x7f3a/Privesc-Audit` | `0x7f3a/NEXUS` |
| Language | Python ≥3.11 | Python ≥3.10 | Python ≥3.9 | C11 (single-file binary + tests) | Python ≥3.10 |
| Classification | **CLI / library** | **GUI (PySide6) + core library** | **CLI / library** | **CLI (compiled binary)** | **GUI (PySide6) + core library** |
| Package | `aurora` (`src/` layout), dist `aurora-framework` | `netforge`, dist `netforge` | `adaudit`, dist `ad-audit` | `privesc-auditor` binary | `nexus`, dist `nexus-attack-path` |
| Entry points | `aurora = aurora.cli.main:entrypoint`, `python -m aurora`, `run.py` | `netforge = netforge.ui.app:run` | `adaudit` / `ad-audit` = `adaudit.cli:main`, `main.py` | `./privesc-auditor --json [--check ID]` | `nexus = nexus.desktop.launcher:main` |
| Dependencies | httpx, rich, beautifulsoup4 | PySide6 | none core; `ldap3` extra | libc only (C11, Makefile `-O2 -D_FORTIFY_SOURCE=2 -fstack-protector-strong`) | PySide6, networkx, numpy, pydantic; optional `ml`/`semantic` extras |
| Existing functionality | Evidence-driven web application assessment: scope policy, crawler, checks, HTML/JSON/console reports | Network design, trust zones, reachability, attack simulation, Red/Blue findings, posture grades, reports | Read-only BloodHound/SharpHound/AD-Audit dataset ingestion, privilege-path analysis, findings, JSON/text reports | 113 read-only host privilege-escalation checks, JSON/text output, severity exit codes | Attack-path project modelling, graph, MITRE ATT&CK mapping (offline snapshot of 706 techniques), 21-tool catalog, explainable recommendations, desktop workspace |
| Reusable components | `run_scan`, `create_client`, `ScopePolicy`/`ScopeRule`, `write_reports` | `analyze_project` (deterministic core), `samples`, `models.Project`, `reporting`, full `MainWindow` | `load_dataset`, `analyse`, `json_report.build`, `text.render` | the binary itself (JSON contract) | `load_catalog`, `nexus.core.analysis.analyze_project`, `build_report_payload`, `MitreClient(allow_network=False)`, `Project` models, full `MainWindow` |
| Integration chosen | Adapter calls the library in-process; its own CLI stays intact; adapter wraps scanning in GUI form | Embedded native `MainWindow` as a child widget + adapter calls the core `analyze_project` on the open project/samples | Adapter calls library in-process; GUI form | Adapter launches the binary through the safe subprocess runner; GUI check selector | Shared intelligence adapter builds a NEXUS `Project` from shared findings/assets/relationships and runs DONE offline; native `MainWindow` embedded on a second tab |
| Compatibility notes / constraints | Requires explicit `authorize` for active scans and explicit `allow_private` for loopback/private targets; its pin `httpx<0.29` is not enforced here because the shared venv resolved httpx 0.29.0 and AURORA's tests and the scan integration passed with it. Reports are written into the VELTRIX workspace via `aurora_home`. | `MainWindow` is constructed as a top-level window; the adapter converts it to an embedded child without editing it. Uses PySide6 like VELTRIX, so no extra GUI stack is needed. A shared disk DB would conflict between standalone and embedded use; the adapter redirects `NETFORGE_DB`. | Dataset paths must be restricted; reads are limited to granted roots, the workspace and the engine directory (bundled `examples/corp-example` works out of the box). No live LDAP collection in this integration. | Binary must exist and is Linux-only; exit codes 2/3 mean "findings" not errors. Must run with clean environment and no shell (handled by `run_safe`). | `Paths` needs seven directory/file fields and an SQLite file; `Settings(allow_network=False)` keeps analysis offline. Optional ML/semantic extras are not installed; deterministic baseline method is used. `MainWindow` is top-level and is reparented by the adapter, not modified. |

## Engines verified inside VELTRIX-ISE

| Module | Verified behaviour (integration tests + CLI) |
|---|---|
| `aurora` | real scan of a local HTTP lab server: 12 findings, evidence digests valid; authorisation/private-target refusals checked |
| `netforge` | bundled samples analyse with the core engine (branch-flat 18 findings, enterprise-dmz 13, hardened-campus 4); the embedded native window loads its project and imports 21 live findings through the GUI bridge; invalid project files are rejected |
| `adaudit` | bundled `examples/corp-example`: 17 objects, 40 relationships, 11 findings; paths outside granted roots are refused |
| `privesc` | `privesc-auditor 2.1.0` scans selected checks (`--check system` returns 0 findings; `filesystem/sudo/cron` return real findings); exit codes 2/3 handled |
| `nexus` | `status`: 21 catalog tools, 706 ATT&CK techniques, offline; analysis over combined findings from multiple modules: graph, correlations from shared assets, timeline, advisory recommendations, validation; no findings created |

## Upstream regression checks (engines untouched)

Run from each engine directory with the VELTRIX venv; all passed:

| Engine | Command | Result |
|---|---|---|
| AD-Audit | `python -m pytest` | 99 passed |
| NETFORGE | `python -m unittest discover -s tests` | 56 tests OK |
| AURORA | `python -m pytest` | 251 passed |
| NEXUS | `python -m pytest` (offscreen) | passed (2 skipped) |
| Privesc-Audit | `python3 tests/check-docs.py` | 113 check ids match `docs/checks.md` |

The Privesc-Audit full sanitizer/ASan test suite (`tests/run.sh`) was not run here; the binary
itself is exercised by the VELTRIX adapter tests and CLI runs.
