# Development

## Repository layout

```
veltrix/
  __init__.py            version, app name, SCHEMA_VERSION
  app.py                 VeltrixApp controller (GUI, CLI, API share it)
  cli.py                 `veltrix` command and subcommands
  core/
    module_api.py        ModuleAdapter, OperationSpec, ModulePayload/Result, ModuleContext
    module_manager.py    discovery (veltrix.modules), states, start/run/stop
    schemas.py           Pydantic models, ClaimType, Severity, Provenance, text cleaning
    workspace.py         SQLite store, migrations, evidence verification
    services.py          Investigation/Asset/Evidence/Findings/Relationship/Report managers
    permissions.py       read roots, authorization flags, path checks
    subprocess_safe.py   argv-only subprocess runner with clean environment and timeout
    engines.py           engine locations, path validation, sys.path wiring
    events.py            in-process event bus
    config.py            TOML load/save/validate
    logging_setup.py     rotating app log + JSONL audit log
    api.py               FastAPI gateway factory
  modules/               adapters: aurora.py netforge.py adaudit.py privesc.py nexus.py
  gui/
    theme.py             palette + application stylesheet
    widgets.py           TerminalPanel, Inspector, GraphCanvas, small shared widgets
    workers.py           FunctionWorker(QThread)
    main_window.py       sidebar, top bar, stacked views, terminal, inspector, shortcuts
    app.py               QApplication bootstrap, run_gui(smoke=...)
    views/               dashboard, aurora, netforge, adaudit, privesc, nexus,
                         investigations, reports, settings, base
engines/                 five upstream repositories cloned here separately (git-ignored; never edited here)
tests/                   pytest suite
docs/                    documentation, screenshots, this file's neighbours
```

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"        # installs pytest too
```

System Qt libraries are needed for the GUI test (see [INSTALLATION.md](INSTALLATION.md)).

## Running the app from source

```bash
.venv/bin/veltrix --home /tmp/vx-dev            # desktop workspace
.venv/bin/veltrix --home /tmp/vx-dev modules    # availability check
QT_QPA_PLATFORM=offscreen .venv/bin/veltrix --home /tmp/vx-dev gui --smoke
```

## Tests

```bash
# everything (GUI test needs Qt; it skips itself when PySide6/Qt cannot load)
.venv/bin/python -m pytest -p no:warnings

# non-GUI subset
.venv/bin/python -m pytest -p no:warnings -m "not gui"

# GUI startup test only
.venv/bin/python -m pytest -p no:warnings -m gui

# single file
.venv/bin/python -m pytest -p no:warnings tests/test_nexus_adapter.py
```

On a headless machine set `QT_QPA_PLATFORM=offscreen`. If the sandbox has staged Qt libraries in a
non-standard location, add them to `LD_LIBRARY_PATH` (and a fontconfig file for readable
screenshots); a normal Linux desktop needs nothing extra.

| File | Covers |
|---|---|
| `tests/conftest.py` | fixtures: `app` (temp workspace), `lab_server` (local HTTP lab), `qt_app`, `wait_for` |
| `tests/test_schemas.py` | data model validation, claim types, evidence hashing, sanitising, IDs |
| `tests/test_core.py` | config load/validate/save, workspace persistence, permissions, safe subprocess, engine path checks, event bus, audit log |
| `tests/test_modules.py` | discovery, kinds, states, all five modules available and startable, unknown module/operation errors, module disable switches |
| `tests/test_aurora_adapter.py` | real scan of the local lab (findings, evidence valid), missing authorisation refused, private target refused without `allow_private`, scope_add, `version` |
| `tests/test_adaudit_adapter.py` | bundled `corp-example` analysis, counts and provenance, read-root refusal, shared-data ingestion |
| `tests/test_privesc_adapter.py` | `list_checks`, `--check system` clean run, real check subset, binary exit-code handling |
| `tests/test_netforge_adapter.py` | samples, project document round-trip, file analysis with permission and schema validation, read-root refusal |
| `tests/test_nexus_adapter.py` | `status`, refusal with no findings, multi-module analysis: graph/provenance, shared-asset correlations, timeline, advisory recommendations not stored as findings, saved report |
| `tests/test_api.py` | health, modules, create investigation, run operation, findings/assets/evidence verify, NEXUS endpoint, report endpoint, error codes |
| `tests/test_end_to_end.py` | one investigation through all four scanners + NEXUS + report, audit trail, clean shutdown, data persists after reopening the workspace |
| `tests/test_gui_startup.py` (`gui` marker) | offscreen window startup, nine navigation views, inspector toggle and content, module run through controller, NEXUS analysis via the view, embedded NETFORGE and NEXUS windows really embedded, report generation, settings, clean close |

Tests use only real engines: the AURORA test starts a local HTTP server in-process; NETFORGE and
AD-Audit tests use bundled engine samples/examples; PrivAudit runs the real binary on read-only
checks; NEXUS runs offline. Test workspaces are temporary directories, so `~/.local/share/veltrix`
is not touched.

## Engine regression checks

The engines are not modified, but if you need to confirm they remain intact, run their own suites
from their directories with the project venv:

```bash
(cd engines/AD-Audit      && ../../.venv/bin/python -m pytest -p no:warnings)         # 99 passed
(cd engines/NETFORGE      && ../../.venv/bin/python -m unittest discover -s tests)   # 56 OK
(cd engines/AURORA        && ../../.venv/bin/python -m pytest -p no:warnings)         # 251 passed
(cd engines/NEXUS         && QT_QPA_PLATFORM=offscreen ../../.venv/bin/python -m pytest -p no:warnings)
(cd engines/Privesc-Audit && python3 tests/check-docs.py)                             # 113 ids match
```

## Adding a module

1. Create `veltrix/modules/<name>.py` with a `ModuleAdapter` subclass:
   * set `name`, `title`, `kind`, `description`;
   * implement `operations()`, `probe()`, `start()`, `stop()` and `execute(operation, params, ctx)`;
   * import the engine lazily inside methods; never at module import time;
   * return normalised data in `ModulePayload` (assets, findings, evidence, relationships) and use
     `ctx.services.ingest_payload(...)` for persistence through `ModuleManager.run`;
   * validate parameters and use `run_safe` if a subprocess is needed.
2. Discovery is automatic (`veltrix.modules` package); no registry edit is needed. Add the name to
   `KNOWN_MODULES` in `core/config.py` only if it should get a config switch, and to `NAV_ENTRIES`
   plus a view class if it needs a GUI page.
3. Add a focused test file. If the engine lives under `engines/`, register its directory in
   `core/engines.py` (engine directory, `sys.path` entry, probe command).
4. Document the module in `docs/MODULES.md`.

Module checklist: probe before use, state transitions through `ModuleManager`, clean shutdown,
failure reason in plain language, no shell, no network unless the operator asked for it, and every
emitted item carries provenance (`engine`, `engine_version`, `method`, `claim_type`).

## Debugging

* `veltrix -v <command>` — verbose logging on stderr.
* `<home>/logs/veltrix.log` and `<home>/logs/audit.log` — full application and audit trail.
* The GUI terminal panel mirrors `veltrix.*` logs; the inspector shows the selected finding or the
  error of a failed action.
* A module that reports `unavailable` shows the reason from `probe()`; call
  `veltrix modules --json` for the structured form.
* For embedded engine GUI problems, the view shows the exception type and message and suggests the
  missing Qt libraries in the placeholder text.
