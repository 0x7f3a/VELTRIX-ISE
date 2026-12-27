"""Reusable interface widgets: sidebar, terminal panel, inspector, graph canvas."""

from __future__ import annotations

import html
from datetime import datetime
from typing import Any, Callable, Iterable

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
    QGraphicsRectItem,
    QGraphicsLineItem,
)

from veltrix.core.schemas import Finding
from veltrix.gui import theme

__all__ = ["Sidebar", "TerminalPanel", "InspectorPanel", "GraphCanvas", "Card", "section_label"]


class Sidebar(QWidget):
    """Persistent left navigation."""

    navigated = Signal(str)

    def __init__(self, entries: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(206)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        brand = QLabel("VELTRIX")
        brand.setObjectName("Brand")
        layout.addWidget(brand)
        sub = QLabel("ISE · SECURITY WORKSPACE")
        sub.setObjectName("BrandSub")
        layout.addWidget(sub)
        self.list = QListWidget()
        self.list.setObjectName("Sidebar")
        self.list.setFrameShape(QListWidget.Shape.NoFrame)
        for key, label in entries:
            item = QListWidgetItem(f"{label}")
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setToolTip(label)
            self.list.addItem(item)
        layout.addWidget(self.list, 1)
        self.list.currentRowChanged.connect(self._row_changed)
        self._block = False

    def select(self, key: str) -> None:
        for row in range(self.list.count()):
            if self.list.item(row).data(Qt.ItemDataRole.UserRole) == key:
                if self.list.currentRow() != row:
                    self._block = True
                    self.list.setCurrentRow(row)
                    self._block = False
                return

    def _row_changed(self, row: int) -> None:
        if self._block or row < 0:
            return
        key = self.list.item(row).data(Qt.ItemDataRole.UserRole)
        if key:
            self.navigated.emit(str(key))


class TerminalPanel(QWidget):
    """Bottom output panel fed by the event bus (read-only)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QWidget()
        header.setStyleSheet(f"background: {theme.PANEL}; border-top: 1px solid {theme.BORDER};")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 4, 6, 4)
        title = QLabel("OUTPUT / TERMINAL")
        title.setObjectName("CardTitle")
        header_layout.addWidget(title)
        header_layout.addStretch(1)
        clear = QPushButton("Clear")
        clear.setFixedHeight(22)
        clear.clicked.connect(lambda: self.output.clear())
        header_layout.addWidget(clear)
        layout.addWidget(header)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(4000)
        self.output.setStyleSheet(
            f"background: {theme.BG}; border: none; border-top: 1px solid {theme.BORDER};"
            "font-family: 'DejaVu Sans Mono', 'Noto Sans Mono', monospace; font-size: 11px;"
        )
        layout.addWidget(self.output)
        self.setMinimumHeight(90)

    def append(self, level: str, source: str, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        text = str(message)
        for line in text.splitlines() or [""]:
            self.output.appendPlainText(f"[{stamp}] {level.upper():<7} {source}: {line}")


class InspectorPanel(QWidget):
    """Context-sensitive right-side inspector."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(280)
        self.setMaximumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QWidget()
        header.setStyleSheet(f"background: {theme.PANEL}; border-bottom: 1px solid {theme.BORDER};")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 6, 6, 6)
        title = QLabel("INSPECTOR")
        title.setObjectName("CardTitle")
        header_layout.addWidget(title)
        header_layout.addStretch(1)
        layout.addWidget(header)
        self.body = QTextBrowser()
        self.body.setOpenExternalLinks(False)
        self.body.setStyleSheet(
            f"background: {theme.PANEL}; border: none; padding: 8px; font-size: 12px;"
        )
        layout.addWidget(self.body, 1)
        self.show_text(
            "Nothing selected",
            "Select a finding or a row to inspect its details, provenance and evidence.",
        )

    def show_text(self, title: str, body: str) -> None:
        safe_title = html.escape(title)
        safe_body = html.escape(body).replace("\n", "<br>")
        self.body.setHtml(
            f"<div style='color:{theme.TEXT};font-size:13px;font-weight:600'>{safe_title}</div>"
            f"<div style='color:{theme.MUTED};margin-top:8px;line-height:1.45'>{safe_body}</div>"
        )

    def show_html(self, content: str) -> None:
        self.body.setHtml(content)

    def show_finding(self, finding: Finding, evidence: Iterable[Any] | None = None, asset_name: str = "") -> None:
        severity = finding.severity.value
        color = theme.severity_color(severity)
        rows: list[str] = []
        rows.append(
            f"<div style='color:{color};font-size:11px;font-weight:700;letter-spacing:1px'>"
            f"{html.escape(severity.upper())} · {html.escape(finding.module.upper())}</div>"
        )
        rows.append(
            f"<div style='color:{theme.TEXT};font-size:13px;font-weight:600;margin-top:4px'>"
            f"{html.escape(finding.title)}</div>"
        )
        meta = [
            ("Finding id", finding.id),
            ("Native id", finding.native_id or "—"),
            ("Claim type", finding.provenance.claim_type.value),
            ("Verification", finding.verification or "—"),
            ("Confidence", f"{finding.confidence:.2f}"),
            ("Severity", severity),
            ("Module", finding.module),
            ("Engine", f"{finding.provenance.engine or finding.module} {finding.provenance.engine_version}".strip()),
            ("Method", finding.provenance.method or "—"),
            ("Asset", asset_name or finding.asset_ref or "—"),
            ("Timestamp", finding.timestamp),
        ]
        rows.append(
            "<table style='margin-top:8px;width:100%;border-collapse:collapse'>"
            + "".join(
                f"<tr><td style='color:{theme.MUTED};padding:2px 6px 2px 0;white-space:nowrap'>{html.escape(k)}</td>"
                f"<td style='color:{theme.TEXT};padding:2px 0'>{html.escape(str(v))}</td></tr>"
                for k, v in meta
            )
            + "</table>"
        )
        if finding.description:
            rows.append(self._section("DESCRIPTION", finding.description))
        if finding.impact:
            rows.append(self._section("IMPACT", finding.impact))
        if finding.remediation:
            rows.append(self._section("REMEDIATION", finding.remediation))
        if evidence:
            items = list(evidence)
            rows.append(
                f"<div style='color:{theme.GOLD};margin-top:10px;font-size:10px;letter-spacing:1px'>EVIDENCE ({len(items)})</div>"
            )
            for item in items[:8]:
                ok = "valid" if item.verify() else "INVALID"
                rows.append(
                    f"<div style='margin-top:4px;color:{theme.MUTED};font-size:11px'>"
                    f"<b style='color:{theme.TEXT}'>{html.escape(item.description or item.kind)}</b><br>"
                    f"{html.escape(item.content[:500])}<br>"
                    f"<span style='color:{theme.GOLD_SOFT}'>sha256 {html.escape(item.content_sha256[:16])}… ({ok})</span></div>"
                )
        self.body.setHtml("".join(rows))

    @staticmethod
    def _section(title: str, text: str) -> str:
        return (
            f"<div style='color:{theme.GOLD};margin-top:10px;font-size:10px;letter-spacing:1px'>{title}</div>"
            f"<div style='color:{theme.TEXT};margin-top:3px;line-height:1.45'>{html.escape(text).replace(chr(10), '<br>')}</div>"
        )


