"""Core: configuration, workspace, event bus, permissions, safe subprocess."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

import pytest

from veltrix.core.config import VeltrixConfig, load_config, save_config
from veltrix.core.errors import ConfigError, PermissionDenied, SubprocessError
from veltrix.core.events import EventBus
from veltrix.core.logging_setup import AuditLogger, redact
from veltrix.core.permissions import PermissionManager
from veltrix.core.schemas import Asset, Provenance, Relationship, utc_now
from veltrix.core.subprocess_safe import run_safe


def test_config_round_trip_and_defaults(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    config = load_config(home)  # writes the default file on first use
    assert (home / "config.toml").exists()
    assert config.operator == "operator"
    assert set(config.modules) == {"aurora", "netforge", "adaudit", "privesc", "nexus"}

    config.operator = "analyst"
    config.modules["privesc"] = False
    config.aurora_max_pages = 12
    save_config(config, home)
    reloaded = load_config(home)
    assert reloaded.operator == "analyst"
    assert reloaded.modules["privesc"] is False
    assert reloaded.aurora_max_pages == 12


def test_config_rejects_invalid_values(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    load_config(home)
    path = home / "config.toml"
    path.write_text("[aurora]\nmax_pages = 0\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(home)
    path.write_text("this is not toml = = =", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(home)
    path.write_text("[modules]\naurora = \"yes\"\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(home)


def test_workspace_persists_and_links_entities(app) -> None:
    investigation = app.create_investigation("Persistence test")
    provenance = Provenance(module="netforge", method="unit")
    asset = app.services.assets.ingest(
        [Asset(id="ast-test", module="netforge", type="device", name="FW", provenance=provenance)],
        investigation.id,
    )[0]
    relationship = app.services.relationships.ingest(
        [
            Relationship(
                id="rel-test",
                module="netforge",
                type="link",
                source_ref=asset.id,
                target_ref="ast-other",
                label="link",
                provenance=provenance,
            )
        ],
        investigation.id,
    )[0]
    assert app.services.assets.list(investigation.id)[0].id == "ast-test"
    assert app.services.relationships.list(investigation.id)[0].id == relationship.id
    assert app.workspace.schema_version() == "1.0"
    assert app.workspace.get_investigation(investigation.id).name == "Persistence test"


def test_event_bus_delivers_filters_and_survives_bad_subscribers() -> None:
    bus = EventBus(history=10)
    received: list[str] = []
    bus.subscribe("module.", lambda event: received.append(event.type))
    bus.subscribe("module.", lambda event: (_ for _ in ()).throw(RuntimeError("boom")))
    bus.emit("module.state", "x", module="aurora")
    bus.emit("other", "y")
    assert received == ["module.state"]
    assert [event.type for event in bus.recent(5)] == ["module.state", "other"]
    assert len(bus.recent(5, types=["other"])) == 1


def test_permissions_enforce_boundaries_and_audit(tmp_path: Path) -> None:
    home = tmp_path / "ws"
    home.mkdir()
    config = VeltrixConfig().validate()
    audit = AuditLogger(home)
    manager = PermissionManager(config, home, audit)

    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    with pytest.raises(PermissionDenied):
        manager.check_read_path(outside)
    manager.grant_read_root(outside)
    assert manager.check_read_path(outside) == outside.resolve()

    with pytest.raises(PermissionDenied):
        manager.check_write_path(outside)
    assert manager.check_write_path(home / "reports" / "x.json") == (home / "reports" / "x.json").resolve()

    with pytest.raises(PermissionDenied):
        manager.require_authorization(authorized=False, target="https://lab.test/", module="aurora")
    manager.require_authorization(authorized=True, target="https://lab.test/", module="aurora")

    with pytest.raises(PermissionDenied):
        manager.check_operation("aurora", "scan", ["version"])


def test_permission_manager_rejects_undeclared_and_disabled_operations(tmp_path: Path) -> None:
    home = tmp_path / "ws"
    home.mkdir()
    audit = AuditLogger(home)
    config = VeltrixConfig().validate()
    manager = PermissionManager(config, home, audit)
    manager.check_operation("aurora", "scan", ["version", "scan"])
    with pytest.raises(PermissionDenied):
        manager.check_operation("aurora", "shell", ["version", "scan"])
    config.modules["aurora"] = False
    manager.update_config(config)
    with pytest.raises(PermissionDenied):
        manager.check_operation("aurora", "scan", ["version", "scan"])
    entries = audit.entries()
    assert any(entry["action"] == "permission.operation" and entry["allowed"] is False for entry in entries)


def test_redaction_masks_credentials() -> None:
    text = "GET /?token=abc123&user=bob password: hunter2 Authorization: Bearer xyz"
    masked = redact(text)
    assert "abc123" not in masked
    assert "hunter2" not in masked
    assert "Bearer xyz" not in masked
    assert "<redacted>" in masked


def test_safe_subprocess_basic_output_and_nonzero() -> None:
    python = str(Path(sys.executable).resolve())
    result = run_safe([python, "-c", "print('hello')"], timeout=15)
    assert result.returncode == 0
    assert "hello" in result.stdout
    failed = run_safe([python, "-c", "import sys; sys.stderr.write('bad'); sys.exit(3)"], timeout=15)
    assert failed.returncode == 3
    assert "bad" in failed.stderr


def test_safe_subprocess_enforces_timeout_and_input_checks(tmp_path: Path) -> None:
    python = str(Path(sys.executable).resolve())
    timed = run_safe([python, "-c", "import time; time.sleep(10)"], timeout=0.4)
    assert timed.timed_out is True
    assert timed.returncode != 0

    with pytest.raises(SubprocessError):
        run_safe(["echo", "relative"], timeout=5)
    with pytest.raises(SubprocessError):
        run_safe([], timeout=5)
    script = tmp_path / "notexec.sh"
    script.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
    os.chmod(script, stat.S_IRUSR | stat.S_IWUSR)
    with pytest.raises(SubprocessError):
        run_safe([str(script)], timeout=5)
    with pytest.raises(SubprocessError):
        run_safe([python, "-c", "pass"], timeout=5, env={"LD_PRELOAD": "/tmp/x.so"})
    with pytest.raises(SubprocessError):
        run_safe([python, "-c", "pass"], timeout=0)
