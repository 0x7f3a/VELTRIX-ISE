"""PrivAudit view: local privilege-escalation audit via the C binary."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from veltrix.gui.views.base import BaseView, make_table, populate_findings, select_finding
from veltrix.gui.widgets import header_block
from veltrix.modules.privesc import CHECKS

__all__ = ["PrivescView"]

_CHECK_LABELS = {
    "system": "system",
    "suid": "SUID/SGID",
    "capabilities": "capabilities",
    "sudo": "sudoers",
    "cron": "cron",
    "services": "services (systemd)",
    "processes": "root processes",
    "filesystem": "filesystem / PATH",
    "package": "kernel / package",
    "autostart": "autostart (Windows)",
    "privileges": "token privileges (Windows)",
}


class PrivescView(BaseView):
    key = "privesc"
    title = "PrivAudit"

    def build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.addWidget(
            header_block(
                "PrivAudit",
                "Read-only local privilege-escalation audit (privesc-auditor, C11 binary)",
            )
        )
        header.addStretch(1)
        layout.addLayout(header)

        panel = QFrame()
        panel.setObjectName("Card")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(14, 12, 14, 12)
        panel_layout.setSpacing(9)

        checks_grid = QGridLayout()
        checks_grid.setHorizontalSpacing(14)
        checks_grid.setVerticalSpacing(4)
        checks_grid.addWidget(QLabel("Categories"), 0, 0)
        self.checkboxes: dict[str, QCheckBox] = {}
        for index, name in enumerate(CHECKS):
            box = QCheckBox(_CHECK_LABELS.get(name, name))
            box.setToolTip(f"privesc-auditor --check {name}")
            self.checkboxes[name] = box
            checks_grid.addWidget(box, index // 5, 1 + index % 5)
        panel_layout.addLayout(checks_grid)

        row = QHBoxLayout()
        hint = QLabel("No category checked runs the complete audit.")
        hint.setObjectName("Muted")
        row.addWidget(hint)
        row.addStretch(1)
        self.include_actions = QCheckBox("Include next-step commands")
        self.include_actions.setToolTip("Store the engine's next-step commands as remediation text.")
        self.include_actions.setChecked(True)
        row.addWidget(self.include_actions)
        self.show_info = QCheckBox("Show INFO findings")
        row.addWidget(self.show_info)
        self.show_info.toggled.connect(lambda _checked: self.refresh())
        row.addWidget(QLabel("Timeout (s)"))
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 3600)
        self.timeout.setValue(300)
        row.addWidget(self.timeout)
        panel_layout.addLayout(row)

        actions = QHBoxLayout()
        self.status = QLabel("No audit has been run in this session.")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        actions.addWidget(self.status, 1)
        self.run_button = QPushButton("Run audit")
        self.run_button.setObjectName("Primary")
        self.run_button.clicked.connect(self._run)
        actions.addWidget(self.run_button)
        self.nexus_button = QPushButton("Visualize with NEXUS")
        self.nexus_button.clicked.connect(self.main.visualize_with_nexus)
        actions.addWidget(self.nexus_button)
        panel_layout.addLayout(actions)
        layout.addWidget(panel)

        self.table = make_table(
            ["Severity", "Category", "Title", "Path", "Confidence", "Claim"], stretch_column=2
        )
        self.table.setColumnWidth(0, 80)
        self.table.setColumnWidth(1, 110)
        self.table.setColumnWidth(3, 270)
        self.table.setColumnWidth(4, 104)
        self.table.setColumnWidth(5, 98)
        layout.addWidget(self.table, 1)

        self.findings = []
        select_finding(self.main, self.table, lambda: self.findings)

    def refresh(self) -> None:
        if not self._built:
            return
        inv_id = self.main.active_investigation_id()
        findings = self.app.services.findings.list(inv_id, module="privesc")
        self.findings = [
            f for f in findings if self.show_info.isChecked() or f.severity.value != "info"
        ]
        assets = {a.id: a.name for a in self.app.services.assets.list(inv_id, module="privesc")}
        populate_findings(
            self.table,
            self.findings,
            columns=["severity", "category", "title", "asset", "confidence", "claim"],
            asset_names=assets,
        )
        if self.findings:
            for row, finding in enumerate(self.findings):
                path = str(finding.attributes.get("path", ""))
                item = self.table.item(row, 3)
                if item is not None:
                    item.setText(path)
                    item.setToolTip(path)
            if self.status.text().startswith("No audit"):
                self.status.setText(
                    f"{len(self.findings)} PrivAudit finding(s) in the active investigation."
                )

    def _run(self) -> None:
        checks = [name for name, box in self.checkboxes.items() if box.isChecked()]
        inv_id = self.main.active_investigation_id()
        params = {
            "checks": checks,
            "include_actions": self.include_actions.isChecked(),
            "timeout": int(self.timeout.value()),
        }
        self.run_button.setEnabled(False)
        self.status.setText("Running privesc-auditor…")
        self.main.run_async(
            lambda: self.app.run_module("privesc", "scan", params, investigation_id=inv_id),
            self._after_run,
            "Privesc audit",
        )

    def _after_run(self, result) -> None:
        self.run_button.setEnabled(True)
        if result.ok:
            self.status.setText(result.summary)
            self.main.show_message(result.summary)
        else:
            self.status.setText(f"Audit failed: {result.error}")
            self.main.terminal.append("error", "privesc", result.error)
            self.main.inspector.show_text("PrivAudit failed", result.error)
        self.refresh()
