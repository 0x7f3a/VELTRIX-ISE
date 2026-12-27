"""VELTRIX-ISE visual theme: black, gold and neutral grey.

The stylesheet is applied to the QApplication. When an embedded engine view
(NETFORGE, NEXUS workspace) is active, that engine applies its own theme
instead and VELTRIX re-applies this one when a VELTRIX view is shown again.
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "BG",
    "PANEL",
    "PANEL_ALT",
    "BORDER",
    "TEXT",
    "MUTED",
    "GOLD",
    "GOLD_SOFT",
    "SEVERITY_COLORS",
    "severity_color",
    "stylesheet",
    "apply_theme",
]

BG = "#0b0b0c"
PANEL = "#111113"
PANEL_ALT = "#17171a"
BORDER = "#26262b"
TEXT = "#e8e8ea"
MUTED = "#8e8e96"
GOLD = "#c9a227"
GOLD_SOFT = "#8a7122"
RED = "#e05a5a"
ORANGE = "#e0873f"
YELLOW = "#d4b23c"
BLUE_GREY = "#6f8fa8"
GREEN = "#5a9e6f"

SEVERITY_COLORS: dict[str, str] = {
    "critical": RED,
    "high": ORANGE,
    "medium": YELLOW,
    "low": BLUE_GREY,
    "info": MUTED,
}


def severity_color(severity: str) -> str:
    return SEVERITY_COLORS.get(str(severity).lower(), MUTED)


def stylesheet() -> str:
    return f"""
* {{
    font-family: "DejaVu Sans", "Segoe UI", "Noto Sans", sans-serif;
    font-size: 12px;
    color: {TEXT};
}}
QMainWindow, QWidget {{
    background-color: {BG};
}}
QLabel {{
    background: transparent;
}}
QLabel#Brand {{
    color: {GOLD};
    font-size: 17px;
    font-weight: 700;
    letter-spacing: 1px;
    padding: 14px 14px 0 14px;
    background: transparent;
}}
QLabel#BrandSub {{
    color: {MUTED};
    font-size: 10px;
    letter-spacing: 2px;
    padding: 0 14px 10px 14px;
    background: transparent;
}}
QLabel#ViewTitle {{
    font-size: 16px;
    font-weight: 600;
    color: {TEXT};
    padding: 4px 0 2px 0;
}}
QLabel#Muted {{
    color: {MUTED};
}}
QLabel#Gold {{
    color: {GOLD};
    font-weight: 600;
}}
QLabel#CardTitle {{
    color: {MUTED};
    font-size: 10px;
    letter-spacing: 1px;
}}
QLabel#CardValue {{
    color: {TEXT};
    font-size: 21px;
    font-weight: 600;
}}
QLabel#CardValueGold {{
    color: {GOLD};
    font-size: 21px;
    font-weight: 600;
}}
QFrame#Card {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 2px;
}}
QFrame#TopBar {{
    background-color: {PANEL};
    border-bottom: 1px solid {BORDER};
}}
QFrame#PanelHeader {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 2px;
}}
QListWidget#Sidebar {{
    background-color: {PANEL};
    border: none;
    border-right: 1px solid {BORDER};
    outline: none;
    padding-top: 4px;
}}
QListWidget#Sidebar::item {{
    color: {MUTED};
    padding: 9px 14px 9px 16px;
    border-left: 2px solid transparent;
}}
QListWidget#Sidebar::item:hover {{
    color: {TEXT};
    background-color: {PANEL_ALT};
}}
QListWidget#Sidebar::item:selected {{
    color: {GOLD};
    background-color: #1b1810;
    border-left: 2px solid {GOLD};
}}
QPushButton {{
    background-color: {PANEL_ALT};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 2px;
    padding: 5px 12px;
    min-height: 18px;
}}
QPushButton:hover {{
    border-color: {GOLD_SOFT};
    color: {GOLD};
}}
QPushButton:pressed {{
    background-color: #201c10;
}}
QPushButton:disabled {{
    color: #55555c;
    border-color: #1d1d20;
}}
QPushButton#Primary {{
    border: 1px solid {GOLD};
    color: {GOLD};
    font-weight: 600;
}}
QPushButton#Primary:hover {{
    background-color: #201c10;
}}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextBrowser, QTextEdit {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 2px;
    padding: 4px 6px;
    selection-background-color: {GOLD_SOFT};
    selection-color: {TEXT};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border-color: {GOLD_SOFT};
}}
QComboBox::drop-down {{
    border: none;
    width: 18px;
}}
QComboBox QAbstractItemView {{
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    selection-background-color: {GOLD_SOFT};
}}
QCheckBox {{
    spacing: 6px;
    background: transparent;
}}
QCheckBox::indicator {{
    width: 13px;
    height: 13px;
    border: 1px solid {BORDER};
    background: {PANEL};
}}
QCheckBox::indicator:checked {{
    background: {GOLD};
    border-color: {GOLD};
}}
QTableWidget, QTableView {{
    background-color: {PANEL};
    alternate-background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    gridline-color: #1d1d20;
    outline: none;
    selection-background-color: #1b1810;
    selection-color: {TEXT};
}}
QHeaderView::section {{
    background-color: {PANEL_ALT};
    color: {MUTED};
    border: none;
    border-bottom: 1px solid {BORDER};
    border-right: 1px solid {BORDER};
    padding: 5px 6px;
    font-size: 10px;
    letter-spacing: 0.6px;
}}
QTableCornerButton::section {{
    background-color: {PANEL_ALT};
    border: none;
    border-bottom: 1px solid {BORDER};
}}
QTabWidget::pane {{
    border: 1px solid {BORDER};
    background: {BG};
}}
QTabBar::tab {{
    background: {PANEL};
    color: {MUTED};
    border: 1px solid {BORDER};
    border-bottom: none;
    padding: 6px 14px;
}}
QTabBar::tab:selected {{
    color: {GOLD};
    background: {BG};
    border-top: 2px solid {GOLD};
}}
QSplitter::handle {{
    background-color: {BORDER};
}}
QSplitter::handle:horizontal {{
    width: 1px;
}}
QSplitter::handle:vertical {{
    height: 1px;
}}
QStatusBar {{
    background: {PANEL};
    color: {MUTED};
    border-top: 1px solid {BORDER};
}}
QStatusBar::item {{
    border: none;
}}
QScrollBar:vertical, QScrollBar:horizontal {{
    background: {BG};
    border: none;
}}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background: #2e2e34;
    border-radius: 2px;
    min-height: 20px;
    min-width: 20px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0px;
    height: 0px;
}}
QToolTip {{
    background: {PANEL_ALT};
    color: {TEXT};
    border: 1px solid {GOLD_SOFT};
    padding: 3px 5px;
}}
QMenu {{
    background: {PANEL_ALT};
    border: 1px solid {BORDER};
}}
QMenu::item:selected {{
    background: #1b1810;
    color: {GOLD};
}}
"""


def apply_theme(app: Any) -> None:
    """Apply the VELTRIX-ISE stylesheet to *app*."""

    app.setStyleSheet(stylesheet())
