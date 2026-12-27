"""Dashboard: module status, shared-data counters and recent activity."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from veltrix.gui import theme
from veltrix.gui.views.base import BaseView, make_table
from veltrix.gui.widgets import Card, section_label

__all__ = ["DashboardView"]


class DashboardView(BaseView):
    key = "dashboard"
    title = "Dashboard"

    def build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("Dashboard")
        title.setObjectName("ViewTitle")
        header.addWidget(title)
        header.addStretch(1)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        header.addWidget(refresh)
        start_all = QPushButton("Start all modules")
        start_all.clicked.connect(self._start_all)
        header.addWidget(start_all)
        layout.addLayout(header)

        cards = QHBoxLayout()
        cards.setSpacing(8)
        self.card_modules = Card("Modules ready", gold=True)
        self.card_findings = Card("Findings")
        self.card_severe = Card("Critical / high")
        self.card_assets = Card("Assets")
        self.card_investigations = Card("Investigations")
        self.card_reports = Card("Reports")
        for card in (
            self.card_modules,
            self.card_findings,
            self.card_severe,
            self.card_assets,
            self.card_investigations,
            self.card_reports,
        ):
            cards.addWidget(card)
        layout.addLayout(cards)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(section_label("Modules"))
        self.modules_table = make_table(
            ["Module", "Kind", "State", "Version", "Operations", "Entry point"], stretch_column=4
        )
        self.modules_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.modules_table.setColumnWidth(0, 110)
        self.modules_table.setColumnWidth(1, 70)
        self.modules_table.setColumnWidth(2, 90)
        self.modules_table.setColumnWidth(3, 110)
        self.modules_table.setColumnWidth(5, 260)
        left_layout.addWidget(self.modules_table, 1)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(section_label("Recent activity"))
        self.events_table = make_table(["Time", "Type", "Source", "Message"], stretch_column=3)
        self.events_table.setColumnWidth(0, 74)
        self.events_table.setColumnWidth(1, 140)
        self.events_table.setColumnWidth(2, 130)
        right_layout.addWidget(self.events_table, 1)
        splitter.addWidget(right)
        splitter.setSizes([760, 520])
        layout.addWidget(splitter, 1)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("Muted")
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)

    def refresh(self) -> None:
        if not self._built:
            return
        infos = self.app.module_infos()
        ready = sum(1 for info in infos if info.state in ("ready", "running"))
        self.card_modules.set_value(f"{ready} / {len(infos)}")

        inv_id = self.main.active_investigation_id()
        findings = self.app.services.findings.list(inv_id) if inv_id else []
        assets = self.app.services.assets.list(inv_id) if inv_id else []
        severe = sum(1 for f in findings if f.severity.value in ("critical", "high"))
        self.card_findings.set_value(str(len(findings)))
        self.card_severe.set_value(str(severe))
        self.card_assets.set_value(str(len(assets)))
        self.card_investigations.set_value(str(len(self.app.services.investigations.list())))
        self.card_reports.set_value(str(len(self.app.services.reports.list(inv_id) if inv_id else [])))

        self.modules_table.setRowCount(0)
        for row, info in enumerate(infos):
            self.modules_table.insertRow(row)
            state_color = {
                "ready": theme.GREEN,
                "running": theme.GOLD,
                "error": theme.RED,
                "unavailable": theme.ORANGE,
                "stopped": theme.MUTED,
            }.get(info.state, theme.MUTED)
            values = [
                info.title,
                info.kind,
                info.state,
                info.version or "—",
                ", ".join(info.operations) or "—",
                info.entry_point,
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if col == 2:
                    cell.setForeground(QColor(state_color))
                if col == 5:
                    cell.setToolTip(info.description)
                self.modules_table.setItem(row, col, cell)
            self.modules_table.setRowHeight(row, 24)

        events = [
            event
            for event in self.app.bus.recent(300)
            if event.type not in ("log", "module.output")
        ][-70:]
        events.reverse()
        self.events_table.setRowCount(0)
        for row, event in enumerate(events):
            self.events_table.insertRow(row)
            stamp = event.ts.split("T")[-1].rstrip("Z") if "T" in event.ts else event.ts
            level_color = {
                "error": theme.RED,
                "warning": theme.YELLOW,
            }.get(event.level, theme.MUTED)
            for col, value in enumerate([stamp, event.type, event.source, event.message]):
                cell = QTableWidgetItem(str(value))
                if col == 0:
                    cell.setForeground(QColor(level_color))
                cell.setToolTip(str(value))
                self.events_table.setItem(row, col, cell)
            self.events_table.setRowHeight(row, 22)

        investigation = self.app.services.investigations.get(inv_id) if inv_id else None
        self.summary_label.setText(
            f"Active investigation: {investigation.name if investigation else 'none'} · "
            f"Workspace: {self.app.home} · Schema v{self.app.workspace.schema_version()} · "
            f"Shortcuts: Ctrl+1…9 switch views · F5 refresh · Ctrl+I inspector · Ctrl+Shift+T terminal"
        )

    def _start_all(self) -> None:
        self.main.show_message("Starting all modules…")

        def work() -> dict[str, str]:
            return self.app.start_modules()

        self.main.run_async(work, self._after_start, label="start modules")

    def _after_start(self, errors: dict[str, str]) -> None:
        if errors:
            for name, error in errors.items():
                self.main.terminal.append("warning", "modules", f"{name}: {error}")
        else:
            self.main.show_message("All modules are ready.")
        self.refresh()
