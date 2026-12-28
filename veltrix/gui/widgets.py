"""Reusable interface widgets: sidebar, terminal panel, inspector, graph canvas."""

from __future__ import annotations

import html
import math
from datetime import datetime
from typing import Any, Callable, Iterable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QGraphicsLineItem,
)

from veltrix import __version__
from veltrix.core.schemas import Finding
from veltrix.gui import theme

__all__ = [
    "Sidebar",
    "TerminalPanel",
    "InspectorPanel",
    "GraphCanvas",
    "Card",
    "section_label",
    "header_block",
]


# -- painted iconography --------------------------------------------------


def _paint_nav_icon(key: str, color: str) -> QPixmap:
    """Draw a small line icon for a navigation entry."""

    pixmap = QPixmap(36, 36)
    pixmap.setDevicePixelRatio(2.0)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color), 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    accent = QColor(color)
    if key == "dashboard":
        for x, y in ((4, 4), (10.5, 4), (4, 10.5), (10.5, 10.5)):
            painter.drawRoundedRect(QRectF(x, y, 4.5, 4.5), 1.0, 1.0)
    elif key == "aurora":
        painter.drawEllipse(QPointF(9.5, 9.5), 6.0, 6.0)
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(9.5, 9.5), 1.6, 1.6)
    elif key == "netforge":
        nodes = [QPointF(4.5, 14.5), QPointF(9.5, 4.5), QPointF(14.5, 14.5)]
        painter.drawLine(nodes[0], nodes[1])
        painter.drawLine(nodes[1], nodes[2])
        painter.drawLine(nodes[0], nodes[2])
        painter.setBrush(accent)
        for node in nodes:
            painter.drawEllipse(node, 1.9, 1.9)
    elif key == "adaudit":
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(9.5, 3.0),
                    QPointF(15.5, 6.2),
                    QPointF(15.5, 11.2),
                    QPointF(9.5, 16.0),
                    QPointF(3.5, 11.2),
                    QPointF(3.5, 6.2),
                ]
            )
        )
        painter.drawLine(QPointF(7.0, 9.2), QPointF(12.0, 9.2))
    elif key == "privesc":
        painter.drawEllipse(QPointF(6.8, 6.8), 3.6, 3.6)
        painter.drawLine(QPointF(9.4, 9.4), QPointF(15.5, 15.5))
        painter.drawLine(QPointF(12.6, 12.6), QPointF(14.4, 10.8))
        painter.drawLine(QPointF(14.3, 14.3), QPointF(16.0, 12.6))
    elif key == "nexus":
        points = [
            QPointF(
                9.5 + 6.4 * math.cos(math.radians(60 * i - 90)),
                9.5 + 6.4 * math.sin(math.radians(60 * i - 90)),
            )
            for i in range(6)
        ]
        painter.drawPolygon(QPolygonF(points))
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(9.5, 9.5), 1.5, 1.5)
    elif key == "investigations":
        path = QPainterPath()
        path.moveTo(3.5, 5.5)
        path.lineTo(8.0, 5.5)
        path.lineTo(9.8, 7.4)
        path.lineTo(15.5, 7.4)
        path.lineTo(15.5, 14.5)
        path.lineTo(3.5, 14.5)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(6.0, 10.8), QPointF(13.0, 10.8))
    elif key == "reports":
        painter.drawRoundedRect(QRectF(4.5, 3.0, 10.0, 13.0), 1.6, 1.6)
        for y in (6.8, 9.5, 12.2):
            painter.drawLine(QPointF(7.0, y), QPointF(12.0, y))
    elif key == "settings":
        painter.drawEllipse(QPointF(9.5, 9.5), 3.0, 3.0)
        for step in range(8):
            angle = math.radians(45 * step)
            painter.drawLine(
                QPointF(9.5 + 4.8 * math.cos(angle), 9.5 + 4.8 * math.sin(angle)),
                QPointF(9.5 + 6.6 * math.cos(angle), 9.5 + 6.6 * math.sin(angle)),
            )
    painter.end()
    return pixmap


def _nav_icon(key: str) -> QIcon:
    icon = QIcon()
    icon.addPixmap(_paint_nav_icon(key, "#929bAB"), QIcon.Mode.Normal, QIcon.State.Off)
    icon.addPixmap(_paint_nav_icon(key, "#eef0f4"), QIcon.Mode.Active, QIcon.State.Off)
    icon.addPixmap(_paint_nav_icon(key, theme.GOLD_BRIGHT), QIcon.Mode.Selected, QIcon.State.Off)
    icon.addPixmap(_paint_nav_icon(key, theme.GOLD_BRIGHT), QIcon.Mode.Normal, QIcon.State.On)
    return icon


