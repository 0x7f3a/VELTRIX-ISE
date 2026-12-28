"""Locate the five upstream engines without modifying them.

The engines are kept as independent upstream projects under ``engines/`` in
this repository. VELTRIX-ISE never edits them. Each adapter adds the engine's
import root to ``sys.path`` when it starts and imports the engine's public
library functions.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from veltrix.core.errors import ModuleError

__all__ = [
    "ENGINE_LAYOUT",
    "engines_root",
    "engine_dir",
    "engine_import_root",
    "ensure_engine_path",
]

#: Repository directory name -> (import sub-directory, upstream repository URL).
ENGINE_LAYOUT: dict[str, tuple[str, str]] = {
    "AURORA": ("src", "https://github.com/0x7f3a/AURORA"),
    "NETFORGE": ("", "https://github.com/0x7f3a/NETFORGE"),
    "AD-Audit": ("", "https://github.com/0x7f3a/AD-Audit"),
    "Privesc-Audit": ("", "https://github.com/0x7f3a/Privesc-Audit"),
    "NEXUS": ("", "https://github.com/0x7f3a/NEXUS"),
}


def engines_root() -> Path:
    """Directory that contains the five engine checkouts.

    Resolution order: ``VELTRIX_ENGINES_DIR`` environment variable, then the
    ``engines/`` directory next to the ``veltrix`` package in this repository.
    """

    override = os.environ.get("VELTRIX_ENGINES_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return (Path(__file__).resolve().parents[2] / "engines").resolve()


def engine_dir(repo: str) -> Path:
    """Path of an engine checkout (repository directory name)."""

    if repo not in ENGINE_LAYOUT:
        raise ModuleError(f"unknown engine repository {repo!r}")
    return engines_root() / repo


def engine_import_root(repo: str) -> Path:
    """Directory that must be on ``sys.path`` to import the engine package."""

    sub, _url = ENGINE_LAYOUT[repo]
    base = engine_dir(repo)
    return base / sub if sub else base


def ensure_engine_path(repo: str) -> Path:
    """Add the engine import root to ``sys.path`` (once) and return it."""

    root = engine_import_root(repo)
    if not root.is_dir():
        raise ModuleError(
            f"engine {repo} is not present at {root}. Clone {ENGINE_LAYOUT[repo][1]} "
            f"into engines/{repo} or set VELTRIX_ENGINES_DIR."
        )
    text = str(root)
    if text not in sys.path:
        # Append rather than prepend: the engines' package names are unique,
        # and appending keeps VELTRIX's own modules first.
        sys.path.append(text)
    return root
