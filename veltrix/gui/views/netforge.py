"""NETFORGE view: the native workstation embedded inside VELTRIX-ISE.

The view embeds NETFORGE's own ``MainWindow`` unchanged (all views, canvas,
undo/redo, simulation, reports and theme). It adds a thin strip that bridges
the GUI engine to the shared data model: the current project is re-analysed by
the adapter (deterministic engine) and its findings enter the active
investigation, where NEXUS can analyse them with the other modules.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from veltrix.gui.views.base import BaseView

__all__ = ["NetforgeView"]


class NetforgeView(BaseView):
    key = "netforge"
    title = "NETFORGE"

    def build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        strip = QWidget()
        strip.setStyleSheet("background: #111113; border-bottom: 1px solid #26262b;")
        strip_layout = QHBoxLayout(strip)
        strip_layout.setContentsMargins(12, 6, 8, 6)
        title = QLabel("NETFORGE")
        title.setObjectName("Gold")
        strip_layout.addWidget(title)
        info = QLabel("native workstation embedded · topology, simulation, analysis and reports are unchanged")
        info.setObjectName("Muted")
        strip_layout.addWidget(info)
        strip_layout.addStretch(1)
        self.import_button = QPushButton("Import current findings into investigation")
        self.import_button.clicked.connect(self._import_current)
        strip_layout.addWidget(self.import_button)
        self.nexus_button = QPushButton("Visualize with NEXUS")
        self.nexus_button.clicked.connect(self.main.visualize_with_nexus)
        strip_layout.addWidget(self.nexus_button)
        layout.addWidget(strip)

        self.holder = QWidget()
        self.holder_layout = QVBoxLayout(self.holder)
        self.holder_layout.setContentsMargins(0, 0, 0, 0)
        self.placeholder = QLabel("NETFORGE is loading…")
        self.placeholder.setObjectName("Muted")
        self.placeholder.setStyleSheet("padding: 24px;")
        self.holder_layout.addWidget(self.placeholder)
        layout.addWidget(self.holder, 1)
        self._embedded = None
        self._embedded_failed = False

    def _adapter(self):
        return self.app.modules.adapter("netforge")

    def _ensure_embedded(self) -> None:
        if self._embedded is not None or self._embedded_failed:
            return
        try:
            adapter = self._adapter()
            qt_app = QApplication.instance()
            widget = adapter.create_gui_widget(qt_app, self.holder)
            self.placeholder.hide()
            self.holder_layout.addWidget(widget)
            self._embedded = widget
            self.main.set_theme_owner("netforge")
            self.main.show_message("NETFORGE native workstation loaded.")
        except Exception as exc:  # noqa: BLE001 - keep the view usable with a clear blocker
            self._embedded_failed = True
            self.placeholder.setText(
                "NETFORGE GUI could not be embedded:\n"
                f"{type(exc).__name__}: {exc}\n\n"
                "The core engine is still available through the CLI and API. On Linux make sure the Qt "
                "runtime libraries are installed (for example libgl1, libegl1, libxkbcommon-x11-0, "
                "libxcb-cursor0)."
            )
            self.placeholder.setWordWrap(True)
            self.main.terminal.append("error", "netforge", f"GUI unavailable: {exc}")

    def on_activated(self) -> None:
        self._ensure_embedded()
        if self._embedded is not None:
            self.main.ensure_theme("netforge")
        self.refresh()

    def refresh(self) -> None:
        if not self._built:
            return
        if self._embedded is not None:
            try:
                project = self._embedded.project
            except Exception:  # noqa: BLE001
                project = None
            if project is not None:
                self.import_button.setEnabled(True)
                self.import_button.setToolTip(
                    f"Analyse '{project.name}' with the NETFORGE core engine and store the findings "
                    "in the active investigation."
                )
            else:
                self.import_button.setEnabled(False)

    def _import_current(self) -> None:
        if self._embedded is None or getattr(self._embedded, "project", None) is None:
            self.main.show_message("Open or create a NETFORGE project first.", "warning")
            return
        project_data = self._embedded.project.to_dict()
        inv_id = self.main.active_investigation_id()
        self.import_button.setEnabled(False)
        self.main.show_message("Analysing the current NETFORGE project with the core engine…")
        self.main.run_async(
            lambda: self.app.run_module(
                "netforge",
                "analyze_project",
                {"project": project_data},
                investigation_id=inv_id,
            ),
            self._after_import,
            "NETFORGE analysis",
        )

    def _after_import(self, result) -> None:
        self.import_button.setEnabled(True)
        if result.ok:
            self.main.show_message(result.summary)
        else:
            self.main.terminal.append("error", "netforge", result.error)
            self.main.inspector.show_text("NETFORGE import failed", result.error)

    def shutdown_embedded(self) -> None:
        if self._embedded is not None:
            try:
                self._adapter().shutdown_gui_widget(self._embedded)
            except Exception:  # noqa: BLE001
                pass
            self._embedded = None
