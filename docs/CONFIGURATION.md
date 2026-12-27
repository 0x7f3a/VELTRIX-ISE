# Configuration

## Workspace location

One directory holds all state. Resolution order:

1. `--home DIR` on the command line
2. `VELTRIX_HOME` environment variable
3. `$XDG_DATA_HOME/veltrix`
4. `~/.local/share/veltrix`

```
<home>/
  config.toml            configuration (created on first start)
  workspace.db           SQLite workspace (investigations, assets, findings, evidence, ...)
  logs/veltrix.log       rotating application log
  logs/audit.log         append-only JSON-lines audit log
  reports/               unified reports (JSON + Markdown)
  reports/native/        engine-native report artefacts
  engines/aurora/        AURORA isolated home and reports
  engines/netforge/      NETFORGE project database (NETFORGE_DB)
  engines/nexus/         NEXUS isolated config/data/cache/models/logs/SQLite
```

`workspace.db` schema version is recorded in `PRAGMA user_version`; the data model version is
reported as `schema_version` = `1.0` by `veltrix --version`-adjacent surfaces, `/health` and
reports.

## Environment variables

| Variable | Effect |
|---|---|
| `VELTRIX_HOME` | Default workspace directory (see above). |
| `VELTRIX_ENGINES_DIR` | Directory containing the five engine folders (`AURORA`, `NETFORGE`, `AD-Audit`, `Privesc-Audit`, `NEXUS`). Default: `<project>/engines`. |
| `QT_QPA_PLATFORM=offscreen` | Run the GUI without a display (CI, `veltrix gui --smoke`, the GUI test). |
| `NETFORGE_DB` | Overridden by the adapter while embedded so NETFORGE uses `<home>/engines/netforge/netforge.db`. |

## `config.toml`

Written with defaults on first start and editable from the Settings view. Parsed with `tomllib`;
types are strict and integers are range-checked (an invalid value raises `ConfigError` at startup).

```toml
[general]
operator = "operator"        # shown in Settings and audit entries (max 64 chars)
theme = "dark"               # only "dark" is supported

[security]
require_authorization = true # active operations need authorize:true (AURORA scan, NETFORGE tests)

[modules]                    # enable/disable modules without removing engines
aurora = true
netforge = true
adaudit = true
privesc = true
nexus = true

[aurora]
max_pages = 20               # 1..500, default for the AURORA scan form
max_active_requests = 60     # 0..5000, default for the AURORA scan form
allow_private = false        # default for allow_private in the scan form
home = ""                    # empty -> <home>/engines/aurora; absolute path overrides

[subprocess]
timeout_seconds = 120        # 5..3600, applies to privesc-auditor runs

[api]
host = "127.0.0.1"           # default bind address for `veltrix serve`
port = 8765                  # 1024..65535
```

## Permissions and read roots

`veltrix/core/permissions.py`:

* **Engine directory**: adapters may read engine-provided data (samples, bundled examples) without a
  grant. This is limited to the resolved `engines/` directory.
* **Workspace directory**: readable and writable by the application.
* **Operator-granted roots**: directories granted at runtime for external datasets or project
  files (Settings view → *Grant read root*, or the permission manager in code). AD-Audit `analyse`
  inputs and NETFORGE `analyze_file` paths must resolve inside a granted root, the workspace or the
  engine directory. `..` traversal is resolved before the check and rejected if it escapes.
* **Write locations**: reports and engine artefacts are written only under the workspace.

Grants are in effect for the running session and are recorded in the audit log.

## Operation parameters

Operation parameters are passed as JSON:

* CLI: `veltrix run MODULE OP --params '{"key": "value"}'`
* API: `POST /modules/{module}/run` with `{"operation": "...", "params": {...}, "investigation_id": "..."}`

See [MODULES.md](MODULES.md) for each module's parameters.

## Logging

* Application log: `<home>/logs/veltrix.log` (rotating, 2 MB × 3). The GUI terminal shows
  `veltrix.*` records with timestamp, level, source and message.
* Audit log: `<home>/logs/audit.log`, one JSON object per line
  (`timestamp`, `action`, `actor`, `details`). Actions include `app.start`, `app.stop`,
  `module.start`, `module.run`, `module.stop`, `aurora.scan.start`, `nexus.analyse`,
  `report.generate`, `permission.grant`, `config.save`.
* Verbose console logging: `veltrix -v ...`.
