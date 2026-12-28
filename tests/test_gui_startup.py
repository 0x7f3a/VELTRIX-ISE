"""GUI startup tests (Qt offscreen): navigation, inspector, NEXUS, embedded engines."""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import wait_for

pytestmark = pytest.mark.gui


def test_window_starts_navigates_and_shuts_down(qt_app, tmp_path: Path) -> None:
    try:
        from veltrix.gui import theme
        from veltrix.gui.main_window import MainWindow, NAV_ENTRIES
    except Exception as exc:  # noqa: BLE001 - Qt runtime missing libraries
        pytest.skip(f"Qt runtime unavailable: {exc}")

    from veltrix.app import VeltrixApp

    app = VeltrixApp(tmp_path / "gui-workspace")
    theme.apply_theme(qt_app)
    window = MainWindow(app)
    window.show()
    qt_app.processEvents()
    try:
        assert len(NAV_ENTRIES) == 9
        assert window.sidebar.list.count() == 9
        labels = [
            window.sidebar.list.item(row).text() for row in range(window.sidebar.list.count())
        ]
        assert labels == [
            "Dashboard",
            "AURORA",
            "NETFORGE",
            "AD-Audit",
            "PrivAudit",
            "NEXUS",
            "Investigations",
            "Reports",
            "Settings",
        ]
        for key, _label in NAV_ENTRIES:
            window.navigate(key)
            qt_app.processEvents()
            assert window._current_key == key
            assert window.stack.currentWidget() is window._views[key]

        # Inspector is visible by default and toggles.
        assert window.inspector.isVisible()
        window._toggle_inspector()
        assert not window.inspector.isVisible()
        window._toggle_inspector()
        assert window.inspector.isVisible()

        # Active investigation and module states exist.
        investigation_id = window.active_investigation_id()
        assert investigation_id.startswith("inv-")
        assert window.app.modules.is_started("netforge")
        assert window.app.modules.is_started("nexus")

        # Run a real module through the controller and check the views update.
        result = app.run_module(
            "netforge",
            "analyze_sample",
            {"sample_id": "hardened-campus"},
            investigation_id=investigation_id,
        )
        assert result.ok
        window.navigate("investigations")
        qt_app.processEvents()
        investigations = window._views["investigations"]
        assert len(investigations.findings) == 4
        window.inspect_finding(investigations.findings[0])
        qt_app.processEvents()
        inspector_text = window.inspector.body.toPlainText()
        assert investigations.findings[0].title[:20] in inspector_text
        assert "inferred" in inspector_text

        # NEXUS analysis through the view (background worker + event loop).
        window.navigate("nexus")
        nexus_view = window._views["nexus"]
        assert nexus_view.run_button.isEnabled()
        nexus_view.run_analysis()
        assert wait_for(qt_app, lambda: nexus_view._document is not None, 90)
        document = nexus_view._document
        assert document["summary"]["nodes"] > 0
        assert "NEXUS" in nexus_view.summary_view.toPlainText()
        assert nexus_view.canvas.scene().items(), "graph canvas should draw items"

        # Embedded native NETFORGE window is real (not a placeholder).
        window.navigate("netforge")
        qt_app.processEvents()
        netforge_view = window._views["netforge"]
        assert netforge_view._embedded is not None, netforge_view.placeholder.text()
        assert netforge_view._embedded.project is not None
        # It is embedded in the workspace, not a separate top-level window.
        assert netforge_view._embedded.isWindow() is False
        assert netforge_view.holder.isAncestorOf(netforge_view._embedded)
        netforge_view._import_current()
        assert wait_for(qt_app, lambda: netforge_view.import_button.isEnabled(), 90)
        imported = app.services.findings.list(investigation_id, module="netforge")
        # Findings of the live embedded NETFORGE project entered the shared data model.
        assert len(imported) >= 18

        # Embedded native NEXUS workspace opens on its tab.
        window.navigate("nexus")
        nexus_view.tabs.setCurrentIndex(1)
        qt_app.processEvents()
        assert nexus_view._native is not None, nexus_view.native_placeholder.text()
        assert nexus_view._native.isWindow() is False
        assert nexus_view.native_holder.isAncestorOf(nexus_view._native)
        nexus_view.tabs.setCurrentIndex(0)
        qt_app.processEvents()

        # Reports view generates and previews.
        window.generate_report()
        assert wait_for(qt_app, lambda: len(window._views["reports"].reports) >= 3, 60)
        reports_view = window._views["reports"]
        assert any(report.kind == "nexus_analysis" for report in reports_view.reports)
        assert reports_view.preview.toPlainText()

        # Settings shows configuration.
        window.navigate("settings")
        qt_app.processEvents()
        assert window._views["settings"].operator.text() == "operator"
        assert window._views["settings"].status_table.rowCount() == 5

        # Terminal panel received output.
        assert "Workspace:" in window.terminal.output.toPlainText()
    finally:
        window.close()
        qt_app.processEvents()
    assert app._closed is True


def test_table_selection_inspector_and_investigation_switch(qt_app, tmp_path: Path) -> None:
    """Row selection opens the inspector; switching investigation clears NEXUS state."""

    try:
        from veltrix.gui import theme
        from veltrix.gui.main_window import MainWindow
    except Exception as exc:  # noqa: BLE001 - Qt runtime missing libraries
        pytest.skip(f"Qt runtime unavailable: {exc}")

    from veltrix.app import VeltrixApp

    app = VeltrixApp(tmp_path / "gui-regression")
    theme.apply_theme(qt_app)
    window = MainWindow(app)
    window.show()
    qt_app.processEvents()
    try:
        first_id = window.active_investigation_id()
        assert app.run_module(
            "netforge", "analyze_sample", {"sample_id": "hardened-campus"}, investigation_id=first_id
        ).ok

        # Selecting a row in the findings table must open that finding in the inspector.
        window.navigate("investigations")
        qt_app.processEvents()
        investigations = window._views["investigations"]
        assert len(investigations.findings) == 4
        investigations.findings_table.selectRow(1)
        qt_app.processEvents()
        expected = investigations.findings[1]
        inspector_text = window.inspector.body.toPlainText()
        assert expected.title[:24] in inspector_text
        assert expected.id in inspector_text

        # The same wiring must work in a module view.
        window.navigate("netforge")
        qt_app.processEvents()
        window.navigate("dashboard")
        qt_app.processEvents()
        assert window._theme_owner == "veltrix"

        # Show a NEXUS analysis for the first investigation, then switch investigations.
        assert app.visualize_with_nexus(first_id).ok
        window.navigate("nexus")
        qt_app.processEvents()
        nexus_view = window._views["nexus"]
        assert nexus_view._document is not None
        second = app.create_investigation("Second investigation")
        window._reload_investigations(first_id)
        index = window.inv_combo.findData(second.id)
        assert index >= 0
        window.inv_combo.setCurrentIndex(index)  # user switches the active investigation
        qt_app.processEvents()
        assert window.active_investigation_id() == second.id
        assert nexus_view._document is None
        assert "Second investigation" in nexus_view.source_label.text()

        # Background events must not reset unsaved edits in the Settings form.
        window.navigate("settings")
        qt_app.processEvents()
        settings = window._views["settings"]
        settings.operator.setText("edited-by-user")
        app.bus.emit("investigation.updated", "noise", source="tests")
        assert wait_for(qt_app, lambda: not window._refresh_timer.isActive(), 5)
        assert settings.operator.text() == "edited-by-user"
    finally:
        window.close()
        qt_app.processEvents()
    assert app._closed is True