def _brand_pixmap() -> QPixmap:
    """Rounded gold emblem with the VELTRIX mark."""

    pixmap = QPixmap(72, 72)
    pixmap.setDevicePixelRatio(2.0)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    gradient = QLinearGradient(0, 2, 34, 34)
    gradient.setColorAt(0.0, QColor("#ffd97a"))
    gradient.setColorAt(0.55, QColor(theme.GOLD))
    gradient.setColorAt(1.0, QColor("#b07c14"))
    painter.setBrush(QBrush(gradient))
    painter.setPen(QPen(QColor("#ffe3a1"), 0.8))
    painter.drawRoundedRect(QRectF(2, 2, 32, 32), 9, 9)
    font = QFont("DejaVu Sans")
    font.setPixelSize(20)
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor("#171204"))
    painter.drawText(QRectF(2, 1, 32, 34), Qt.AlignmentFlag.AlignCenter, "V")
    painter.end()
    return pixmap


class Sidebar(QWidget):
    """Persistent left navigation."""

    navigated = Signal(str)

    def __init__(self, entries: list[tuple[str, str]], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(224)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        brand_row = QWidget()
        brand_layout = QHBoxLayout(brand_row)
        brand_layout.setContentsMargins(14, 16, 12, 12)
        brand_layout.setSpacing(10)
        emblem = QLabel()
        emblem.setPixmap(_brand_pixmap())
        emblem.setFixedSize(36, 36)
        brand_layout.addWidget(emblem)
        brand_text = QVBoxLayout()
        brand_text.setContentsMargins(0, 0, 0, 0)
        brand_text.setSpacing(1)
        brand = QLabel("VELTRIX")
        brand.setObjectName("Brand")
        brand_text.addWidget(brand)
        sub = QLabel("ISE · WORKSPACE")
        sub.setObjectName("BrandSub")
        brand_text.addWidget(sub)
        brand_layout.addLayout(brand_text)
        brand_layout.addStretch(1)
        layout.addWidget(brand_row)

        self.list = QListWidget()
        self.list.setObjectName("Sidebar")
        self.list.setFrameShape(QListWidget.Shape.NoFrame)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setIconSize(QSize(18, 18))
        for key, label in entries:
            item = QListWidgetItem(_nav_icon(key), label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setToolTip(label)
            self.list.addItem(item)
        layout.addWidget(self.list, 1)

        footer = QWidget()
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(16, 10, 14, 12)
        footer_layout.setSpacing(3)
        mark = QLabel("● LOCAL WORKSPACE")
        mark.setStyleSheet(f"color: {theme.GREEN}; font-size: 10px; font-weight: 700; letter-spacing: 1px;")
        footer_layout.addWidget(mark)
        version = QLabel(f"v{__version__} · offline · auditable")
        version.setObjectName("BrandFoot")
        footer_layout.addWidget(version)
        layout.addWidget(footer)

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


_LEVEL_COLORS = {
    "error": theme.RED,
    "critical": theme.RED,
    "warning": theme.YELLOW,
    "warn": theme.YELLOW,
    "info": theme.CYAN,
    "debug": theme.DIM,
}


class TerminalPanel(QWidget):
    """Bottom output panel fed by the event bus (read-only, coloured levels)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setStyleSheet(
            f"background: {theme.PANEL}; border: none; border-top: 1px solid {theme.BORDER};"
        )
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 5, 8, 5)
        header_layout.setSpacing(8)
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {theme.GOLD}; font-size: 9px;")
        header_layout.addWidget(dot)
        title = QLabel("OUTPUT / TERMINAL")
        title.setObjectName("CardTitle")
        header_layout.addWidget(title)
        header_layout.addStretch(1)
        clear = QPushButton("Clear")
        clear.setObjectName("Ghost")
        clear.setCursor(Qt.CursorShape.PointingHandCursor)
        clear.clicked.connect(self.clear)
        header_layout.addWidget(clear)
        layout.addWidget(header)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setFrameShape(QFrame.Shape.NoFrame)
        self.output.document().setMaximumBlockCount(4000)
        self.output.setStyleSheet(
            f"QTextEdit {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #0a0d12, stop:1 {theme.BG});"
            " border: none; padding: 6px 10px; color: #cdd3dd;"
            " font-family: 'DejaVu Sans Mono', 'Noto Sans Mono', monospace; font-size: 11px;"
            " selection-background-color: #4a3a12; }"
        )
        layout.addWidget(self.output)
        self.setMinimumHeight(96)

    def clear(self) -> None:
        self.output.clear()

    def append(self, level: str, source: str, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        level_key = str(level).lower()
        level_color = _LEVEL_COLORS.get(level_key, theme.MUTED)
        level_text = html.escape(f"{level_key.upper():<7}")
        for line in str(message).splitlines() or [""]:
            safe_source = html.escape(str(source))
            safe_line = html.escape(line)
            self.output.append(
                f"<span style='color:{theme.DIM}'>{stamp}</span>"
                f"&nbsp;<span style='color:{level_color};font-weight:700'>{level_text.replace(' ', '&nbsp;')}</span>"
                f"&nbsp;<span style='color:{theme.GOLD_SOFT};font-weight:700'>{safe_source}</span>"
                f"&nbsp;<span style='color:#cdd3dd'>{safe_line}</span>"
            )


class InspectorPanel(QWidget):
    """Context-sensitive right-side inspector."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(300)
        self.setMaximumWidth(440)
        self.setObjectName("InspectorPanel")
        self.setStyleSheet(
            f"QWidget#InspectorPanel {{ background: {theme.PANEL}; border-left: 1px solid {theme.BORDER}; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setStyleSheet(
            f"background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #141924, stop:1 {theme.PANEL});"
            f" border: none; border-bottom: 1px solid {theme.BORDER};"
        )
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 9, 10, 9)
        title = QLabel("INSPECTOR")
        title.setObjectName("CardTitle")
        header_layout.addWidget(title)
        header_layout.addStretch(1)
        hint = QLabel("Ctrl+I")
        hint.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 9px; border: 1px solid {theme.BORDER};"
            f" border-radius: 4px; padding: 1px 5px; background: #0c0f15;"
        )
        header_layout.addWidget(hint)
        layout.addWidget(header)

        self.body = QTextBrowser()
        self.body.setOpenExternalLinks(False)
        self.body.setFrameShape(QFrame.Shape.NoFrame)
        self.body.setStyleSheet(
            f"QTextBrowser {{ background: transparent; border: none; padding: 12px 14px; font-size: 12px; }}"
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
            f"<div style='color:{theme.TEXT};font-size:15px;font-weight:700'>{safe_title}</div>"
            f"<div style='color:{theme.MUTED};margin-top:10px;line-height:1.55;font-size:12px'>{safe_body}</div>"
        )

    def show_html(self, content: str) -> None:
        self.body.setHtml(content)

    def show_finding(self, finding: Finding, evidence: Iterable[Any] | None = None, asset_name: str = "") -> None:
        severity = finding.severity.value
        color = theme.severity_color(severity)
        rows: list[str] = []
        rows.append(
            f"<span style='color:{color};background-color:#171b24;border:1px solid {color};"
            f"font-size:10px;font-weight:700;letter-spacing:1.2px'>&nbsp;{html.escape(severity.upper())}&nbsp;</span>"
            f"<span style='color:{theme.MUTED};font-size:10px;font-weight:700;letter-spacing:1.2px'>"
            f"&nbsp;&nbsp;{html.escape(finding.module.upper())}</span>"
        )
        rows.append(
            f"<div style='color:{theme.TEXT};font-size:16px;font-weight:700;margin-top:10px;line-height:1.3'>"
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
            "<table style='margin-top:12px;width:100%;border-collapse:collapse'>"
            + "".join(
                f"<tr><td style='color:{theme.DIM};padding:3px 10px 3px 0;white-space:nowrap;font-size:11px;"
                f"border-bottom:1px solid #1a2029'>{html.escape(k)}</td>"
                f"<td style='color:{theme.TEXT};padding:3px 0;font-size:11px;border-bottom:1px solid #1a2029'>"
                f"{html.escape(str(v))}</td></tr>"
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
                f"<div style='color:{theme.GOLD};margin-top:14px;font-size:10px;font-weight:700;"
                f"letter-spacing:1.4px'>EVIDENCE ({len(items)})</div>"
            )
            for item in items[:8]:
                ok = "valid" if item.verify() else "INVALID"
                rows.append(
                    f"<div style='margin-top:7px;background-color:#11161e;border:1px solid {theme.BORDER};"
                    f"padding:6px 8px;color:{theme.MUTED};font-size:11px'>"
                    f"<b style='color:{theme.TEXT}'>{html.escape(item.description or item.kind)}</b><br>"
                    f"{html.escape(item.content[:500])}<br>"
                    f"<span style='color:{theme.GOLD_SOFT}'>sha256 {html.escape(item.content_sha256[:16])}… ({ok})</span></div>"
                )
        self.body.setHtml("".join(rows))

    @staticmethod
    def _section(title: str, text: str) -> str:
        return (
            f"<div style='color:{theme.GOLD};margin-top:14px;font-size:10px;font-weight:700;"
            f"letter-spacing:1.4px;border-bottom:1px solid {theme.BORDER};padding-bottom:3px'>{title}</div>"
            f"<div style='color:{theme.TEXT};margin-top:5px;line-height:1.55;font-size:12px'>"
            f"{html.escape(text).replace(chr(10), '<br>')}</div>"
        )


class Card(QWidget):
    """Statistic card with a coloured accent bar and gradient panel."""

    def __init__(
        self,
        title: str,
        value: str = "—",
        gold: bool = False,
        accent: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        frame = QFrame()
        frame.setObjectName("Card")
        frame.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._accent = accent or (theme.GOLD if gold else theme.BORDER_STRONG)

        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)
        strip = QFrame()
        strip.setFixedHeight(3)
        strip.setStyleSheet(
            f"background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {self._accent},"
            f" stop:1 transparent); border: none; border-top-left-radius: 10px; border-top-right-radius: 10px;"
        )
        frame_layout.addWidget(strip)

        body = QVBoxLayout()
        body.setContentsMargins(14, 10, 14, 12)
        body.setSpacing(2)
        self.title = QLabel(title.upper())
        self.title.setObjectName("CardTitle")
        body.addWidget(self.title)
        self.value = QLabel(value)
        self.value.setObjectName("CardValueGold" if gold else "CardValue")
        body.addWidget(self.value)
        frame_layout.addLayout(body)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)

    def set_value(self, value: str) -> None:
        self.value.setText(value)


