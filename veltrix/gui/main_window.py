"""Unified VELTRIX-ISE desktop window.

Layout: persistent left sidebar, top bar with the active investigation,
central workspace, optional right inspector and a bottom output/terminal
panel. Every view is a :class:`BaseView`; NETFORGE and the NEXUS workspace
embed the engines' own native Qt windows unchanged.
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from veltrix import APP_DESCRIPTION, APP_NAME, __version__
from veltrix.core.schemas import Event, Finding
from veltrix.gui import theme
from veltrix.gui.views.adaudit import AdAuditView
from veltrix.gui.views.aurora import AuroraView
from veltrix.gui.views.dashboard import DashboardView
from veltrix.gui.views.investigations import InvestigationsView
from veltrix.gui.views.netforge import NetforgeView
from veltrix.gui.views.nexus import NexusView
from veltrix.gui.views.privesc import PrivescView
from veltrix.gui.views.reports import ReportsView
from veltrix.gui.views.settings import SettingsView
from veltrix.gui.widgets import InspectorPanel, Sidebar, TerminalPanel
from veltrix.gui.workers import FunctionWorker

__all__ = ["MainWindow", "NAV_ENTRIES"]

#: (view key, sidebar label) in navigation order; Ctrl+1 … Ctrl+9 select them.
NAV_ENTRIES: list[tuple[str, str]] = [
    ("dashboard", "Dashboard"),
    ("aurora", "AURORA"),
    ("netforge", "NETFORGE"),
    ("adaudit", "AD-Audit"),
    ("privesc", "PrivAudit"),
    ("nexus", "NEXUS"),
    ("investigations", "Investigations"),
    ("reports", "Reports"),
    ("settings", "Settings"),
]

_VIEW_CLASSES: dict[str, type] = {
    "dashboard": DashboardView,
    "aurora": AuroraView,
    "netforge": NetforgeView,
    "adaudit": AdAuditView,
    "privesc": PrivescView,
    "nexus": NexusView,
    "investigations": InvestigationsView,
    "reports": ReportsView,
    "settings": SettingsView,
}

#: Views that apply an engine theme themselves when activated.
_EMBEDDED_VIEWS = {"netforge", "nexus"}


class MainWindow(QMainWindow):
    """The VELTRIX-ISE shell."""

    bus_event = Signal(object)

    def __init__(self, app: Any) -> None:
        super().__init__()
        self.app = app
        self.setWindowTitle(f"{APP_NAME} {__version__} — {APP_DESCRIPTION}")
        self.resize(1500, 950)
        self.setMinimumSize(1180, 720)

        self._views: dict[str, Any] = {}
        self._workers: set[FunctionWorker] = set()
        self._bus_unsubscribers: list[Callable[[], None]] = []
        self._current_key = ""
        self._loading_investigations = False
        self._shutdown_done = False
        self._theme_owner = "veltrix"

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(250)
        self._refresh_timer.timeout.connect(self._refresh_current)

        self._build_ui()
        self._wire_bus()
        self._wire_shortcuts()

        self.app.ensure_investigation()
        self._reload_investigations()
        errors = self.app.start_modules()
        self._update_status()

        self.terminal.append("info", "veltrix", f"{APP_NAME} {__version__} — Workspace: {self.app.home}")
        for name, error in errors.items():
            self.terminal.append("warning", "modules", f"{name}: {error}")

        self.navigate("dashboard")

    # -- construction -----------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = Sidebar([(key, label) for key, label in NAV_ENTRIES])
        self.sidebar.navigated.connect(self.navigate)
        root.addWidget(self.sidebar)

        middle = QWidget()
        middle_layout = QVBoxLayout(middle)
        middle_layout.setContentsMargins(0, 0, 0, 0)
        middle_layout.setSpacing(0)
        middle_layout.addWidget(self._build_topbar())

        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.stack = QStackedWidget()
        self.splitter.addWidget(self.stack)
        self.terminal = TerminalPanel()
        self.splitter.addWidget(self.terminal)
        self.splitter.setStretchFactor(0, 5)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([760, 150])
        middle_layout.addWidget(self.splitter, 1)
        root.addWidget(middle, 1)

        self.inspector = InspectorPanel()
        root.addWidget(self.inspector)

        status = QStatusBar(self)
        self.setStatusBar(status)
        self.status_left = QLabel("")
        self.status_left.setObjectName("Muted")
        self.status_right = QLabel("")
        self.status_right.setObjectName("Muted")
        status.addWidget(self.status_left, 1)
        status.addPermanentWidget(self.status_right)

        for key, _label in NAV_ENTRIES:
            view = _VIEW_CLASSES[key](self)
            self._views[key] = view
            self.stack.addWidget(view)

    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(50)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 0, 14, 0)
        layout.setSpacing(10)
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {theme.GOLD}; font-size: 9px; background: transparent;")
        layout.addWidget(dot)
        label = QLabel("ACTIVE INVESTIGATION")
        label.setObjectName("CardTitle")
        layout.addWidget(label)
        self.inv_combo = QComboBox()
        self.inv_combo.setMinimumWidth(300)
        self.inv_combo.setToolTip("Active investigation: module results and reports attach here.")
        self.inv_combo.currentIndexChanged.connect(self._investigation_changed)
        layout.addWidget(self.inv_combo)
        new_button = QPushButton("+ New")
        new_button.setToolTip("Create a new investigation (Ctrl+N)")
        new_button.clicked.connect(self.new_investigation)
        layout.addWidget(new_button)
        layout.addStretch(1)
        workspace_label = QLabel(f"WORKSPACE  ·  {self.app.home}")
        workspace_label.setObjectName("Chip")
        workspace_label.setFixedHeight(28)
        workspace_label.setToolTip(str(self.app.home))
        layout.addWidget(workspace_label)
        return bar

    def _wire_bus(self) -> None:
        def forward(event: Event) -> None:
            # Called from any thread; the Qt signal marshals to the GUI thread.
            try:
                self.bus_event.emit(event)
            except RuntimeError:  # pragma: no cover - window already destroyed
                pass

        self._bus_unsubscribers.append(self.app.bus.subscribe("*", forward))
        self.bus_event.connect(self._handle_event)

    def _wire_shortcuts(self) -> None:
        for index, (key, _label) in enumerate(NAV_ENTRIES, start=1):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{index}"), self)
            shortcut.activated.connect(lambda k=key: self.navigate(k))
        QShortcut(QKeySequence("F5"), self, activated=lambda: self._refresh_current(force=True))
        QShortcut(QKeySequence("Ctrl+I"), self, activated=self._toggle_inspector)
        QShortcut(
            QKeySequence("Ctrl+Shift+T"),
            self,
            activated=lambda: self.terminal.output.setFocus(),
        )
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.new_investigation)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.close)

    # -- events -----------------------------------------------------------

    def _handle_event(self, event: Event) -> None:
        if event.type in ("log", "module.output"):
            self.terminal.append(event.level, event.source, event.message)
        if event.type == "module.state":
            self._update_status()
        if event.type in (
            "finding.created",
            "asset.created",
            "evidence.created",
            "relationship.created",
            "report.generated",
            "investigation.created",
            "investigation.updated",
        ):
            self._schedule_refresh()

    def _schedule_refresh(self) -> None:
        if not self._refresh_timer.isActive():
            self._refresh_timer.start()

    def _refresh_current(self, force: bool = False) -> None:
        view = self._views.get(self._current_key)
        # The Settings form holds unsaved edits; background events must not reset it.
        # It refreshes on navigation, F5 and after an explicit save.
        if view is not None and view._built and (force or self._current_key != "settings"):
            view.refresh()
        dashboard = self._views.get("dashboard")
        if dashboard is not None and dashboard is not view and dashboard._built:
            dashboard.refresh()
        if force:
            self._update_status()

    def refresh_all(self) -> None:
        for view in self._views.values():
            if view._built:
                view.refresh()
        self._update_status()

    # -- navigation -------------------------------------------------------

    def navigate(self, key: str) -> None:
        if key not in self._views:
            return
        if key == self._current_key and self.stack.currentWidget() is self._views[key]:
            self._views[key].refresh()
            return
        previous = self._views.get(self._current_key)
        if previous is not None and self._current_key != key:
            previous.on_deactivated()
        view = self._views[key]
        view.ensure_built()
        self.stack.setCurrentWidget(view)
        self._current_key = key
        self.sidebar.select(key)
        if key not in _EMBEDDED_VIEWS:
            self.ensure_theme("veltrix")
        view.on_activated()
        view.refresh()
        self._update_status()

    def ensure_theme(self, owner: str) -> None:
        """Apply an application stylesheet only when the owner changes.

        Re-applying a stylesheet re-polishes every widget in the process, so it
        is skipped when the requested owner is already active.
        """

        if getattr(self, "_theme_owner", "veltrix") == owner:
            return
        qt_app = QApplication.instance()
        try:
            if owner == "veltrix":
                theme.apply_theme(qt_app)
            else:
                self.app.modules.adapter(owner).apply_theme(qt_app)
        except Exception:  # noqa: BLE001 - an engine theme is optional
            return
        self._theme_owner = owner

    def set_theme_owner(self, owner: str) -> None:
        self._theme_owner = owner

    def current_view(self) -> Any:
        return self._views.get(self._current_key)

    # -- investigations ---------------------------------------------------

    def _reload_investigations(self, select_id: str | None = None) -> None:
        previous = select_id or self.active_investigation_id()
        investigations = self.app.services.investigations.list()
        self._loading_investigations = True
        self.inv_combo.clear()
        for item in investigations:
            self.inv_combo.addItem(f"{item.name}  ·  {item.id}", item.id)
        if previous:
            index = self.inv_combo.findData(previous)
            if index >= 0:
                self.inv_combo.setCurrentIndex(index)
        elif self.inv_combo.count() > 0:
            self.inv_combo.setCurrentIndex(0)
        self._loading_investigations = False

    def _investigation_changed(self, _index: int) -> None:
        if self._loading_investigations:
            return
        self._reset_nexus_view()
        self._refresh_current(force=True)
        self._update_status()

    def _reset_nexus_view(self) -> None:
        """Clear the NEXUS tab when the active investigation changes."""

        nexus_view = self._views.get("nexus")
        if nexus_view is not None:
            nexus_view.reset_document()

    def active_investigation_id(self) -> str:
        if self.inv_combo.count() == 0:
            item = self.app.ensure_investigation()
            self._reload_investigations(item.id)
        data = self.inv_combo.currentData()
        if not data:
            item = self.app.ensure_investigation()
            self._reload_investigations(item.id)
            data = self.inv_combo.currentData()
        return str(data)

    def new_investigation(self) -> None:
        name, ok = QInputDialog.getText(self, "New investigation", "Investigation name:")
        if not ok or not name.strip():
            return
        item = self.app.create_investigation(name.strip(), "Created in VELTRIX-ISE.")
        self._reload_investigations(item.id)
        self.show_message(f"Investigation created: {item.name}")
        self._reset_nexus_view()
        self._refresh_current(force=True)

    # -- shared actions ---------------------------------------------------

    def generate_report(self) -> None:
        inv_id = self.active_investigation_id()

        def work() -> Any:
            return self.app.generate_report(inv_id)

        self.run_async(work, self._after_report, "generate report")

    def _after_report(self, reports: list[Any]) -> None:
        self.show_message(f"Generated {len(reports)} report file(s) in {self.app.home / 'reports'}")
        self._reload_investigations()
        self._views["reports"].refresh() if self._views["reports"]._built else None
        self.navigate("reports")

    def visualize_with_nexus(self) -> None:
        inv_id = self.active_investigation_id()
        findings = self.app.services.findings.list(inv_id)
        if not findings:
            self.show_message("The active investigation has no findings for NEXUS.", "warning")
        self.navigate("nexus")
        self._views["nexus"].run_analysis()

    def inspect_finding(self, finding: Finding) -> None:
        evidence = self.app.services.evidence.for_finding(finding)
        asset = self.app.services.assets.get(finding.asset_ref) if finding.asset_ref else None
        self.inspector.show_finding(finding, evidence, asset.name if asset is not None else "")

    def _toggle_inspector(self) -> None:
        self.inspector.setVisible(not self.inspector.isVisible())

    # -- background work --------------------------------------------------

    def run_async(
        self,
        function: Callable[[], Any],
        on_success: Callable[[Any], None],
        label: str = "",
    ) -> FunctionWorker:
        worker = FunctionWorker(function, self)
        self._workers.add(worker)
        worker.succeeded.connect(on_success)
        worker.failed.connect(lambda message, lbl=label: self._worker_failed(lbl, message))

        def cleanup() -> None:
            self._workers.discard(worker)
            worker.deleteLater()

        worker.finished.connect(cleanup)
        worker.start()
        return worker

    def _worker_failed(self, label: str, message: str) -> None:
        first_line = message.splitlines()[0] if message else "operation failed"
        self.terminal.append("error", "worker", f"{label}: {message}")
        self.statusBar().showMessage(f"{label}: {first_line}", 8000)
        self.inspector.show_text(f"Operation failed: {label}", message)

    def show_message(self, text: str, level: str = "info") -> None:
        self.terminal.append(level, "veltrix", text)
        self.statusBar().showMessage(text, 6000)

    # -- status -----------------------------------------------------------

    def _update_status(self) -> None:
        self.status_left.setText(f"Workspace: {self.app.home}")
        self.status_left.setTextFormat(Qt.TextFormat.PlainText)
        parts = []
        tone = {
            "ready": theme.GREEN,
            "running": theme.GOLD,
            "error": theme.RED,
            "unavailable": theme.ORANGE,
            "stopped": theme.MUTED,
        }
        for info in self.app.module_infos():
            marker = {
                "ready": "●",
                "running": "◐",
                "error": "✕",
                "unavailable": "○",
                "stopped": "○",
            }.get(info.state, "○")
            color = tone.get(info.state, theme.MUTED)
            parts.append(
                f"<span style='color:{color}'>{marker}</span> "
                f"<span style='color:{theme.MUTED}'>{info.title}</span>"
            )
        self.status_right.setTextFormat(Qt.TextFormat.RichText)
        self.status_right.setText("&nbsp;&nbsp;&nbsp;".join(parts))
        inv_id = self.inv_combo.currentData() if self.inv_combo.count() else ""
        if inv_id:
            self.status_left.setText(
                f"Workspace: {self.app.home}   ·   active investigation: {inv_id}   ·   "
                "Ctrl+1…9 views · Ctrl+I inspector · F5 refresh"
            )

    # -- shutdown ---------------------------------------------------------

    def _shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._refresh_timer.stop()
        for worker in list(self._workers):
            try:
                worker.wait(4000)
            except Exception:  # noqa: BLE001
                pass
        for view in self._views.values():
            try:
                view.shutdown_embedded()
            except Exception:  # noqa: BLE001
                pass
        for unsubscribe in self._bus_unsubscribers:
            try:
                unsubscribe()
            except Exception:  # noqa: BLE001
                pass
        self._bus_unsubscribers.clear()
        try:
            self.app.close()
        except Exception:  # noqa: BLE001
            pass

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        self._shutdown()
        event.accept()
