"""AD-Audit view: offline Active Directory privilege-path analysis."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from veltrix.core import engines
from veltrix.gui.views.base import BaseView, make_table, populate_findings, select_finding
from veltrix.gui.widgets import header_block

__all__ = ["AdAuditView"]


class AdAuditView(BaseView):
    key = "adaudit"
    title = "AD-Audit"

    def build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.addWidget(
            header_block(
                "AD-Audit",
                "Read-only Active Directory privilege-path analysis of collected data",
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
        row1.addWidget(QLabel("Dataset"))
        self.input = QLineEdit()
        self.input.setPlaceholderText("BloodHound/SharpHound ZIP, directory or JSON export (or AD-Audit native JSON)")
        row1.addWidget(self.input, 1)
        browse_file = QPushButton("File…")
        browse_file.clicked.connect(self._browse_file)
        row1.addWidget(browse_file)
        browse_dir = QPushButton("Folder…")
        browse_dir.clicked.connect(self._browse_dir)
        row1.addWidget(browse_dir)
        example = QPushButton("Bundled example")
        example.clicked.connect(self._use_example)
        row1.addWidget(example)
        panel_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Max depth"))
        self.max_depth = QSpinBox()
        self.max_depth.setRange(1, 20)
        self.max_depth.setValue(6)
        row2.addWidget(self.max_depth)
        row2.addWidget(QLabel("Max paths"))
        self.max_paths = QSpinBox()
        self.max_paths.setRange(1, 1000)
        self.max_paths.setValue(50)
        row2.addWidget(self.max_paths)
        row2.addWidget(QLabel("Start principals"))
        self.starts = QLineEdit()
        self.starts.setPlaceholderText("optional, comma separated (DOMAIN\\user)")
        row2.addWidget(self.starts, 1)
        row2.addWidget(QLabel("Extra targets"))
        self.targets = QLineEdit()
        self.targets.setPlaceholderText("optional")
        row2.addWidget(self.targets, 1)
        self.verbose = QCheckBox("Include INFO findings")
        row2.addWidget(self.verbose)
        panel_layout.addLayout(row2)

        row3 = QHBoxLayout()
        self.status = QLabel("No analysis has been run in this session.")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        row3.addWidget(self.status, 1)
        self.run_button = QPushButton("Analyse dataset")
        self.run_button.setObjectName("Primary")
        self.run_button.clicked.connect(self._run)
        row3.addWidget(self.run_button)
        self.nexus_button = QPushButton("Visualize with NEXUS")
        self.nexus_button.clicked.connect(self.main.visualize_with_nexus)
        row3.addWidget(self.nexus_button)
        panel_layout.addLayout(row3)
        layout.addWidget(panel)

        self.table = make_table(
            ["Severity", "Category", "Title", "Asset", "Confidence", "Claim"], stretch_column=2
        )
        self.table.setColumnWidth(0, 80)
        self.table.setColumnWidth(1, 130)
        self.table.setColumnWidth(3, 250)
        self.table.setColumnWidth(4, 80)
        self.table.setColumnWidth(5, 80)
        layout.addWidget(self.table, 1)

        self.findings = []
        select_finding(self.main, self.table, lambda: self.findings)

    def refresh(self) -> None:
        if not self._built:
            return
        inv_id = self.main.active_investigation_id()
        self.findings = self.app.services.findings.list(inv_id, module="adaudit")
        assets = {a.id: a.name for a in self.app.services.assets.list(inv_id, module="adaudit")}
        populate_findings(
            self.table,
            self.findings,
            columns=["severity", "category", "title", "asset", "confidence", "claim"],
            asset_names=assets,
        )
        if self.findings and self.status.text().startswith("No analysis"):
            self.status.setText(
                f"{len(self.findings)} AD-Audit finding(s) in the active investigation."
            )

    def _set_input(self, path: str) -> None:
        self.input.setText(path)
        try:
            self.app.permissions.grant_read_root(path)
        except Exception as exc:  # noqa: BLE001 - missing path
            self.main.show_message(str(exc), "warning")

    def _browse_file(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self, "Choose AD dataset", "", "Directory exports (*.zip *.json);;All files (*)"
        )
        if path:
            self._set_input(path)

    def _browse_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose AD export directory")
        if path:
            self._set_input(path)

    def _use_example(self) -> None:
        self._set_input(str(engines.engine_dir("AD-Audit") / "examples" / "corp-example"))

    def _run(self) -> None:
        raw = self.input.text().strip()
        if not raw:
            self.main.show_message("Choose a dataset first.", "warning")
            return
        try:
            self.app.permissions.grant_read_root(raw)
        except Exception as exc:  # noqa: BLE001
            self.main.show_message(str(exc), "warning")
            return
        inv_id = self.main.active_investigation_id()
        params = {
            "inputs": [raw],
            "format": "auto",
            "max_depth": int(self.max_depth.value()),
            "max_paths": int(self.max_paths.value()),
            "verbose": self.verbose.isChecked(),
        }
        starts = [s.strip() for s in self.starts.text().split(",") if s.strip()]
        targets = [s.strip() for s in self.targets.text().split(",") if s.strip()]
        if starts:
            params["start"] = starts
        if targets:
            params["target"] = targets
        self.run_button.setEnabled(False)
        self.status.setText("Analysing dataset with AD-Audit…")
        self.main.run_async(
            lambda: self.app.run_module("adaudit", "analyse", params, investigation_id=inv_id),
            self._after_run,
            "AD-Audit analysis",
        )

    def _after_run(self, result) -> None:
        self.run_button.setEnabled(True)
        if result.ok:
            self.status.setText(result.summary)
            self.main.show_message(result.summary)
        else:
            self.status.setText(f"Analysis failed: {result.error}")
            self.main.terminal.append("error", "adaudit", result.error)
            self.main.inspector.show_text("AD-Audit failed", result.error)
        self.refresh()
