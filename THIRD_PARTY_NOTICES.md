# Third-party notices

VELTRIX-ISE integrates five independent upstream projects. They are cloned unmodified into
`engines/<name>/` (the directory is git-ignored and is not part of VELTRIX-ISE's repository), and
each retains its own licence file, copyright notice, documentation and build files. VELTRIX-ISE
does not relicense them.

## Engines

| Project | Repository | Licence | Copyright | Usage in VELTRIX-ISE |
|---|---|---|---|---|
| AURORA | https://github.com/0x7f3a/AURORA | MIT (`engines/AURORA/LICENSE`) | © 2026 0x7f3a | Python library calls (`aurora` package, `src/` layout); scope, client, scanner and reporting APIs |
| NETFORGE | https://github.com/0x7f3a/NETFORGE | MIT (`engines/NETFORGE/LICENSE`) | © 2026 NETFORGE contributors | Core library (`netforge.core`) and embedded native desktop `MainWindow` |
| AD-Audit | https://github.com/0x7f3a/AD-Audit | MIT (`engines/AD-Audit/LICENSE`) | © 2026 AD-Audit contributors | Python library calls (`adaudit`) for dataset loading, analysis and reporting |
| Privesc-Audit | https://github.com/0x7f3a/Privesc-Audit | MIT (`engines/Privesc-Audit/LICENSE`) | © 2026 0x7f3a | Compiled binary `privesc-auditor` executed as a read-only subprocess |
| NEXUS | https://github.com/0x7f3a/NEXUS | MIT (`engines/NEXUS/LICENSE`) | © 2026 0x7f3a | Library calls for offline analysis, catalog and MITRE snapshot; embedded native desktop `MainWindow` |

Each engine's own README and docs remain the authoritative description of that engine.

## Python dependencies

Installed from PyPI by `pip install -e .` (see `pyproject.toml`):

| Package | Licence (as published by the project) | Purpose |
|---|---|---|
| PySide6 (Qt for Python) | LGPL-3.0 / commercial Qt licence | Desktop interface; required by NETFORGE and NEXUS |
| pydantic | MIT | Shared data model validation |
| networkx | BSD-3-Clause | Graph construction/analysis in NEXUS |
| fastapi | MIT | Local API gateway |
| uvicorn | BSD-3-Clause | ASGI server for the local API |
| httpx | BSD-3-Clause | HTTP client used by AURORA |
| rich | MIT | Console formatting used by AURORA |
| beautifulsoup4 | MIT | HTML parsing used by AURORA |
| numpy | BSD-3-Clause | Required by NEXUS |
| pytest (dev extra) | MIT | Test runner |

Qt/PySide6 licensing is the distributor's responsibility when bundling binaries; VELTRIX-ISE uses
the standard pip wheels.

## System requirements

Qt runtime libraries (`libgl1`, `libegl1`, `libxkbcommon-x11-0`, `libxcb-cursor0` on Debian/Ubuntu)
and DejaVu fonts are supplied by the Linux distribution under their respective licences. The
`privesc-auditor` binary is built from the Privesc-Audit C source with the system C compiler.
