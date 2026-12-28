# Contributing to VELTRIX-ISE

## Ground rules

1. **Do not modify the engines.** `engines/AURORA`, `engines/NETFORGE`, `engines/AD-Audit`,
   `engines/Privesc-Audit` and `engines/NEXUS` are independent upstream repositories. Keep their
   code, licences, attribution and standalone entry points intact. Fixes for an engine belong in
   that engine's repository. Integrate with adapters in `veltrix/modules/` instead.
2. **No mock functionality.** Do not replace a real engine call with sample data, a stub or a
   placeholder screen. If an integration is blocked, return a clear failure with the technical
   reason.
3. **Keep the shared model as the boundary.** Adapters emit `ModulePayload`; ingestion and storage
   go through `SharedServices`. GUI views and the core must not import engine packages directly.
4. **Provenance and claim types are mandatory.** Every finding, evidence item, relationship and
   NEXUS output states its engine, method and whether it is `observed`, `inferred` or `hypothesis`.
   Never present an advisory or inferred conclusion as an observed fact.
5. **Security by default.** No shell execution, no shell strings; use `run_safe`. Validate inputs
   and paths (`PermissionManager`). Treat engine output and imported files as untrusted text.
   Active or intrusive operations require explicit authorisation. Do not add stealth, persistence,
   credential theft, destructive actions or unauthorised access features.
6. **No new dependency without a reason.** The project uses PySide6, pydantic, networkx, fastapi,
   uvicorn, httpx, rich and beautifulsoup4 (plus numpy via NEXUS). Discuss before adding more.

## Workflow

* Branch from `main`; keep changes focused.
* Run the checks before opening a pull request:

  ```bash
  .venv/bin/python -m pytest -p no:warnings          # all tests (GUI test offscreen or on a desktop)
  .venv/bin/python -m pytest -p no:warnings -m "not gui"
  ```

  On a headless machine: `QT_QPA_PLATFORM=offscreen`.
* Add or update tests for behaviour changes. For adapter changes, assert on real engine output
  (counts, provenance, error messages), not on mocked engines.
* Update the relevant document under `docs/` when you change configuration keys, API routes,
  module operations or architecture.
* Do not commit workspace data (`config.toml`, `workspace.db`, logs, reports) or the virtualenv;
  `.gitignore` covers them.

## Code style

* Python 3.11+, from `__future__ import annotations`, full type hints on public functions.
* Modules, classes and public functions have short docstrings that explain contract and intent.
* Follow the existing structure: `veltrix/core` has no Qt imports; `veltrix/gui` imports core and
  views, not adapters; adapters may import their own engine only.
* Keep GUI work off the UI thread via `FunctionWorker`/`MainWindow.run_async`; show errors in the
  terminal, inspector and status bar, not in blocking message boxes.
* Keep user-facing text in English, plain and specific. Error messages state what failed and why.
* Style: black-compatible formatting (4 spaces, ~100 column lines), sorted imports grouped as
  standard library / third party / first party.

## Reporting bugs and proposing features

Include: what you ran (CLI command, GUI steps or API call), what you expected, what happened, the
relevant lines from `<home>/logs/veltrix.log` (and `audit.log` when relevant), the engine versions
from `veltrix modules`, and your Python/Qt/Linux versions. For engine-specific bugs, report them to
the upstream repository.

## Licence

By contributing you agree that your contributions are licensed under the MIT licence (see
`LICENSE`). Engine code remains under its own upstream licence and authors.
