"""AURORA view: web assessment form and findings, backed by the real engine."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from veltrix.gui.views.base import BaseView, make_table, populate_findings, select_finding
from veltrix.gui.widgets import header_block

__all__ = ["AuroraView"]


class AuroraView(BaseView):
    key = "aurora"
    title = "AURORA"

    def build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.addWidget(
            header_block(
                "AURORA",
                "Web application security assessment · crawl, baseline checks, active validation",
            )
        )
        header.addStretch(1)
        layout.addLayout(header)

        panel = QFrame()
        panel.setObjectName("Card")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(14, 12, 14, 12)
        panel_layout.setSpacing(9)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Target URL"))
        self.target = QLineEdit()
        self.target.setPlaceholderText("https://lab.test/  (only test systems you are authorised to test)")
        row1.addWidget(self.target, 1)
        panel_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Max pages"))
        self.max_pages = QSpinBox()
        self.max_pages.setRange(1, 200)
        self.max_pages.setValue(int(self.app.config.aurora_max_pages))
        row2.addWidget(self.max_pages)
        row2.addSpacing(10)
        self.passive_only = QCheckBox("Passive only")
        row2.addWidget(self.passive_only)
        self.allow_private = QCheckBox("Allow loopback / private addresses")
        self.allow_private.setChecked(bool(self.app.config.aurora_allow_private))
        row2.addWidget(self.allow_private)
        self.submit_forms = QCheckBox("Submit forms (opt-in anti-CSRF replay)")
        row2.addWidget(self.submit_forms)
        row2.addStretch(1)
        panel_layout.addLayout(row2)

        row3 = QHBoxLayout()
        self.authorize = QCheckBox("I am authorised to test this target (adds it to the AURORA scope)")
        row3.addWidget(self.authorize)
        row3.addStretch(1)
        self.scope_button = QPushButton("Add to scope")
        self.scope_button.clicked.connect(self._add_scope)
        row3.addWidget(self.scope_button)
        self.scan_button = QPushButton("Run scan")
        self.scan_button.setObjectName("Primary")
        self.scan_button.clicked.connect(self._run_scan)
        row3.addWidget(self.scan_button)
        self.nexus_button = QPushButton("Visualize with NEXUS")
        self.nexus_button.clicked.connect(self.main.visualize_with_nexus)
        row3.addWidget(self.nexus_button)
        panel_layout.addLayout(row3)
        layout.addWidget(panel)

        self.status = QLabel("No scan has been run in this session.")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.table = make_table(
            ["Severity", "Check", "Title", "Asset", "Verification", "Claim", "Confidence"],
            stretch_column=2,
        )
        self.table.setColumnWidth(0, 80)
        self.table.setColumnWidth(1, 190)
        self.table.setColumnWidth(3, 230)
        self.table.setColumnWidth(4, 112)
        self.table.setColumnWidth(5, 82)
        self.table.setColumnWidth(6, 100)
        layout.addWidget(self.table, 1)

        self.findings = []
        select_finding(self.main, self.table, lambda: self.findings)

    def refresh(self) -> None:
        if not self._built:
            return
        inv_id = self.main.active_investigation_id()
        self.findings = self.app.services.findings.list(inv_id, module="aurora")
        assets = {a.id: a.name for a in self.app.services.assets.list(inv_id, module="aurora")}
        populate_findings(
            self.table,
            self.findings,
            columns=["severity", "native", "title", "asset", "verification", "claim", "confidence"],
            asset_names=assets,
        )
        if self.findings and self.status.text().startswith("No scan"):
            self.status.setText(f"{len(self.findings)} AURORA finding(s) in the active investigation.")

    def _target_text(self) -> str:
        return self.target.text().strip()

    def _add_scope(self) -> None:
        target = self._target_text()
        if not target:
            self.main.show_message("Enter a target URL first.", "warning")
            return
        params = {"url": target, "allow_private": self.allow_private.isChecked()}
        self.main.run_async(
            lambda: self.app.run_module("aurora", "scope_add", params), self._after_scope, "AURORA scope"
        )

    def _after_scope(self, result) -> None:
        if result.ok:
            self.status.setText(result.summary)
            self.main.show_message(result.summary)
        else:
            self.status.setText(f"Scope error: {result.error}")
            self.main.terminal.append("error", "aurora", result.error)

    def _run_scan(self) -> None:
        target = self._target_text()
        if not target:
            self.main.show_message("Enter a target URL first.", "warning")
            return
        inv_id = self.main.active_investigation_id()
        params = {
            "target": target,
            "max_pages": int(self.max_pages.value()),
            "passive_only": self.passive_only.isChecked(),
            "allow_private": self.allow_private.isChecked(),
            "submit_forms": self.submit_forms.isChecked(),
            "authorize": self.authorize.isChecked(),
        }
        self.scan_button.setEnabled(False)
        self.status.setText(f"Scanning {target} with AURORA…")
        self.main.terminal.append("info", "aurora", f"scan requested: {target}")
        self.main.run_async(
            lambda: self.app.run_module("aurora", "scan", params, investigation_id=inv_id),
            self._after_scan,
            "AURORA scan",
        )

    def _after_scan(self, result) -> None:
        self.scan_button.setEnabled(True)
        if result.ok:
            self.status.setText(result.summary)
            self.main.show_message(result.summary)
        else:
            self.status.setText(f"Scan failed: {result.error}")
            self.main.terminal.append("error", "aurora", result.error)
            self.main.inspector.show_text("AURORA scan failed", result.error)
        self.refresh()