class Card(QWidget):
    """Compact statistic card."""

    def __init__(self, title: str, value: str = "—", gold: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        from PySide6.QtWidgets import QFrame

        frame = QFrame()
        frame.setObjectName("Card")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(2)
        self.title = QLabel(title.upper())
        self.title.setObjectName("CardTitle")
        layout.addWidget(self.title)
        self.value = QLabel(value)
        self.value.setObjectName("CardValueGold" if gold else "CardValue")
        layout.addWidget(self.value)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)

    def set_value(self, value: str) -> None:
        self.value.setText(value)


def section_label(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setObjectName("CardTitle")
    return label


class GraphCanvas(QGraphicsView):
    """Graph viewer for NEXUS results (QGraphicsView; layout via NetworkX)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setBackgroundBrush(QBrush(QColor(theme.BG)))
        self.setMinimumHeight(300)
        self._has_graph = False

    def clear_graph(self) -> None:
        self._scene.clear()
        self._has_graph = False

    def set_graph(self, graph: dict[str, Any]) -> None:
        self._scene.clear()
        nodes = [n for n in graph.get("nodes", []) if isinstance(n, dict) and n.get("id")]
        edges = [e for e in graph.get("edges", []) if isinstance(e, dict)]
        if not nodes:
            self._scene.addSimpleText("No graph to display.")
            self._has_graph = False
            return
        positions = self._layout(nodes, edges)
        for edge in edges:
            source = positions.get(edge.get("source"))
            target = positions.get(edge.get("target"))
            if not source or not target:
                continue
            line = QGraphicsLineItem(source[0], source[1], target[0], target[1])
            label = str(edge.get("label", ""))
            color = theme.GOLD_SOFT if label == "affects" else "#3a3a42"
            pen = QPen(QColor(color), 1.0)
            pen.setCosmetic(True)
            line.setPen(pen)
            line.setZValue(0)
            # Provenance text comes from imported data: escape it so Qt shows
            # plain text instead of interpreting markup.
            line.setToolTip(html.escape(f"{label}\n{edge.get('provenance', '')}"))
            self._scene.addItem(line)
            if label and label != "affects":
                text = QGraphicsSimpleTextItem(label[:24], line)
                text.setBrush(QColor(theme.MUTED))
                font = QFont()
                font.setPointSizeF(6.5)
                text.setFont(font)
                text.setPos((source[0] + target[0]) / 2, (source[1] + target[1]) / 2)
                text.setZValue(1)

        for node in nodes:
            x, y = positions[node["id"]]
            kind = str(node.get("kind", "finding"))
            width, height = (176, 42) if kind == "asset" else (206, 50)
            rect = QGraphicsRectItem(QRectF(-width / 2, -height / 2, width, height))
            rect.setPos(x, y)
            accent = (
                theme.severity_color(str(node.get("severity", "")))
                if kind == "finding"
                else "#55555f"
            )
            fill = QColor("#1c1c20") if kind == "asset" else QColor(theme.PANEL_ALT)
            rect.setBrush(QBrush(fill))
            rect.setPen(QPen(QColor(accent), 1.3))
            rect.setZValue(2)
            rect.setToolTip(
                html.escape(
                    f"{node.get('label', '')}\nCategory: {node.get('category', '')}\n"
                    f"Module: {node.get('module', '')} · claim: {node.get('claim_type', '')}\n"
                    f"{node.get('provenance', '')}\n{node.get('detail', '')}"
                )
            )
            self._scene.addItem(rect)
            label_item = QGraphicsSimpleTextItem(_elide(str(node.get("label", "")), 28), rect)
            font = QFont()
            font.setPointSizeF(7.6)
            font.setBold(kind == "finding")
            label_item.setFont(font)
            label_item.setBrush(QColor(theme.TEXT if kind == "finding" else "#b9b9c0"))
            label_item.setPos(-width / 2 + 8, -height / 2 + 5)
            sub_item = QGraphicsSimpleTextItem(
                f"{node.get('module', '')} · {node.get('claim_type', '')}", rect
            )
            sub_font = QFont()
            sub_font.setPointSizeF(6.3)
            sub_item.setFont(sub_font)
            sub_item.setBrush(QColor(theme.MUTED))
            sub_item.setPos(-width / 2 + 8, -height / 2 + 6 + 15)
        bounds = self._scene.itemsBoundingRect().adjusted(-50, -50, 50, 50)
        self._scene.setSceneRect(bounds)
        self._has_graph = True
        self.resetTransform()
        self.fitInView(bounds, Qt.AspectRatioMode.KeepAspectRatio)

    @staticmethod
    def _layout(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> dict[str, tuple[float, float]]:
        ids = [str(node["id"]) for node in nodes]
        try:
            import math

            import networkx as nx

            graph = nx.Graph()
            graph.add_nodes_from(ids)
            for edge in edges:
                if edge.get("source") in ids and edge.get("target") in ids:
                    graph.add_edge(edge["source"], edge["target"])
            if len(ids) == 1:
                raw = {ids[0]: (0.0, 0.0)}
            else:
                raw = nx.spring_layout(
                    graph, seed=7, k=1.6 / math.sqrt(max(1, len(ids))), iterations=70
                )
            return {key: (float(value[0]) * 1000.0, float(value[1]) * 700.0) for key, value in raw.items()}
        except Exception:  # noqa: BLE001 - deterministic fallback layout
            import math

            count = max(1, len(ids))
            return {
                nid: (
                    math.cos(index * 2 * math.pi / count) * 420.0,
                    math.sin(index * 2 * math.pi / count) * 300.0,
                )
                for index, nid in enumerate(ids)
            }

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        if self._has_graph:
            self.fitInView(self._scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        if not self._has_graph:
            return
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)
        event.accept()


def _elide(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"
