"""Investigations view: shared records of one investigation."""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from veltrix.gui import theme

from veltrix.gui.views.base import BaseView, make_table, populate_findings, select_finding
from veltrix.gui.widgets import header_block

__all__ = ["InvestigationsView"]


class InvestigationsView(BaseView):
    key = "investigations"
    title = "Investigations"

    def build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.addWidget(
            header_block(
                "Investigations",
                "Shared findings, assets, relationships and evidence.",
            )
        )
        header.addStretch(1)
        new_button = QPushButton("New investigation")
        new_button.clicked.connect(self.main.new_investigation)
        header.addWidget(new_button)
        report_button = QPushButton("Generate unified report")
        report_button.setObjectName("Primary")
        report_button.clicked.connect(self.main.generate_report)
        header.addWidget(report_button)
        nexus_button = QPushButton("Visualize with NEXUS")
        nexus_button.clicked.connect(self.main.visualize_with_nexus)
        header.addWidget(nexus_button)
        layout.addLayout(header)

        self.summary = QLabel("")
        self.summary.setObjectName("Muted")
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet(
            f"color: {theme.MUTED}; background: #0d1016; border: 1px solid {theme.BORDER};"
            " border-radius: 7px; padding: 6px 10px; font-size: 12px;"
        )
        layout.addWidget(self.summary)

        self.findings_table = make_table(
            ["Severity", "Module", "Title", "Asset", "Claim", "Time"], stretch_column=2
        )
        self.findings_table.setColumnWidth(0, 80)
        self.findings_table.setColumnWidth(1, 85)
        self.findings_table.setColumnWidth(3, 230)
        self.findings_table.setColumnWidth(4, 80)
        self.findings_table.setColumnWidth(5, 160)
        layout.addWidget(self.findings_table, 3)

        self.tabs = QTabWidget()
        self.assets_table = make_table(["Type", "Name", "Module", "Details"], stretch_column=1)
        self.relationships_table = make_table(
            ["Type", "Label", "From", "To", "Module", "Claim"], stretch_column=1
        )
        evidence_tab = QWidget()
        evidence_layout = QVBoxLayout(evidence_tab)
        evidence_layout.setContentsMargins(8, 8, 8, 8)
        row = QHBoxLayout()
        self.integrity_label = QLabel("No evidence verified yet.")
        self.integrity_label.setObjectName("Muted")
        row.addWidget(self.integrity_label, 1)
        verify = QPushButton("Verify evidence integrity")
        verify.clicked.connect(self._verify_evidence)
        row.addWidget(verify)
        evidence_layout.addLayout(row)
        self.evidence_table = make_table(
            ["Kind", "Module", "Finding refs", "Integrity", "Description"], stretch_column=4
        )
        evidence_layout.addWidget(self.evidence_table, 1)
        self.tabs.addTab(self.assets_table, "Assets")
        self.tabs.addTab(self.relationships_table, "Relationships")
        self.tabs.addTab(evidence_tab, "Evidence")
        layout.addWidget(self.tabs, 2)

        self.findings = []
        select_finding(self.main, self.findings_table, lambda: self.findings)

    def refresh(self) -> None:
        if not self._built:
            return
        inv_id = self.main.active_investigation_id()
        investigation = self.app.services.investigations.get(inv_id)
        if investigation is None:
            self.summary.setText("No investigation selected.")
            return
        findings = self.app.services.findings.list(inv_id)
        assets = self.app.services.assets.list(inv_id)
        evidence = self.app.services.evidence.list(inv_id)
        relationships = self.app.services.relationships.list(inv_id)
        runs = self.app.workspace.list_runs(inv_id)

        self.summary.setText(
            f"{investigation.name} · id {investigation.id} · created {investigation.created_at} · "
            f"findings {len(findings)} · assets {len(assets)} · evidence {len(evidence)} · "
            f"relationships {len(relationships)} · runs {len(runs)}"
        )

        asset_names = {a.id: a.name for a in assets}
        self.findings = findings
        populate_findings(
            self.findings_table,
            findings,
            columns=["severity", "module", "title", "asset", "claim", "timestamp"],
            asset_names=asset_names,
        )

        self.assets_table.setRowCount(0)
        for row, asset in enumerate(assets):
            self.assets_table.insertRow(row)
            details = ", ".join(f"{k}={v}" for k, v in list(asset.attributes.items())[:6])
            for col, value in enumerate([asset.type, asset.name, asset.module, details]):
                self.assets_table.setItem(row, col, QTableWidgetItem(str(value)[:600]))
            self.assets_table.setRowHeight(row, 28)

        finding_titles = {f.id: f.title for f in findings}
        self.relationships_table.setRowCount(0)
        for row, rel in enumerate(relationships[:400]):
            self.relationships_table.insertRow(row)
            source = asset_names.get(rel.source_ref) or finding_titles.get(rel.source_ref) or rel.source_ref
            target = asset_names.get(rel.target_ref) or finding_titles.get(rel.target_ref) or rel.target_ref
            values = [rel.type, rel.label, source, target, rel.module, rel.provenance.claim_type.value]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value)[:300])
                cell.setToolTip(f"{rel.provenance.method} · {rel.provenance.claim_type.value}")
                self.relationships_table.setItem(row, col, cell)
            self.relationships_table.setRowHeight(row, 28)

        self.evidence_table.setRowCount(0)
        for row, item in enumerate(evidence[:500]):
            self.evidence_table.insertRow(row)
            valid = item.verify()
            values = [
                item.kind,
                item.module,
                ", ".join(item.finding_refs[:2]),
                "valid" if valid else "INVALID",
                item.description,
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value)[:300])
                if col == 3:
                    cell.setForeground(QColor(theme.GREEN if valid else theme.RED))
                self.evidence_table.setItem(row, col, cell)
            self.evidence_table.setRowHeight(row, 28)
        self.integrity_label.setText(
            f"{len(evidence)} evidence item(s) stored · SHA-256 digests checked on display and on demand."
        )

        self.assets_table.setColumnWidth(0, 90)
        self.assets_table.setColumnWidth(2, 85)
        self.relationships_table.setColumnWidth(0, 120)
        self.relationships_table.setColumnWidth(4, 85)
        self.relationships_table.setColumnWidth(5, 80)
        self.evidence_table.setColumnWidth(0, 130)
        self.evidence_table.setColumnWidth(1, 70)
        self.evidence_table.setColumnWidth(2, 160)
        self.evidence_table.setColumnWidth(3, 70)

    def _verify_evidence(self) -> None:
        inv_id = self.main.active_investigation_id()
        result = self.app.services.evidence.verify(inv_id)
        text = (
            f"Integrity check: {result.valid}/{result.total} valid, {result.invalid} invalid"
            + (f" — failed: {', '.join(result.failed_ids[:10])}" if result.failed_ids else "")
        )
        self.integrity_label.setText(text)
        self.main.show_message(text, "warning" if result.invalid else "info")
