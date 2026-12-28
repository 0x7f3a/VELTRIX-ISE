"""Safe subprocess execution.

The only subprocess VELTRIX-ISE starts today is the compiled Privesc-Audit
binary. This module makes the boundary explicit:

* no shell — argv is a list and ``shell=False`` is fixed,
* the executable must be an absolute path to an existing executable file,
* a minimal environment is passed (no inherited secrets),
* the process runs in its own session so a timeout can kill the whole group,
* a timeout is always applied and output is bounded,
* stdout/stderr are captured as text, never executed or imported.
"""

from __future__ import annotations

import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from veltrix.core.errors import SubprocessError

__all__ = ["SafeProcessResult", "run_safe"]

_BASE_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


@dataclass(frozen=True)
class SafeProcessResult:
    argv: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool
    truncated: bool


def _clean_env(extra: Mapping[str, str] | None) -> dict[str, str]:
    env: dict[str, str] = {
        "PATH": os.environ.get("PATH", _BASE_PATH) or _BASE_PATH,
        "LANG": os.environ.get("LANG", "C.UTF-8") or "C.UTF-8",
    }
    home = os.environ.get("HOME")
    if home:
        env["HOME"] = home
    if extra:
        for key, value in extra.items():
            if not isinstance(key, str) or not isinstance(value, str):
                raise SubprocessError("environment keys and values must be strings")
            if key in {"LD_PRELOAD", "LD_LIBRARY_PATH", "PYTHONPATH", "PYTHONSTARTUP"}:
                raise SubprocessError(f"environment override {key!r} is not allowed")
            env[key] = value
    return env


def run_safe(
    argv: Sequence[str],
    *,
    cwd: str | os.PathLike[str] | None = None,
    timeout: float = 60.0,
    env: Mapping[str, str] | None = None,
    max_output_bytes: int = 4_000_000,
) -> SafeProcessResult:
    """Run *argv* without a shell and return the bounded result."""

    if not argv or not all(isinstance(part, str) and part for part in argv):
        raise SubprocessError("argv must be a non-empty list of non-empty strings")
    if timeout <= 0:
        raise SubprocessError("timeout must be greater than zero")
    executable = Path(argv[0])
    if not executable.is_absolute():
        raise SubprocessError(f"executable must be an absolute path: {argv[0]!r}")
    if not executable.is_file():
        raise SubprocessError(f"executable not found: {executable}")
    if not os.access(executable, os.X_OK):
        raise SubprocessError(f"not executable: {executable}")
    if cwd is not None and not Path(cwd).is_dir():
        raise SubprocessError(f"working directory does not exist: {cwd}")

    cleaned_env = _clean_env(env)
    try:
        process = subprocess.Popen(  # noqa: S603 - argv list, shell=False, fixed binary
            list(argv),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(cwd) if cwd is not None else None,
            env=cleaned_env,
            shell=False,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
    except OSError as exc:
        raise SubprocessError(f"cannot start {executable.name}: {exc}") from exc

    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_group(process)
        try:
            stdout, stderr = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:  # pragma: no cover - stubborn child
            stdout, stderr = "", ""

    truncated = False
    if len(stdout.encode("utf-8", "ignore")) > max_output_bytes:
        stdout = stdout.encode("utf-8", "ignore")[:max_output_bytes].decode("utf-8", "ignore")
        truncated = True
    if len(stderr.encode("utf-8", "ignore")) > max_output_bytes:
        stderr = stderr.encode("utf-8", "ignore")[:max_output_bytes].decode("utf-8", "ignore")
        truncated = True

    return SafeProcessResult(
        argv=tuple(argv),
        returncode=int(process.returncode if process.returncode is not None else -1),
        stdout=stdout,
        stderr=stderr,
        timed_out=timed_out,
        truncated=truncated,
    )


def _kill_group(process: subprocess.Popen[str]) -> None:
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):  # pragma: no cover
        try:
            process.kill()
        except OSError:
            pass
