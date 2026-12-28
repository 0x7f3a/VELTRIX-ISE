"""Module discovery, classification and lifecycle."""

from __future__ import annotations

from veltrix.core.errors import ModuleError
from veltrix.core.config import VeltrixConfig
from veltrix.core.module_api import ModuleKind, ModuleState


def test_discovers_all_five_engines_with_classification(app) -> None:
    infos = {info.name: info for info in app.module_infos()}
    assert set(infos) == {"aurora", "netforge", "adaudit", "privesc", "nexus"}
    assert infos["aurora"].kind == ModuleKind.CLI
    assert infos["adaudit"].kind == ModuleKind.CLI
    assert infos["privesc"].kind == ModuleKind.CLI
    assert infos["netforge"].kind == ModuleKind.HYBRID
    assert infos["nexus"].kind == ModuleKind.HYBRID
    for info in infos.values():
        assert info.operations, f"{info.name} declares no operations"
        assert info.entry_point
        assert info.engine_repo


def test_probe_reports_availability_and_version(app) -> None:
    for name in ("aurora", "netforge", "adaudit", "privesc", "nexus"):
        probe = app.modules.refresh_probe(name)
        assert probe.available, f"{name} unavailable: {probe.reason}"
        assert probe.version, f"{name} has no version"
        assert probe.entry_point


def test_start_and_stop_lifecycle_emits_events(app) -> None:
    events = []
    app.bus.subscribe("module.state", lambda event: events.append(event.data))
    info = app.modules.start("netforge")
    assert info.state == ModuleState.READY.value
    assert app.modules.is_started("netforge")
    # Idempotent second start
    app.modules.start("netforge")
    assert app.modules.state("netforge") == ModuleState.READY.value
    app.modules.stop("netforge")
    assert not app.modules.is_started("netforge")
    assert app.modules.state("netforge") == ModuleState.STOPPED.value
    states = [item["state"] for item in events if item.get("module") == "netforge"]
    assert "ready" in states and "stopped" in states


def test_start_all_and_shutdown_all(app) -> None:
    errors = app.modules.start_all()
    assert errors == {}
    assert all(app.modules.is_started(name) for name in app.modules.names())
    app.modules.shutdown_all()
    assert not any(app.modules.is_started(name) for name in app.modules.names())
    # Shutdown is safe to call twice (application close calls it again).
    app.modules.shutdown_all()


def test_disabled_module_is_refused(app) -> None:
    config = VeltrixConfig.from_dict(
        {"modules": {"aurora": False, "netforge": True, "adaudit": True, "privesc": True, "nexus": True}}
    )
    app.save_config(config)
    try:
        app.modules.start("aurora")
        raise AssertionError("disabled module started")
    except ModuleError as exc:
        assert "disabled" in str(exc)
    result = app.run_module("aurora", "version")
    assert result.ok is False
    assert "disabled" in result.error


def test_unknown_module_and_operation_fail_gracefully(app) -> None:
    assert app.modules.run("does-not-exist", "scan").ok is False
    assert "unknown module" in app.modules.run("does-not-exist", "scan").error
    result = app.run_module("aurora", "drop-tables")
    assert result.ok is False
    assert "not declared" in result.error or "unknown operation" in result.error


def test_adapter_failure_is_reported_not_raised(app) -> None:
    result = app.run_module("privesc", "scan", {"checks": ["not-a-category"]})
    assert result.ok is False
    assert "unknown check category" in result.error
    # The module stays usable after a failed operation.
    assert app.modules.state("privesc") == ModuleState.READY.value