def section_label(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setObjectName("SectionLabel")
    return label


def header_block(title: str, subtitle: str = "") -> QWidget:
    """View heading: large title with an optional subtitle line."""

    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(1)
    title_label = QLabel(title)
    title_label.setObjectName("ViewTitle")
    layout.addWidget(title_label)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("ViewSub")
        layout.addWidget(sub)
    return holder


class GraphCanvas(QGraphicsView):
    """Graph viewer for NEXUS results (QGraphicsView; layout via NetworkX)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setBackgroundBrush(QBrush(QColor(theme.BG)))
        self.setStyleSheet(f"QGraphicsView {{ border: 1px solid {theme.BORDER}; border-radius: 9px; }}")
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
            color = theme.GOLD_SOFT if label == "affects" else "#2c3646"
            pen = QPen(QColor(color), 1.2)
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
            width, height = (172, 42) if kind == "asset" else (212, 54)
            accent = (
                theme.severity_color(str(node.get("severity", "")))
                if kind == "finding"
                else "#4b5b70"
            )
            path = QPainterPath()
            path.addRoundedRect(QRectF(-width / 2, -height / 2, width, height), 8, 8)
            rect = QGraphicsPathItem(path)
            rect.setPos(x, y)
            fill = QLinearGradient(0, -height / 2, 0, height / 2)
            if kind == "asset":
                fill.setColorAt(0.0, QColor("#18202b"))
                fill.setColorAt(1.0, QColor("#10161f"))
            else:
                fill.setColorAt(0.0, QColor("#1d2634"))
                fill.setColorAt(1.0, QColor("#131a25"))
            rect.setBrush(QBrush(fill))
            rect.setPen(QPen(QColor(accent), 1.1))
            rect.setZValue(2)
            rect.setToolTip(
                html.escape(
                    f"{node.get('label', '')}\nCategory: {node.get('category', '')}\n"
                    f"Module: {node.get('module', '')} · claim: {node.get('claim_type', '')}\n"
                    f"{node.get('provenance', '')}\n{node.get('detail', '')}"
                )
            )
            self._scene.addItem(rect)

            bar = QGraphicsPathItem(rect)
            bar_path = QPainterPath()
            bar_path.addRoundedRect(QRectF(-width / 2 + 1.2, -height / 2 + 5, 3.2, height - 10), 1.6, 1.6)
            bar.setPath(bar_path)
            bar.setBrush(QBrush(QColor(accent)))
            bar.setPen(QPen(Qt.PenStyle.NoPen))
            bar.setZValue(2.5)

            label_item = QGraphicsSimpleTextItem(_elide(str(node.get("label", "")), 27), rect)
            font = QFont()
            font.setPointSizeF(7.6)
            font.setBold(kind == "finding")
            label_item.setFont(font)
            label_item.setBrush(QColor(theme.TEXT if kind == "finding" else "#b9c2d0"))
            label_item.setPos(-width / 2 + 11, -height / 2 + 6)
            sub_item = QGraphicsSimpleTextItem(
                f"{node.get('module', '')} · {node.get('claim_type', '')}", rect
            )
            sub_font = QFont()
            sub_font.setPointSizeF(6.3)
            sub_item.setFont(sub_font)
            sub_item.setBrush(QColor(theme.MUTED))
            sub_item.setPos(-width / 2 + 11, -height / 2 + 8 + 15)
        bounds = self._scene.itemsBoundingRect().adjusted(-50, -50, 50, 50)
        self._scene.setSceneRect(bounds)
        self._has_graph = True
        self.resetTransform()
        self.fitInView(bounds, Qt.AspectRatioMode.KeepAspectRatio)

    @staticmethod
    def _layout(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> dict[str, tuple[float, float]]:
        ids = [str(node["id"]) for node in nodes]
        try:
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
