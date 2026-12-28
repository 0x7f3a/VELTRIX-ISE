# Installation

## Requirements

* Linux with a graphical session for the desktop workspace (X11 or Wayland via XWayland).
  The CLI, API and non-GUI tests run without a display.
* Python 3.11 or newer (tested on Python 3.12).
* The five engines present under `engines/` (or a directory named by `VELTRIX_ENGINES_DIR`):

  ```
  engines/AURORA/          (Python package under src/, module aurora)
  engines/NETFORGE/        (Python package netforge)
  engines/AD-Audit/        (Python package adaudit)
  engines/Privesc-Audit/   (compiled binary privesc-auditor in the repo root)
  engines/NEXUS/           (Python package nexus)
  ```

  They are separate repositories and are not part of VELTRIX-ISE's source tree (`engines/` is
  git-ignored). Clone them into `engines/` from the VELTRIX-ISE checkout:

  ```bash
  git clone https://github.com/0x7f3a/AURORA        engines/AURORA
  git clone https://github.com/0x7f3a/NETFORGE      engines/NETFORGE
  git clone https://github.com/0x7f3a/AD-Audit      engines/AD-Audit
  git clone https://github.com/0x7f3a/Privesc-Audit engines/Privesc-Audit
  git clone https://github.com/0x7f3a/NEXUS         engines/NEXUS
  ```

  Keep the engine directories exactly as their upstream repositories provide them. VELTRIX-ISE
  never modifies them.

* System libraries for Qt/PySide6 (Debian/Ubuntu names; equivalents exist on Fedora/Arch):

  ```bash
  sudo apt install python3-venv python3-pip \
       libgl1 libegl1 libxkbcommon-x11-0 libxcb-cursor0 libxkbcommon0 \
       fonts-dejavu-core
  ```

  On a minimal server these are the libraries behind errors such as
  `libGL.so.1: cannot open shared object file` or `Could not load the Qt platform plugin "xcb"`.

## Install

```bash
git clone https://github.com/0x7f3a/VELTRIX-ISE.git
cd VELTRIX-ISE

python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e .
```

`pip install -e .` installs VELTRIX-ISE in editable mode and pulls its Python dependencies:
PySide6, pydantic, networkx, fastapi, uvicorn, httpx, rich, beautifulsoup4. The Python engines use
the same packages plus `numpy` (required by NEXUS); if your venv lacks it, install it with
`.venv/bin/pip install numpy`.

The `veltrix` command is then available at `.venv/bin/veltrix`. Activate the environment
(`source .venv/bin/activate`) or call the path directly.

> The package is not published on PyPI. Install from the checkout.

## Engines in a different location

By default the engines are resolved as `<VELTRIX-ISE checkout>/engines`. Override with an
environment variable:

```bash
export VELTRIX_ENGINES_DIR=/opt/veltrix-engines
```

The directory must contain the five engine subdirectories with the same names. Engine path
validation rejects executables outside this directory.

## Privesc-Audit binary

`engines/Privesc-Audit/privesc-auditor` is the compiled C binary. If it is missing, build it with
the engine's own Makefile (this changes nothing inside VELTRIX-ISE):

```bash
make -C engines/Privesc-Audit
```

## First run

```bash
veltrix modules                 # shows the five modules, kind and availability
veltrix                         # opens the unified desktop workspace
```

On first start VELTRIX-ISE creates its workspace under `~/.local/share/veltrix` (or
`$VELTRIX_HOME`, or `--home DIR`):

```
~/.local/share/veltrix/
  config.toml          validated TOML configuration
  workspace.db         SQLite shared data model
  logs/veltrix.log     application log
  logs/audit.log       JSONL audit log
  reports/             generated unified reports (JSON, Markdown)
  reports/native/      engine-native reports (AURORA HTML/JSON, ...)
  engines/<name>/      per-engine isolated data (AURORA home, NETFORGE DB, NEXUS paths)
```

To try the workspace without touching real data, point it somewhere disposable:

```bash
veltrix --home /tmp/veltrix-demo
```

## Headless / CI use

For the CLI, API and tests no display is needed. For the GUI on a machine without a display:

```bash
QT_QPA_PLATFORM=offscreen veltrix gui --smoke
```

`--smoke` creates the full window, processes events once and exits with code 0 on success.

## Quick verification

```bash
veltrix --version
veltrix modules
veltrix new-investigation "Demo"
veltrix run netforge analyze_sample --params '{"sample_id":"branch-flat"}' --investigation "Demo"
veltrix nexus "Demo"
veltrix report "Demo"
veltrix serve            # optional: http://127.0.0.1:8765/health
```

## Testing an AURORA scan safely

AURORA needs an explicit authorisation flag and an explicitly allowed private target. Start a local
HTTP lab server and scan it:

```bash
python3 -m http.server 8000 --directory /tmp/lab &
veltrix run aurora scan \
  --params '{"target":"http://127.0.0.1:8000/","max_pages":2,"allow_private":true,"authorize":true}' \
  --create-investigation "AURORA lab"
```

Only scan systems you are authorised to test.

## Uninstall

Remove the package and the per-user data:

```bash
pip uninstall veltrix-ise          # inside the venv
rm -rf ~/.local/share/veltrix      # workspace, logs, reports
```

The `engines/` directories are the upstream repositories; remove them separately if you no longer
need them.
