# VELTRIX-ISE

**Integrated Security Engineering Environment** — one Linux desktop workspace for five independent
security engines.

VELTRIX-ISE does not rewrite the engines. It puts adapters around their real APIs and binaries, keeps
the engines untouched under `engines/`, and adds the shared layer a multi-tool assessment needs:
one workspace, one investigation, one findings/evidence model, unified reports, a shared NEXUS
intelligence view, a local API and a CLI.

| Engine | Repository | Kind | Inside VELTRIX-ISE |
|---|---|---|---|
| **AURORA** | `0x7f3a/AURORA` | CLI / library | `AURORA` view — scope, scan form, findings table; runs `aurora.run_scan` |
| **NETFORGE** | `0x7f3a/NETFORGE` | GUI + core library | `NETFORGE` view — the native workstation embedded unchanged, plus a bridge that imports its findings into the investigation |
| **AD-Audit** | `0x7f3a/AD-Audit` | CLI / library | `AD-Audit` view — dataset path, analysis cards, findings; runs `load_dataset` + `analyse` |
| **PrivAudit** | `0x7f3a/Privesc-Audit` | CLI (C binary) | `PrivAudit` view — check selection, severity summary; runs `privesc-auditor --json` |
| **NEXUS** | `0x7f3a/NEXUS` | GUI + core library | `NEXUS` view — shared intelligence tab (graph, correlations, timeline, advisory recommendations) and the native NEXUS workspace embedded |

![VELTRIX-ISE investigations view with inspector](docs/screenshots/investigations.png)

## Quick start

```bash
# 1. System packages for Qt on Linux (Debian/Ubuntu names)
sudo apt install python3-venv libgl1 libegl1 libxkbcommon-x11-0 libxcb-cursor0 fonts-dejavu-core

# 2. Virtual environment and install (package is not on PyPI; install from the checkout)
python3 -m venv .venv
.venv/bin/pip install -e .

# 3. Clone the five engines, unchanged, into ./engines (they are separate repositories;
#    engines/ is git-ignored and never modified by VELTRIX-ISE)
git clone https://github.com/0x7f3a/AURORA        engines/AURORA
git clone https://github.com/0x7f3a/NETFORGE      engines/NETFORGE
git clone https://github.com/0x7f3a/AD-Audit      engines/AD-Audit
git clone https://github.com/0x7f3a/Privesc-Audit engines/Privesc-Audit
git clone https://github.com/0x7f3a/NEXUS         engines/NEXUS

# 4. Launch the unified workspace
veltrix
```

Full instructions, including how to point VELTRIX-ISE at engines stored somewhere else, are in
[docs/INSTALLATION.md](INSTALLATION.md); the short version is `VELTRIX_ENGINES_DIR=/path/to/engines`.

## The workspace

Nine persistent views in the left sidebar — **Dashboard, AURORA, NETFORGE, AD-Audit, PrivAudit,
NEXUS, Investigations, Reports, Settings** — plus a top bar with the active investigation
selector and workspace path, a bottom terminal/output panel, and a right-hand inspector that shows
the selected finding or row with its provenance and evidence.

| Dashboard | NEXUS intelligence |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![NEXUS intelligence](docs/screenshots/nexus.png) |
| **NETFORGE embedded** | **NEXUS native workspace embedded** |
| ![NETFORGE embedded](docs/screenshots/netforge.png) | ![NEXUS workspace](docs/screenshots/nexus-workspace.png) |

Keyboard shortcuts: `Ctrl+1` … `Ctrl+9` switch views, `Ctrl+I` inspector, `Ctrl+Shift+T` terminal,
`F5` refresh.

Theme: minimalist black / gold / neutral-grey. The two native engine GUIs (NETFORGE, NEXUS) keep
their own engine theme while their view is active; VELTRIX-ISE re-applies its own theme when you
leave them.

## What is real, and what it does

Every module operation calls the engine's real code. Nothing is simulated, stubbed or faked.

* **AURORA** crawls an authorised target, runs AURORA's checks and returns findings with the HTTP
  evidence AURORA collected. Active scans require `authorize: true`; loopback/private targets
  require `allow_private: true`.
* **NETFORGE** analyses the project open in the embedded native workstation (or a bundled sample)
  with the real NETFORGE core engine and stores Red/Blue findings.
