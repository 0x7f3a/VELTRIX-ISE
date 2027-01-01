"""Settings view: configuration and engine integration status."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from veltrix.core.config import KNOWN_MODULES, VeltrixConfig, config_path
from veltrix.gui.views.base import BaseView, make_table
from veltrix.gui.widgets import header_block, section_label

__all__ = ["SettingsView"]

_MODULE_LABELS = {
    "aurora": "AURORA (web assessment)",
    "netforge": "NETFORGE (network simulation)",
    "adaudit": "AD-Audit (Active Directory)",
    "privesc": "PrivAudit (local privilege escalation)",
    "nexus": "NEXUS (intelligence & visualisation)",
}


class SettingsView(BaseView):
    key = "settings"
    title = "Settings"

    def build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.addWidget(
            header_block("Settings", "Workspace configuration and engine integration status.")
        )
        header.addStretch(1)
        layout.addLayout(header)

        self.location = QLabel("")
        self.location.setObjectName("Muted")
        self.location.setWordWrap(True)
        layout.addWidget(self.location)

        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(6)
        row = 0

        form.addWidget(QLabel("Operator"), row, 0)
        self.operator = QLineEdit()
        form.addWidget(self.operator, row, 1)
        row += 1

        form.addWidget(QLabel("Require explicit authorisation for active testing"), row, 0)
        self.require_auth = QCheckBox("Active tests need the authorization flag")
        form.addWidget(self.require_auth, row, 1)
        row += 1

        form.addWidget(QLabel("AURORA default max pages"), row, 0)
        self.aurora_pages = QSpinBox()
        self.aurora_pages.setRange(1, 500)
        form.addWidget(self.aurora_pages, row, 1)
        row += 1

        form.addWidget(QLabel("AURORA default max active requests"), row, 0)
        self.aurora_active = QSpinBox()
        self.aurora_active.setRange(0, 5000)
        form.addWidget(self.aurora_active, row, 1)
        row += 1

        form.addWidget(QLabel("AURORA allow loopback/private by default"), row, 0)
        self.aurora_private = QCheckBox("Default allow_private for the scan form")
        form.addWidget(self.aurora_private, row, 1)
        row += 1

        form.addWidget(QLabel("Subprocess timeout (seconds)"), row, 0)
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 3600)
        form.addWidget(self.timeout, row, 1)
        row += 1

        form.addWidget(QLabel("Local API host / port"), row, 0)
        api_row = QHBoxLayout()
        self.api_host = QLineEdit()
        self.api_port = QSpinBox()
        self.api_port.setRange(1024, 65535)
        api_row.addWidget(self.api_host, 1)
        api_row.addWidget(self.api_port)
        form.addLayout(api_row, row, 1)
        row += 1

        form.addWidget(QLabel("Enabled modules"), row, 0)
        modules_widget = QWidget()
        modules_layout = QHBoxLayout(modules_widget)
        modules_layout.setContentsMargins(0, 0, 0, 0)
        self.module_boxes: dict[str, QCheckBox] = {}
        for name in KNOWN_MODULES:
            box = QCheckBox(name.upper())
            box.setToolTip(_MODULE_LABELS.get(name, name))
            self.module_boxes[name] = box
            modules_layout.addWidget(box)
        modules_layout.addStretch(1)
        form.addWidget(modules_widget, row, 1)
        row += 1
        layout.addLayout(form)

        actions = QHBoxLayout()
        save = QPushButton("Save configuration")
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        actions.addWidget(save)
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        actions.addWidget(self.status, 1)
        layout.addLayout(actions)

        layout.addWidget(section_label("Engine integration status"))
        self.status_table = make_table(
            ["Module", "Kind", "State", "Engine path", "Entry point", "GUI"], stretch_column=3
        )
        self.status_table.setColumnWidth(0, 95)
        self.status_table.setColumnWidth(1, 75)
        self.status_table.setColumnWidth(2, 95)
        self.status_table.setColumnWidth(4, 300)
        self.status_table.setColumnWidth(5, 60)
        layout.addWidget(self.status_table, 1)

    def refresh(self) -> None:
        if not self._built:
            return
        config = self.app.config
        self.location.setText(
            f"Workspace: {self.app.home} · config: {config_path(self.app.home)} · "
            f"workspace schema v{self.app.workspace.schema_version()} · data model schema v{self.app.version_info()['schema_version']}"
        )
        self.operator.setText(config.operator)
        self.require_auth.setChecked(config.require_authorization)
        self.aurora_pages.setValue(config.aurora_max_pages)
        self.aurora_active.setValue(config.aurora_max_active_requests)
        self.aurora_private.setChecked(config.aurora_allow_private)
        self.timeout.setValue(config.subprocess_timeout_seconds)
        self.api_host.setText(config.api_host)
        self.api_port.setValue(config.api_port)
        for name, box in self.module_boxes.items():
            box.setChecked(bool(config.modules.get(name, True)))

        from veltrix.core import engines

        self.status_table.setRowCount(0)
        for row, info in enumerate(self.app.module_infos()):
            self.status_table.insertRow(row)
            try:
                path = str(engines.engine_import_root(info.engine_repo))
            except Exception:  # noqa: BLE001
                path = "not found"
            gui = info.probe_details.get("gui_available")
            gui_text = "yes" if gui else ("no" if gui is False else "n/a")
            for col, value in enumerate(
                [info.title, info.kind, info.state, path, info.entry_point, gui_text]
            ):
                cell = QTableWidgetItem(str(value))
                cell.setToolTip(info.probe_reason or info.description)
                self.status_table.setItem(row, col, cell)
            self.status_table.setRowHeight(row, 28)

    def _save(self) -> None:
        config = VeltrixConfig(
            operator=self.operator.text().strip() or "operator",
            theme="dark",
            require_authorization=self.require_auth.isChecked(),
            modules={name: box.isChecked() for name, box in self.module_boxes.items()},
            aurora_max_pages=int(self.aurora_pages.value()),
            aurora_max_active_requests=int(self.aurora_active.value()),
            aurora_allow_private=self.aurora_private.isChecked(),
            aurora_home=self.app.config.aurora_home,
            subprocess_timeout_seconds=int(self.timeout.value()),
            api_host=self.api_host.text().strip() or "127.0.0.1",
            api_port=int(self.api_port.value()),
        )
        try:
            self.app.save_config(config)
        except Exception as exc:  # noqa: BLE001 - invalid configuration
            self.status.setText(f"Not saved: {exc}")
            return
        self.status.setText(
            f"Saved to {config_path(self.app.home)} (module switches apply to future starts)."
        )
        self.main.show_message("Configuration saved.")
        self.main.refresh_all()
