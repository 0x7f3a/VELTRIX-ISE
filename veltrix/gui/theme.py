"""VELTRIX-ISE visual theme: graphite blacks, warm gold and cool slate.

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
    "CARD_TOP",
    "CARD_BOTTOM",
    "BORDER",
    "BORDER_STRONG",
    "TEXT",
    "MUTED",
    "DIM",
    "GOLD",
    "GOLD_BRIGHT",
    "GOLD_SOFT",
    "GOLD_GLOW",
    "SEVERITY_COLORS",
    "severity_color",
    "stylesheet",
    "apply_theme",
]

BG = "#07090c"
PANEL = "#0f1218"
PANEL_ALT = "#161b24"
CARD_TOP = "#151a23"
CARD_BOTTOM = "#0d1016"
BORDER = "#222a37"
BORDER_STRONG = "#2f3a4b"
TEXT = "#eef0f4"
MUTED = "#8b94a4"
DIM = "#5c6676"
GOLD = "#f0b429"
GOLD_BRIGHT = "#ffd166"
GOLD_SOFT = "#9a7a28"
GOLD_GLOW = "#2a2110"

RED = "#ff5d5d"
ORANGE = "#ff9442"
YELLOW = "#f2c94c"
BLUE_GREY = "#6fa8dc"
GREEN = "#5fd08a"
CYAN = "#58c4c9"
VIOLET = "#a78bfa"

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
    font-size: 13px;
    color: {TEXT};
}}
QMainWindow, QWidget {{
    background-color: {BG};
}}
QMainWindow {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #0b0e13, stop:0.55 {BG}, stop:1 #090b0f);
}}
QLabel {{
    background: transparent;
}}
QLabel#Brand {{
    color: {TEXT};
    font-size: 19px;
    font-weight: 800;
    letter-spacing: 4px;
    padding: 0 0 2px 0;
}}
QLabel#BrandSub {{
    color: {GOLD_SOFT};
    font-size: 9px;
    font-weight: 600;
    letter-spacing: 2px;
}}
QLabel#BrandFoot {{
    color: {DIM};
    font-size: 10px;
    letter-spacing: 1px;
}}
QLabel#ViewTitle {{
    font-size: 23px;
    font-weight: 700;
    color: {TEXT};
    letter-spacing: 0.2px;
}}
QLabel#ViewSub {{
    font-size: 12px;
    color: {MUTED};
    padding-top: 2px;
}}
QLabel#Muted {{
    color: {MUTED};
}}
QLabel#Gold {{
    color: {GOLD_BRIGHT};
    font-weight: 700;
    letter-spacing: 0.4px;
}}
QLabel#SectionLabel {{
    color: {GOLD};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.6px;
    padding: 2px 0 2px 8px;
    border-left: 2px solid {GOLD};
    margin: 2px 0;
}}
QLabel#CardTitle {{
    color: {MUTED};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.4px;
}}
QLabel#CardValue {{
    color: {TEXT};
    font-size: 27px;
    font-weight: 700;
}}
QLabel#CardValueGold {{
    color: {GOLD_BRIGHT};
    font-size: 27px;
    font-weight: 700;
}}
QLabel#Chip {{
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 11px;
    color: {MUTED};
    font-size: 11px;
    padding: 4px 10px;
}}
QFrame#Card {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {CARD_TOP}, stop:1 {CARD_BOTTOM});
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#Card:hover {{
    border-color: {GOLD_SOFT};
}}
QFrame#TopBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #121720, stop:1 #0c0f15);
    border-bottom: 1px solid {BORDER};
}}
QFrame#PanelHeader {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
}}
QFrame#StripBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #131822, stop:1 #0d1016);
    border-bottom: 1px solid {BORDER};
}}
QListWidget#Sidebar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #0f1219, stop:1 #0b0e13);
    border: none;
    border-right: 1px solid {BORDER};
    outline: none;
    padding: 6px 0;
}}
QListWidget#Sidebar::item {{
    color: #a7afbd;
    padding: 10px 12px 10px 12px;
    margin: 2px 10px;
    border: 1px solid transparent;
    border-radius: 7px;
}}
QListWidget#Sidebar::item:hover {{
    color: {TEXT};
    background-color: {PANEL_ALT};
    border-color: #232b39;
}}
QListWidget#Sidebar::item:selected {{
    color: {GOLD_BRIGHT};
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #2b2210, stop:1 #17130b);
    border: 1px solid #47380f;
}}
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #1b212c, stop:1 #131821);
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 7px;
    padding: 6px 14px;
    min-height: 20px;
    font-weight: 600;
}}
QPushButton:hover {{
    border-color: {GOLD_SOFT};
    color: {GOLD_BRIGHT};
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #221e14, stop:1 #16130c);
}}
QPushButton:pressed {{
    background: #100e09;
}}
QPushButton:disabled {{
    color: #4a5260;
    border-color: #1d222c;
    background: #10141b;
}}
QPushButton#Primary {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #ffd166, stop:0.5 {GOLD}, stop:1 #c8911c);
    color: #171204;
    border: 1px solid {GOLD_BRIGHT};
    font-weight: 800;
}}
QPushButton#Primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #ffe08a, stop:0.5 #f7c03a, stop:1 #d59d20);
    color: #171204;
}}
QPushButton#Primary:pressed {{
    background: #b98416;
}}
QPushButton#Primary:disabled {{
    background: #3a3424;
    color: #7d7460;
    border-color: #453d28;
}}
QPushButton#Ghost {{
    background: transparent;
    border: 1px solid transparent;
    color: {MUTED};
    padding: 4px 10px;
    min-height: 16px;
}}
QPushButton#Ghost:hover {{
    color: {GOLD_BRIGHT};
    border-color: {BORDER_STRONG};
    background: {PANEL_ALT};
}}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextBrowser, QTextEdit {{
    background-color: #0b0e14;
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 5px 8px;
    selection-background-color: #4a3a12;
    selection-color: {GOLD_BRIGHT};
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{
    border-color: {BORDER_STRONG};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border-color: {GOLD};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 6px;
    selection-background-color: {GOLD_GLOW};
    selection-color: {GOLD_BRIGHT};
    outline: none;
}}
QSpinBox::up-button, QSpinBox::down-button {{
    background-color: {PANEL_ALT};
    border: none;
    width: 16px;
}}
QCheckBox {{
    spacing: 7px;
    background: transparent;
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {BORDER_STRONG};
    border-radius: 4px;
    background: #0b0e14;
}}
QCheckBox::indicator:hover {{
    border-color: {GOLD_SOFT};
}}
QCheckBox::indicator:checked {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {GOLD_BRIGHT}, stop:1 {GOLD});
    border-color: {GOLD_BRIGHT};
}}
QTableWidget, QTableView {{
    background-color: #0c0f15;
    alternate-background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    gridline-color: transparent;
    outline: none;
    selection-background-color: #2b2311;
    selection-color: {TEXT};
}}
QTableWidget::item, QTableView::item {{
    padding: 0 8px;
    border: none;
    border-bottom: 1px solid #141922;
}}
QTableWidget::item:hover {{
    background-color: #161b25;
}}
QTableWidget::item:selected {{
    background-color: #2b2311;
    color: {GOLD_BRIGHT};
}}
QHeaderView {{
    background-color: transparent;
    border: none;
}}
QHeaderView::section {{
    background-color: #11151d;
    color: #8f98a8;
    border: none;
    border-bottom: 1px solid {BORDER_STRONG};
    border-right: 1px solid #181e29;
    padding: 8px 8px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.1px;
}}
QHeaderView::section:last {{
    border-right: none;
}}
QTableCornerButton::section {{
    background-color: #11151d;
    border: none;
    border-bottom: 1px solid {BORDER_STRONG};
}}
QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 9px;
    background: #0c0f15;
    top: -1px;
}}
QTabBar {{
    background: transparent;
    qproperty-drawBase: 0;
}}
QTabBar::tab {{
    background: transparent;
    color: {MUTED};
    border: none;
    border-bottom: 2px solid transparent;
    padding: 8px 16px;
    margin-right: 4px;
    font-weight: 600;
}}
QTabBar::tab:hover {{
    color: {TEXT};
}}
QTabBar::tab:selected {{
    color: {GOLD_BRIGHT};
    border-bottom: 2px solid {GOLD};
}}
QSplitter::handle {{
    background-color: transparent;
}}
QSplitter::handle:horizontal {{
    width: 4px;
}}
QSplitter::handle:vertical {{
    height: 4px;
}}
QSplitter::handle:hover {{
    background-color: {GOLD_SOFT};
}}
QStatusBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #0e1219, stop:1 #0a0d12);
    color: {MUTED};
    border-top: 1px solid {BORDER};
    padding: 2px 8px;
}}
QStatusBar::item {{
    border: none;
}}
QStatusBar QLabel {{
    color: {MUTED};
    font-size: 11px;
}}
QScrollBar:vertical, QScrollBar:horizontal {{
    background: transparent;
    border: none;
    margin: 2px;
}}
QScrollBar:vertical {{
    width: 10px;
}}
QScrollBar:horizontal {{
    height: 10px;
}}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background: #2a3342;
    border-radius: 4px;
    min-height: 24px;
    min-width: 24px;
}}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{
    background: {GOLD_SOFT};
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0px;
    height: 0px;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
}}
QToolTip {{
    background-color: {PANEL_ALT};
    color: {TEXT};
    border: 1px solid {GOLD_SOFT};
    border-radius: 5px;
    padding: 4px 7px;
}}
QMenu {{
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER_STRONG};
    border-radius: 7px;
    padding: 4px;
}}
QMenu::item {{
    padding: 5px 16px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background-color: {GOLD_GLOW};
    color: {GOLD_BRIGHT};
}}
"""


def _palette() -> Any:
    from PySide6.QtGui import QColor, QPalette

    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: BG,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: "#0b0e14",
        QPalette.ColorRole.AlternateBase: PANEL_ALT,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: PANEL_ALT,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.ToolTipBase: PANEL_ALT,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.Highlight: "#4a3a12",
        QPalette.ColorRole.HighlightedText: GOLD_BRIGHT,
        QPalette.ColorRole.PlaceholderText: DIM,
        QPalette.ColorRole.Link: GOLD_BRIGHT,
    }
    for role, value in roles.items():
        palette.setColor(role, QColor(value))
    return palette


def apply_theme(app: Any) -> None:
    """Apply the VELTRIX-ISE stylesheet and palette to *app*."""

    try:
        if app.style().objectName().lower() != "fusion":
            app.setStyle("Fusion")
        app.setPalette(_palette())
    except Exception:  # noqa: BLE001 - palette/style setup is cosmetic
        pass
    app.setStyleSheet(stylesheet())
