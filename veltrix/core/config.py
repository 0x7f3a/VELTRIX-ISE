"""Workspace location and TOML configuration.

The whole platform keeps its state under one directory, ``VELTRIX_HOME``
(default ``$XDG_DATA_HOME/veltrix`` or ``~/.local/share/veltrix``)::

    <home>/config.toml
    <home>/workspace.db          SQLite store for the shared data model
    <home>/logs/veltrix.log      application log
    <home>/logs/audit.log        JSON-lines audit log
    <home>/reports/              generated unified reports
    <home>/reports/native/       native reports written by engine adapters
    <home>/evidence/             evidence artefacts (when written to disk)
    <home>/engines/<name>/       per-engine isolated data (AURORA home, DBs)

The configuration file is TOML. Reads use :mod:`tomllib`; the default file is
written by this module with a small, deterministic serialiser. Unknown values
are validated and bounded so that a typo cannot silently change a security
boundary.
"""

from __future__ import annotations

import os
import stat
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from veltrix.core.errors import ConfigError

__all__ = [
    "CONFIG_FILENAME",
    "DEFAULT_API_HOST",
    "DEFAULT_API_PORT",
    "KNOWN_MODULES",
    "VeltrixConfig",
    "home_dir",
    "ensure_home",
    "config_path",
    "load_config",
    "save_config",
    "render_toml",
]

CONFIG_FILENAME = "config.toml"
DEFAULT_API_HOST = "127.0.0.1"
DEFAULT_API_PORT = 8765

#: Module names in the order they are shown in the interface.
KNOWN_MODULES: tuple[str, ...] = (
    "aurora",
    "netforge",
    "adaudit",
    "privesc",
    "nexus",
)


