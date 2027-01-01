"""Base class and shared table helpers for workspace views."""

from __future__ import annotations

from typing import Any, Callable, Iterable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from veltrix.core.schemas import Finding
from veltrix.gui import theme

__all__ = ["BaseView", "make_table", "select_finding"]


class BaseView(QWidget):
    """One workspace screen. Views build lazily on first activation."""

    key: str = ""
    title: str = ""

    def __init__(self, main: Any) -> None:
        super().__init__(main)
        self.main = main
        self.app = main.app
        self._built = False

    def ensure_built(self) -> None:
        if not self._built:
            self.build()
            self._built = True

    def build(self) -> None:  # pragma: no cover - overridden by every view
        pass

    def refresh(self) -> None:
        pass

    def on_activated(self) -> None:
        """Called when the view becomes visible (theme hooks use this)."""

    def on_deactivated(self) -> None:
        """Called before another view becomes visible."""

    def shutdown_embedded(self) -> None:
        """Release embedded engine widgets on application shutdown."""


def make_table(headers: list[str], stretch_column: int | None = None) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels([header.upper() for header in headers])
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(28)
    table.setShowGrid(False)
    table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(False)
    table.setShowGrid(False)
    table.setWordWrap(False)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    if stretch_column is not None:
        header.setSectionResizeMode(stretch_column, QHeaderView.ResizeMode.Stretch)
    else:
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
    return table


def populate_findings(
    table: QTableWidget,
    findings: Iterable[Finding],
    *,
    columns: list[str] | None = None,
    asset_names: dict[str, str] | None = None,
) -> list[Finding]:
    """Fill *table* with findings and return the row order."""

    items = list(findings)
    columns = columns or ["Severity", "Module", "Title", "Asset", "Claim", "Confidence"]
    table.setRowCount(0)
    for row, finding in enumerate(items):
        table.insertRow(row)
        values = [c.lower() for c in columns]
        cells: dict[str, str] = {
            "severity": finding.severity.value.upper(),
            "module": finding.module,
            "title": finding.title,
            "asset": (asset_names or {}).get(finding.asset_ref or "", finding.asset_ref or ""),
            "claim": finding.provenance.claim_type.value,
            "confidence": f"{finding.confidence:.2f}",
            "native": finding.native_id,
            "category": str(finding.attributes.get("category", "")),
            "timestamp": finding.timestamp,
        }
        for col, key in enumerate(values):
            cell = QTableWidgetItem(cells.get(key, ""))
            cell.setData(Qt.ItemDataRole.UserRole, finding.id)
            if key == "severity":
                cell.setForeground(QColor(theme.severity_color(finding.severity.value)))
            elif key == "claim":
                cell.setForeground(QColor(theme.MUTED))
            elif key == "title":
                cell.setToolTip(finding.description[:1200])
            table.setItem(row, col, cell)
        table.setRowHeight(row, 28)
    return items


def select_finding(
    main_window: Any,
    table: QTableWidget,
    findings: list[Finding] | Callable[[], list[Finding]],
) -> None:
    """Connect row selection of a findings table to the inspector.

    Views replace ``self.findings`` on every refresh, so pass a callable that
    returns the current list (``lambda: self.findings``), not the list object
    that existed when the table was built.
    """

    def _handle() -> None:
        rows = table.selectionModel().selectedRows() if table.selectionModel() else []
        if not rows:
            return
        row = rows[0].row()
        items = findings() if callable(findings) else findings
        if 0 <= row < len(items):
            main_window.inspect_finding(items[row])

    table.itemSelectionChanged.connect(_handle)
