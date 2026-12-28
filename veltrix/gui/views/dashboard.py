"""Dashboard: module status, shared-data counters and recent activity."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from veltrix.gui import theme
from veltrix.gui.views.base import BaseView, make_table
from veltrix.gui.widgets import Card, header_block, section_label

__all__ = ["DashboardView"]


class DashboardView(BaseView):
    key = "dashboard"
    title = "Dashboard"

    def build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.addWidget(
            header_block(
                "Dashboard",
                "Unified security posture across AURORA, NETFORGE, AD-Audit, PrivAudit and NEXUS.",
            )
        )
        header.addStretch(1)
        refresh = QPushButton("Refresh")
        refresh.setToolTip("Reload all counters and tables (F5)")
        refresh.clicked.connect(self.refresh)
        header.addWidget(refresh)
        start_all = QPushButton("Start all modules")
        start_all.setObjectName("Primary")
        start_all.clicked.connect(self._start_all)
        header.addWidget(start_all)
        layout.addLayout(header)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.card_modules = Card("Modules ready", gold=True)
        self.card_findings = Card("Findings", accent=theme.CYAN)
        self.card_severe = Card("Critical / high", accent=theme.RED)
        self.card_severe.value.setStyleSheet(f"color: {theme.RED};")
        self.card_assets = Card("Assets", accent=theme.GREEN)
        self.card_investigations = Card("Investigations", accent=theme.VIOLET)
        self.card_reports = Card("Reports", accent=theme.GOLD)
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

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)
        left_layout.addWidget(section_label("Modules"))
        self.modules_table = make_table(
            ["Module", "Kind", "State", "Version", "Operations", "Entry point"], stretch_column=5
        )
        self.modules_table.setColumnWidth(0, 104)
        self.modules_table.setColumnWidth(1, 88)
        self.modules_table.setColumnWidth(2, 96)
        self.modules_table.setColumnWidth(3, 104)
        self.modules_table.setColumnWidth(4, 185)
        left_layout.addWidget(self.modules_table, 1)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)
        right_layout.addWidget(section_label("Recent activity"))
        self.events_table = make_table(["Time", "Type", "Source", "Message"], stretch_column=3)
        self.events_table.setColumnWidth(0, 92)
        self.events_table.setColumnWidth(1, 170)
        self.events_table.setColumnWidth(2, 150)
        right_layout.addWidget(self.events_table, 1)
        splitter.addWidget(right)
        splitter.setSizes([230, 400])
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
                f"● {info.state}",
                info.version or "—",
                ", ".join(info.operations) or "—",
                info.entry_point,
            ]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if col == 2:
                    cell.setForeground(QColor(state_color))
                if col == 0:
                    cell.setForeground(QColor(theme.GOLD_BRIGHT if info.state in ("ready", "running") else theme.TEXT))
                if col == 5:
                    cell.setForeground(QColor(theme.MUTED))
                    cell.setToolTip(info.description)
                self.modules_table.setItem(row, col, cell)
            self.modules_table.setRowHeight(row, 30)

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
            stamp = stamp.split(".")[0]
            level_color = {
                "error": theme.RED,
                "warning": theme.YELLOW,
            }.get(event.level, theme.MUTED)
            for col, value in enumerate([stamp, event.type, event.source, event.message]):
                cell = QTableWidgetItem(str(value))
                if col == 0:
                    cell.setForeground(QColor(level_color))
                if col == 2:
                    cell.setForeground(QColor(theme.GOLD_SOFT))
                cell.setToolTip(str(value))
                self.events_table.setItem(row, col, cell)
            self.events_table.setRowHeight(row, 26)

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
