"""
Application Entrypoint.
Initializes PySide6 application, sets up styling/themes, and launches MainWindow.
"""
from __future__ import annotations

import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont

from .core import i18n
from .core.config import Config
from .ui.main_window import MainWindow


def _resolve_language(cfg: Config) -> str | None:
    """Return configured UI language code, or ``None`` for auto-detection.

    The value lives under ``<language><po_file/></language>`` in
    ``doublecmd.xml``. Empty/``en`` values mean "use system locale".
    """
    raw = cfg.get("language", "po_file", default=None)
    if raw in (None, "", "auto"):
        return None
    return raw


def main() -> None:
    app = QApplication(sys.argv)

    # macOS-specific application metadata and behaviour
    app.setApplicationName("Double Commander")
    app.setApplicationDisplayName("Double Commander")
    app.setOrganizationName("AItoBox")
    app.setOrganizationDomain("aitobox.com")

    if sys.platform == "darwin":
        from PySide6.QtCore import Qt
        app.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeMenuBar, False)

    # Configure Fusion style for cross-platform consistency
    app.setStyle("Fusion")

    # Set default configuration
    cfg = Config()

    # Initialise gettext before any widget is built so tr() resolves correctly.
    i18n.setup(language=_resolve_language(cfg))

    font_size = cfg.get("ui", "font_size", default=13)

    font = app.font()
    font.setPointSize(font_size)
    app.setFont(font)

    # Launch main window
    window = MainWindow()

    # Check if window should be maximized
    if cfg.get("window", "maximized", default=False):
        window.showMaximized()
    else:
        window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
