"""GUI entry point for VELTRIX-ISE."""

from __future__ import annotations

import os
import sys
from typing import Any

from veltrix import APP_DESCRIPTION, APP_NAME, __version__

__all__ = ["run_gui"]


def run_gui(app: Any, *, smoke: bool = False) -> int:
    """Launch the unified desktop workspace.

    Returns a process exit code. A missing Qt runtime or a session without a
    display produces a clear message instead of a traceback.
    """

    if not os.environ.get("QT_QPA_PLATFORM") and not smoke:
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            print(
                "VELTRIX-ISE needs a graphical session (X11 or Wayland). Start it from your Linux "
                "desktop, or use the CLI/API (veltrix modules, veltrix run, veltrix serve).",
                file=sys.stderr,
            )
            return 2
    if smoke and not os.environ.get("QT_QPA_PLATFORM") and not (
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    ):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"

    try:
        from PySide6.QtWidgets import QApplication
    except Exception as exc:  # noqa: BLE001 - missing Qt runtime or system libraries
        print(f"VELTRIX-ISE cannot start its Qt interface: {exc}", file=sys.stderr)
        print(
            "Install the Qt runtime libraries for your distribution (for example libgl1, libegl1, "
            "libxkbcommon-x11-0, libxcb-cursor0 on Debian/Ubuntu) and PySide6.",
            file=sys.stderr,
        )
        return 2

    from veltrix.gui import theme
    from veltrix.gui.main_window import MainWindow

    qt_app = QApplication.instance() or QApplication(sys.argv[:1])
    qt_app.setApplicationName(APP_NAME)
    qt_app.setApplicationDisplayName(f"{APP_NAME} — {APP_DESCRIPTION}")
    qt_app.setOrganizationName("0x7f3a")
    qt_app.setApplicationVersion(__version__)
    theme.apply_theme(qt_app)

    window = MainWindow(app)
    window.show()
    if smoke:
        for _ in range(3):
            qt_app.processEvents()
        window.close()
        qt_app.processEvents()
        return 0
    return int(qt_app.exec())
