"""Reports view: generate, list and preview reports (untrusted text, escaped)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
)
from PySide6.QtCore import Qt

from veltrix.core.services import ReportManager
from veltrix.gui import theme
from veltrix.gui.views.base import BaseView, make_table
from veltrix.gui.widgets import header_block

__all__ = ["ReportsView"]


class ReportsView(BaseView):
    key = "reports"
    title = "Reports"

    def build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.addWidget(
            header_block("Reports", "Unified and module reports stored in the workspace.")
        )
        self.scope_label = QLabel("")
        self.scope_label.setObjectName("Chip")
        self.scope_label.setFixedHeight(28)
        header.addWidget(self.scope_label)
        header.addStretch(1)
        generate = QPushButton("Generate unified report (JSON + Markdown)")
        generate.setObjectName("Primary")
        generate.clicked.connect(self.main.generate_report)
        header.addWidget(generate)
        layout.addLayout(header)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.table = make_table(["Time", "Kind", "Title", "Format", "Module"], stretch_column=2)
        self.table.setColumnWidth(0, 136)
        self.table.setColumnWidth(1, 100)
        self.table.setColumnWidth(3, 76)
        self.table.setColumnWidth(4, 84)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        splitter.addWidget(self.table)

        self.preview = QTextBrowser()
        self.preview.setOpenExternalLinks(False)
        self.preview.setStyleSheet(
            f"QTextBrowser {{ background: #0c0f15; border: 1px solid {theme.BORDER}; border-radius: 8px;"
            " padding: 10px; font-family: 'DejaVu Sans Mono', monospace; font-size: 11px; }"
        )
        splitter.addWidget(self.preview)
        splitter.setSizes([500, 500])
        layout.addWidget(splitter, 1)

        self.reports = []

    def refresh(self) -> None:
        if not self._built:
            return
        inv_id = self.main.active_investigation_id()
        investigation = self.app.services.investigations.get(inv_id)
        self.reports = self.app.services.reports.list(inv_id)
        self.scope_label.setText(
            f"for {investigation.name if investigation else 'no investigation'} · {len(self.reports)} file(s)"
        )
        self.table.setRowCount(0)
        for row, report in enumerate(self.reports):
            self.table.insertRow(row)
            for col, value in enumerate([report.generated_at, report.kind, report.title, report.format, report.module]):
                cell = QTableWidgetItem(str(value))
                if col == 0:
                    cell.setToolTip(report.path)
                self.table.setItem(row, col, cell)
            self.table.setRowHeight(row, 28)
        if self.reports and not self.table.selectionModel().selectedRows():
            self.table.selectRow(0)
        elif not self.reports:
            self.preview.setHtml(
                f"<div style='color:{theme.MUTED}'>No reports yet. Generate one from the active investigation.</div>"
            )

    def _selection_changed(self) -> None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return
        row = rows[0].row()
        if not (0 <= row < len(self.reports)):
            return
        report = self.reports[row]
        content = self.app.services.reports.read(report)
        self.preview.setHtml(ReportManager.preview_html(report, content))
