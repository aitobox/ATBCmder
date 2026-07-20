"""
Application Entrypoint.
Initializes PySide6 application, sets up styling/themes, and launches MainWindow.
"""
from __future__ import annotations

import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont

from .core import i18n
from .core.config import Config, config_file_path, ensure_config_directory
from .ui.main_window import MainWindow


def _resolve_language(cfg: Config) -> str | None:
    """Return configured UI language code, or ``None`` for auto-detection.

    The value lives under ``<language><po_file/></language>`` in
    ``atbcmder.xml``. Empty/``en`` values mean "use system locale".
    """
    raw = cfg.get("language", "po_file", default=None)
    if raw in (None, "", "auto"):
        return None
    return raw


def _initialize_configuration() -> Config:
    ensure_config_directory()
    cfg_file = config_file_path()

    if not cfg_file.exists():
        try:
            import importlib.resources
            import shutil

            ref = importlib.resources.files("atbcmder.resources").joinpath("default_config.xml")
            with importlib.resources.as_file(ref) as path:
                if path.exists():
                    shutil.copy2(path, cfg_file)
        except Exception as e:
            print(f"Failed to copy default config: {e}")

    cfg = Config()
    if not cfg_file.exists():
        cfg.save()
    return cfg


def main() -> None:
    app = QApplication(sys.argv)

    # macOS-specific application metadata and behaviour
    app.setApplicationName("ATBCmder")
    app.setApplicationDisplayName("ATBCmder")
    app.setOrganizationName("AItoBox")
    app.setOrganizationDomain("aitobox.com")

    if sys.platform == "darwin":
        from PySide6.QtCore import Qt
        app.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeMenuBar, False)

    cfg = _initialize_configuration()

    from .core.theme_manager import ThemeManager
    theme = cfg.get("ui", "theme", default="classic")
    ThemeManager.instance().apply(theme)

    # Initialise gettext before any widget is built so tr() resolves correctly.
    i18n.setup(language=_resolve_language(cfg))

    font_size = cfg.get("ui", "font_size", default=13)

    font = app.font()
    font.setPointSize(font_size)
    app.setFont(font)

    from .platform.macos_sandbox import get_bookmark_manager, is_sandboxed
    if is_sandboxed():
        bm = get_bookmark_manager()
        bm.restore_all()
        app.aboutToQuit.connect(bm.stop_all)
        
        if not cfg.get("sandbox_first_run_done", default=False):
            from .ui.permission_onboarding import PermissionOnboardingDialog
            dlg = PermissionOnboardingDialog()
            dlg.exec()
            cfg.set("sandbox_first_run_done", True)
            cfg.save()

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