* **AD-Audit** loads a BloodHound/SharpHound/AD-Audit export and stores its active-directory
  privilege-path findings. Only configured read roots (and the engine's own `examples/`) can be read.
* **PrivAudit** runs the compiled `privesc-auditor` binary in read-only mode with a clean
  environment and no shell; exit codes 2/3 mean "findings at that severity", not failure.
* **NEXUS** builds a NEXUS project from the investigation's findings, assets and relationships,
  runs NEXUS's DONE analysis offline, and returns graph, correlations, timeline, validation and
  advisory recommendations. NEXUS never invents findings or relationships; its recommendations are
  marked `hypothesis` and stored as an advisory report (`nexus_analysis`), not as findings.

See [docs/MODULES.md](docs/MODULES.md) for each adapter's operations and parameters.

## Command line

`veltrix` with no subcommand launches the GUI. Automation is available without a display:

```bash
veltrix --version
veltrix modules
veltrix new-investigation "March assessment"
veltrix run netforge analyze_sample --params '{"sample_id":"branch-flat"}' \
        --create-investigation "Demo" --json
veltrix run adaudit analyse --params '{"inputs":["engines/AD-Audit/examples/corp-example"]}' \
        --investigation "Demo"
veltrix run privesc scan --params '{"checks":["filesystem","sudo"]}' --investigation "Demo"
veltrix nexus "Demo"          # run NEXUS intelligence over the investigation
veltrix report "Demo"         # unified JSON + Markdown reports
veltrix serve                 # local API on http://127.0.0.1:8765
veltrix gui --smoke           # start the window, process events, exit (CI check)
```

`--home DIR` (or `VELTRIX_HOME`) selects the workspace directory; the default is
`~/.local/share/veltrix`.

## Shared data

Everything lives in `<workspace>/workspace.db` (SQLite) behind typed Pydantic models with a schema
version (`1.0`):

* **Investigations** — named containers with scope and description.
* **Assets** — normalised host, domain, service, user, dataset or web targets with module/engine provenance.
* **Findings** — id, source module, asset reference, title, description, severity, confidence,
  evidence references, timestamp, remediation, impact, native id and provenance.
* **Evidence** — the original artefact plus SHA-256 digest; `verify()` recomputes the digest and
  flags tampering.
* **Relationships** — typed edges between assets/findings with source, module and provenance.
* **Reports** — unified JSON/Markdown, native engine reports, and `nexus_analysis` documents.
* **Events** — an in-process event bus plus an append-only JSON-lines audit log
  (`<workspace>/logs/audit.log`).

Every finding, evidence item, relationship and NEXUS result records a **claim type**:
`observed` (a fact the engine saw), `inferred` (a conclusion derived by a rule or the engine) or
`hypothesis` (AI/NEXUS advisory output). Provenance also records engine, engine version, method and
timestamp. Text coming from engines or imported files is sanitised and rendered as text only.

## Architecture at a glance

```
veltrix/
  app.py                 VeltrixApp: one controller used by GUI, CLI and API
  cli.py                 `veltrix` command
  core/
    module_api.py        ModuleAdapter contract, ModulePayload/Result, OperationSpec
    module_manager.py    discovery, lifecycle (registered -> ready -> stopped), run
    schemas.py           shared Pydantic data model, claim types, evidence hashing
    workspace.py         SQLite store, schema migrations, evidence integrity
    services.py          investigations, assets, findings, evidence, relationships, reports
    permissions.py       permission checks + operator-granted read roots
    subprocess_safe.py   shell-free subprocess runner with clean environment
    engines.py           locates the five engines, path validation
    events.py            event bus
    config.py            TOML configuration
    logging_setup.py     application log + JSONL audit log
    api.py               FastAPI local gateway
  modules/               aurora.py netforge.py adaudit.py privesc.py nexus.py (adapters)
  gui/                   theme, widgets, workers, main_window, views/
engines/                 the five upstream repositories, unmodified
tests/                   54 pytest tests (unit, integration, API, GUI startup, end-to-end)
```

Adapters are the only code that touches engine internals. The core, GUI, CLI and API talk to
modules only through `ModuleAdapter` and the shared data model. Details and decision records are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tests

```bash
.venv/bin/python -m pytest -p no:warnings            # all 54 tests, GUI test runs offscreen
.venv/bin/python -m pytest -m "not gui"              # everything except the Qt window test
```

The GUI test needs a Qt runtime; on a headless machine set `QT_QPA_PLATFORM=offscreen`. The test
skips itself if Qt cannot be imported. Upstream test suites were also run untouched to confirm the
engines stay intact (results in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#engine-regression-checks)).

## Documentation

| Document | Content |
|---|---|
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Requirements, install, first run, headless notes |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, contracts, lifecycle, data flow, decisions |
| [docs/MODULES.md](docs/MODULES.md) | Integration of each engine: kind, operations, parameters, mapping, shutdown |
| [docs/INTEGRATION_INVENTORY.md](docs/INTEGRATION_INVENTORY.md) | Repository reconnaissance of the five engines |
| [docs/CONFIGURATION.md](docs/CONFIGURATION.md) | `config.toml`, environment variables, workspace layout, permissions |
| [docs/API.md](docs/API.md) | Local HTTP API with examples |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Repository layout, test strategy, adding a module, engine regression |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution rules, code style, upstream policy |
| [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | Engine licences and attribution |

## Licence and attribution

VELTRIX-ISE is MIT-licensed (see [LICENSE](LICENSE)). The five engines are independent upstream
projects, each MIT-licensed and each retaining its own licence, authors and documentation under
`engines/<name>/`; they are used unmodified. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

VELTRIX-ISE is for authorised security testing only. Active scanning and other intrusive operations
require explicit authorisation in the UI, CLI or API.
