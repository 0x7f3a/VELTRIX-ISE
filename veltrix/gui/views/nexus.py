"""NEXUS view: shared intelligence graph plus the embedded native workspace."""

from __future__ import annotations

import html
import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from veltrix.gui import theme
from veltrix.gui.views.base import BaseView
from veltrix.gui.widgets import GraphCanvas

__all__ = ["NexusView"]


class NexusView(BaseView):
    key = "nexus"
    title = "NEXUS"

    def build(self) -> None:
        self._document: dict | None = None
        self._native: object | None = None
        self._native_failed = False
        self._running = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)

        # --- intelligence tab -------------------------------------------
        intel = QWidget()
        intel_layout = QVBoxLayout(intel)
        intel_layout.setContentsMargins(12, 10, 12, 10)
        intel_layout.setSpacing(8)
        controls = QHBoxLayout()
        title = QLabel("NEXUS intelligence")
        title.setObjectName("ViewTitle")
        controls.addWidget(title)
        self.source_label = QLabel("")
        self.source_label.setObjectName("Muted")
        controls.addWidget(self.source_label, 1)
        self.run_button = QPushButton("Run NEXUS analysis")
        self.run_button.setObjectName("Primary")
        self.run_button.clicked.connect(self.run_analysis)
        controls.addWidget(self.run_button)
        intel_layout.addLayout(controls)

        hint = QLabel(
            "Builds a NEXUS project from the active investigation's findings, assets and relationships, "
            "then runs NEXUS's DONE workflow (validation, graph statistics, explainable recommendations). "
            "Recommendations are advisory hypotheses; every correlation keeps its provenance."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        intel_layout.addWidget(hint)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.canvas = GraphCanvas()
        splitter.addWidget(self.canvas)
        self.summary_view = QTextBrowser()
        self.summary_view.setMinimumWidth(320)
        self.summary_view.setStyleSheet(
            f"background: {theme.PANEL}; border: 1px solid {theme.BORDER}; padding: 8px;"
        )
        splitter.addWidget(self.summary_view)
        splitter.setSizes([760, 430])
        intel_layout.addWidget(splitter, 1)
        self.tabs.addTab(intel, "Intelligence")

        # --- native workspace tab ---------------------------------------
        native = QWidget()
        native_layout = QVBoxLayout(native)
        native_layout.setContentsMargins(0, 0, 0, 0)
        native_layout.setSpacing(0)
        strip = QWidget()
        strip.setStyleSheet("background: #111113; border-bottom: 1px solid #26262b;")
        strip_layout = QHBoxLayout(strip)
        strip_layout.setContentsMargins(12, 6, 8, 6)
        native_title = QLabel("NEXUS")
        native_title.setObjectName("Gold")
        strip_layout.addWidget(native_title)
        native_info = QLabel(
            "native NEXUS workspace embedded · projects, graph editor, MITRE ATT&CK, catalog and reports are unchanged"
        )
        native_info.setObjectName("Muted")
        strip_layout.addWidget(native_info)
        strip_layout.addStretch(1)
        native_layout.addWidget(strip)
        self.native_holder = QWidget()
        self.native_layout = QVBoxLayout(self.native_holder)
        self.native_layout.setContentsMargins(0, 0, 0, 0)
        self.native_placeholder = QLabel("NEXUS workspace loads when this tab is opened.")
        self.native_placeholder.setObjectName("Muted")
        self.native_placeholder.setStyleSheet("padding: 24px;")
        self.native_placeholder.setWordWrap(True)
        self.native_layout.addWidget(self.native_placeholder)
        native_layout.addWidget(self.native_holder, 1)
        self.tabs.addTab(native, "NEXUS Workspace")

        layout.addWidget(self.tabs, 1)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.summary_view.setHtml(self._empty_html())

    # -- theme switching --------------------------------------------------

    def _apply_veltrix_theme(self) -> None:
        self.main.ensure_theme("veltrix")

    def _apply_nexus_theme(self) -> None:
        self.main.ensure_theme("nexus")

    def _tab_changed(self, index: int) -> None:
        if index == 1:
            self._ensure_native()
            self._apply_nexus_theme()
        else:
            self._apply_veltrix_theme()

    def on_activated(self) -> None:
        if self.tabs.currentIndex() == 1:
            self._ensure_native()
            self._apply_nexus_theme()
        else:
            self._apply_veltrix_theme()
        self.refresh()

    # -- native embedding -------------------------------------------------

    def _ensure_native(self) -> None:
        if self._native is not None or self._native_failed:
            return
        try:
            adapter = self.app.modules.adapter("nexus")
            widget = adapter.create_gui_widget(QApplication.instance(), self.native_holder)
            self.native_placeholder.hide()
            self.native_layout.addWidget(widget)
            self._native = widget
            self.main.set_theme_owner("nexus")
        except Exception as exc:  # noqa: BLE001 - show the exact blocker
            self._native_failed = True
            self.native_placeholder.setText(
                "NEXUS GUI could not be embedded:\n"
                f"{type(exc).__name__}: {exc}\n\n"
                "The NEXUS intelligence engine is still available from the Intelligence tab, the CLI "
                "and the API. On Linux make sure the Qt runtime libraries are installed."
            )
            self.main.terminal.append("error", "nexus", f"GUI unavailable: {exc}")

    # -- intelligence -----------------------------------------------------

    @staticmethod
    def _empty_html() -> str:
        return (
            f"<div style='color:{theme.TEXT};font-weight:600'>No analysis loaded</div>"
            f"<div style='color:{theme.MUTED};margin-top:6px'>Run a module in the active investigation, "
            "then select <b>Run NEXUS analysis</b>.</div>"
        )

    def reset_document(self) -> None:
        """Drop the shown analysis (used when the active investigation changes)."""

        self._document = None
        if not self._built:
            return
        self.canvas.clear_graph()
        self.summary_view.setHtml(self._empty_html())
        self.refresh()

    def refresh(self) -> None:
        if not self._built:
            return
        inv_id = self.main.active_investigation_id()
        investigation = self.app.services.investigations.get(inv_id)
        findings = self.app.services.findings.list(inv_id)
        self.source_label.setText(
            f"source: {investigation.name if investigation else 'none'} · {len(findings)} finding(s)"
        )
        if self._document is None and inv_id:
            self._load_latest_report(inv_id)

    def _load_latest_report(self, inv_id: str) -> None:
        reports = [
            r for r in self.app.services.reports.list(inv_id) if r.kind == "nexus_analysis"
        ]
        if not reports:
            return
        content = self.app.services.reports.read(reports[0], 32_000_000)
        try:
            data = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            return
        if isinstance(data, dict) and data.get("document") == "veltrix-nexus-analysis":
            self._document = data
            self._render_document(data)

    def run_analysis(self) -> None:
        if not self._built:
            self.ensure_built()
        inv_id = self.main.active_investigation_id()
        findings = self.app.services.findings.list(inv_id)
        if not findings:
            self.summary_view.setHtml(
                f"<div style='color:{theme.TEXT};font-weight:600'>Nothing to analyse yet</div>"
                f"<div style='color:{theme.MUTED};margin-top:6px'>Run AURORA, NETFORGE, AD-Audit or "
                "PrivAudit in this investigation first, then run the NEXUS analysis again.</div>"
            )
            self.main.show_message("The active investigation has no findings for NEXUS.", "warning")
            return
        if self._running:
            self.main.show_message("NEXUS analysis is already running.", "warning")
            return
        self._running = True
        self.run_button.setEnabled(False)
        self.main.show_message("Running NEXUS analysis on the active investigation…")
        self.main.run_async(
            lambda: self.app.visualize_with_nexus(inv_id), self._after_analysis, "NEXUS analysis"
        )

    def _after_analysis(self, result) -> None:
        self._running = False
        self.run_button.setEnabled(True)
        if not result.ok:
            self.main.terminal.append("error", "nexus", result.error)
            self.main.inspector.show_text("NEXUS analysis failed", result.error)
            self.summary_view.setHtml(
                f"<div style='color:{theme.RED};font-weight:600'>NEXUS analysis failed</div>"
                f"<div style='color:{theme.MUTED};margin-top:6px'>{html.escape(result.error)}</div>"
            )
            return
        document = result.raw if isinstance(result.raw, dict) else {}
        self._document = document
        self._render_document(document)
        self.main.show_message(result.summary)
        self.refresh()

    def _render_document(self, document: dict) -> None:
        graph = document.get("graph", {}) if isinstance(document.get("graph"), dict) else {}
        self.canvas.set_graph(graph)
        self.summary_view.setHtml(self._summary_html(document))

    @staticmethod
    def _summary_html(document: dict) -> str:
        summary = document.get("summary", {}) if isinstance(document.get("summary"), dict) else {}
        engine = document.get("engine", {}) if isinstance(document.get("engine"), dict) else {}
        parts: list[str] = []
        parts.append(
            f"<div style='color:{theme.GOLD};font-weight:700;letter-spacing:1px;font-size:11px'>"
            f"NEXUS ANALYSIS · ADVISORY ONLY</div>"
        )
        parts.append(
            f"<div style='color:{theme.MUTED};margin-top:3px;font-size:11px'>"
            f"{html.escape(str(engine.get('engine', 'NEXUS')))} {html.escape(str(engine.get('engine_version', '')))}"
            f" · {html.escape(str(engine.get('method', '')))}"
            f" · generated {html.escape(str(document.get('generated_at', '')))}</div>"
        )
        parts.append(
            "<div style='margin-top:8px;color:%s'>"
            "Findings <b>%s</b> · Assets <b>%s</b> · Nodes <b>%s</b> · Edges <b>%s</b> · "
            "Correlations <b>%s</b> · Advisory recommendations <b>%s</b></div>"
            % (
                theme.TEXT,
                summary.get("findings", 0),
                summary.get("assets", 0),
                summary.get("nodes", 0),
                summary.get("edges", 0),
                summary.get("correlations", 0),
                summary.get("recommendations", 0),
            )
        )
        severity = summary.get("severity", {})
        if severity:
            parts.append(
                f"<div style='color:{theme.MUTED};margin-top:4px'>Severity: "
                + ", ".join(
                    f"{html.escape(str(k))} {v}" for k, v in severity.items() if v
                )
                + "</div>"
            )
        modules = summary.get("by_module", {})
        if modules:
            parts.append(
                f"<div style='color:{theme.MUTED};margin-top:2px'>Modules: "
                + ", ".join(f"{html.escape(str(k))} {v}" for k, v in sorted(modules.items()))
                + "</div>"
            )

        correlations = document.get("correlations", []) or []
        parts.append(
            f"<div style='color:{theme.GOLD};margin-top:12px;font-size:10px;letter-spacing:1px'>"
            f"CORRELATIONS ({len(correlations)})</div>"
        )
        if correlations:
            for item in correlations[:25]:
                provenance = item.get("provenance", {}) if isinstance(item, dict) else {}
                parts.append(
                    f"<div style='margin-top:5px;color:{theme.TEXT};font-size:11px'>"
                    f"<b>{html.escape(str(item.get('asset_name', '')))}</b> — "
                    f"{len(item.get('finding_ids', []))} findings across "
                    f"{html.escape(', '.join(item.get('modules', []) or []))}"
                    f"<br><span style='color:{theme.MUTED}'>{html.escape(str(provenance.get('method', '')))}"
                    f" · {html.escape(str(provenance.get('claim_type', '')))}</span></div>"
                )
        else:
            parts.append(f"<div style='color:{theme.MUTED};margin-top:4px'>No shared-asset correlations.</div>")

        timeline = document.get("timeline", []) or []
        parts.append(
            f"<div style='color:{theme.GOLD};margin-top:12px;font-size:10px;letter-spacing:1px'>"
            f"TIMELINE ({len(timeline)})</div>"
        )
        for item in timeline[:30]:
            parts.append(
                f"<div style='margin-top:3px;font-size:11px;color:{theme.MUTED}'>"
                f"{html.escape(str(item.get('timestamp', '')))} · "
                f"<span style='color:{theme.severity_color(str(item.get('severity', '')))}'>"
                f"{html.escape(str(item.get('severity', '')).upper())}</span> "
                f"{html.escape(str(item.get('module', '')))} — "
                f"<span style='color:{theme.TEXT}'>{html.escape(str(item.get('title', ''))[:110])}</span></div>"
            )

        recommendations = document.get("recommendations", []) or []
        parts.append(
            f"<div style='color:{theme.GOLD};margin-top:12px;font-size:10px;letter-spacing:1px'>"
            "ADVISORY RECOMMENDATIONS (HYPOTHESES)</div>"
        )
        shown = 0
        for node in recommendations:
            if not isinstance(node, dict):
                continue
            recs = [r for r in (node.get("recommendations") or []) if isinstance(r, dict)][:2]
            if not recs:
                continue
            shown += 1
            lines = []
            for rec in recs:
                reasons = rec.get("reasons") or []
                reason = html.escape(str(reasons[0])) if reasons else ""
                lines.append(
                    f"<span style='color:{theme.TEXT}'>{html.escape(str(rec.get('name', '')))}</span> "
                    f"<span style='color:{theme.GOLD_SOFT}'>({float(rec.get('score', 0)):.2f})</span>"
                    + (f" — <span style='color:{theme.MUTED}'>{reason}</span>" if reason else "")
                )
            parts.append(
                f"<div style='margin-top:5px;font-size:11px'>"
                f"<b style='color:{theme.TEXT}'>{html.escape(str(node.get('node_name', ''))[:110])}</b>"
                f"<br>{'<br>'.join(lines)}</div>"
            )
            if shown >= 14:
                break
        if shown == 0:
            parts.append(
                f"<div style='color:{theme.MUTED};margin-top:4px'>No recommendations above the score threshold.</div>"
            )

        validation = document.get("validation", {}) if isinstance(document.get("validation"), dict) else {}
        parts.append(
            f"<div style='color:{theme.GOLD};margin-top:12px;font-size:10px;letter-spacing:1px'>VALIDATION</div>"
            f"<div style='color:{theme.MUTED};font-size:11px;margin-top:3px'>"
            f"valid={html.escape(str(validation.get('valid')))} · errors={html.escape(str(validation.get('errors')))} · "
            f"warnings={html.escape(str(validation.get('warnings')))}</div>"
        )
        limitations = document.get("limitations", []) or []
        if limitations:
            parts.append(
                f"<div style='color:{theme.GOLD};margin-top:12px;font-size:10px;letter-spacing:1px'>LIMITATIONS</div>"
                + "".join(
                    f"<div style='color:{theme.MUTED};font-size:11px;margin-top:2px'>• {html.escape(str(item))}</div>"
                    for item in limitations[:6]
                )
            )
        return "".join(parts)

    def shutdown_embedded(self) -> None:
        if self._native is not None:
            try:
                self.app.modules.adapter("nexus").shutdown_gui_widget(self._native)
            except Exception:  # noqa: BLE001
                pass
            self._native = None