@dataclass
class VeltrixConfig:
    """Validated application configuration."""

    operator: str = "operator"
    theme: str = "dark"
    require_authorization: bool = True
    #: Per-module enable switches, keyed by module name.
    modules: dict[str, bool] = field(
        default_factory=lambda: {name: True for name in KNOWN_MODULES}
    )
    #: Defaults for the AURORA scan form.
    aurora_max_pages: int = 20
    aurora_max_active_requests: int = 60
    aurora_allow_private: bool = False
    #: AURORA workspace (isolated inside VELTRIX when empty).
    aurora_home: str = ""
    #: Safe-subprocess timeout in seconds.
    subprocess_timeout_seconds: int = 120
    #: Local API gateway bind address.
    api_host: str = DEFAULT_API_HOST
    api_port: int = DEFAULT_API_PORT

    def validate(self) -> "VeltrixConfig":
        self.operator = (self.operator or "operator").strip()[:64] or "operator"
        if self.theme != "dark":
            self.theme = "dark"
        self.modules = {
            name: bool(self.modules.get(name, True)) for name in KNOWN_MODULES
        }
        self.aurora_max_pages = _clamp_int(self.aurora_max_pages, 1, 500, "aurora.max_pages")
        self.aurora_max_active_requests = _clamp_int(
            self.aurora_max_active_requests, 0, 5000, "aurora.max_active_requests"
        )
        self.subprocess_timeout_seconds = _clamp_int(
            self.subprocess_timeout_seconds, 5, 3600, "subprocess.timeout_seconds"
        )
        self.api_port = _clamp_int(self.api_port, 1024, 65535, "api.port")
        self.api_host = (self.api_host or DEFAULT_API_HOST).strip() or DEFAULT_API_HOST
        return self

    def to_dict(self) -> dict[str, Any]:
        return {
            "general": {"operator": self.operator, "theme": self.theme},
            "security": {"require_authorization": self.require_authorization},
            "modules": dict(self.modules),
            "aurora": {
                "max_pages": self.aurora_max_pages,
                "max_active_requests": self.aurora_max_active_requests,
                "allow_private": self.aurora_allow_private,
                "home": self.aurora_home,
            },
            "subprocess": {"timeout_seconds": self.subprocess_timeout_seconds},
            "api": {"host": self.api_host, "port": self.api_port},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "VeltrixConfig":
        general = _table(data, "general")
        security = _table(data, "security")
        modules = _table(data, "modules")
        aurora = _table(data, "aurora")
        subprocess_cfg = _table(data, "subprocess")
        api = _table(data, "api")
        cfg = cls(
            operator=_text(general.get("operator", "operator"), "general.operator"),
            theme=_text(general.get("theme", "dark"), "general.theme"),
            require_authorization=_flag(
                security.get("require_authorization", True), "security.require_authorization"
            ),
            modules={
                name: _flag(modules.get(name, True), f"modules.{name}") for name in KNOWN_MODULES
            },
            aurora_max_pages=_number(aurora.get("max_pages", 20), "aurora.max_pages"),
            aurora_max_active_requests=_number(
                aurora.get("max_active_requests", 60), "aurora.max_active_requests"
            ),
            aurora_allow_private=_flag(aurora.get("allow_private", False), "aurora.allow_private"),
            aurora_home=_text(aurora.get("home", ""), "aurora.home"),
            subprocess_timeout_seconds=_number(
                subprocess_cfg.get("timeout_seconds", 120), "subprocess.timeout_seconds"
            ),
            api_host=_text(api.get("host", DEFAULT_API_HOST), "api.host"),
            api_port=_number(api.get("port", DEFAULT_API_PORT), "api.port"),
        )
        return cfg.validate()


def _table(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise ConfigError(f"[{key}] must be a TOML table")
    return value


def _text(value: Any, key: str) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"{key} must be a string")
    return value


def _flag(value: Any, key: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{key} must be true or false")
    return value


def _number(value: Any, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{key} must be an integer")
    return value


def _clamp_int(value: Any, low: int, high: int, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{key} must be an integer")
    if value < low or value > high:
        raise ConfigError(f"{key} must be between {low} and {high} (got {value})")
    return value


def home_dir(override: str | os.PathLike[str] | None = None) -> Path:
    """Resolve the workspace home (``override`` > ``VELTRIX_HOME`` > XDG)."""

    if override is not None:
        text = os.fspath(override).strip()
        if not text:
            raise ConfigError("workspace path must not be empty")
        return Path(text).expanduser().resolve()
    env = os.environ.get("VELTRIX_HOME", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else Path.home() / ".local" / "share"
    return (base / "veltrix").resolve()


def ensure_home(override: str | os.PathLike[str] | None = None) -> Path:
    """Resolve the workspace home and create the standard directories."""

    home = home_dir(override)
    try:
        home.mkdir(parents=True, exist_ok=True)
        for name in ("logs", "reports", "reports/native", "evidence", "engines"):
            (home / name).mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            try:
                os.chmod(home, stat.S_IRWXU)
            except OSError:  # pragma: no cover - read-only mounts
                pass
    except OSError as exc:
        raise ConfigError(f"cannot prepare workspace {home}: {exc}") from exc
    return home


def config_path(home: Path) -> Path:
    return home / CONFIG_FILENAME


def load_config(home: Path) -> VeltrixConfig:
    """Read ``config.toml``, writing the default file on first use."""

    path = config_path(home)
    if not path.exists():
        cfg = VeltrixConfig().validate()
        save_config(cfg, home)
        return cfg
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from exc
    return VeltrixConfig.from_dict(data)


def save_config(config: VeltrixConfig, home: Path) -> Path:
    """Validate and write ``config.toml`` atomically."""

    config.validate()
    path = config_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".toml.tmp")
    tmp.write_text(render_toml(config), encoding="utf-8")
    tmp.replace(path)
    return path


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return f'"{text}"'


def render_toml(config: VeltrixConfig) -> str:
    """Deterministic TOML rendering of the configuration."""

    lines: list[str] = [
        "# VELTRIX-ISE configuration",
        "# Written automatically. Edit from Settings or by hand; unknown keys are ignored.",
        "",
        "[general]",
        f"operator = {_toml_value(config.operator)}",
        f"theme = {_toml_value(config.theme)}",
        "",
        "[security]",
        f"require_authorization = {_toml_value(config.require_authorization)}",
        "",
        "[modules]",
    ]
    for name in KNOWN_MODULES:
        lines.append(f"{name} = {_toml_value(config.modules.get(name, True))}")
    lines += [
        "",
        "[aurora]",
        f"max_pages = {config.aurora_max_pages}",
        f"max_active_requests = {config.aurora_max_active_requests}",
        f"allow_private = {_toml_value(config.aurora_allow_private)}",
        f"home = {_toml_value(config.aurora_home)}",
        "",
        "[subprocess]",
        f"timeout_seconds = {config.subprocess_timeout_seconds}",
        "",
        "[api]",
        f"host = {_toml_value(config.api_host)}",
        f"port = {config.api_port}",
        "",
    ]
    return "\n".join(lines)
