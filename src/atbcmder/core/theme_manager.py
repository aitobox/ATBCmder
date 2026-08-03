"""Theme manager for handling application styles and QSS."""
from __future__ import annotations

import logging
from PySide6.QtWidgets import QApplication

logger = logging.getLogger(__name__)


class ThemeManager:
    """Singleton manager for applying application themes."""
    _instance: ThemeManager | None = None

    def __init__(self) -> None:
        self._current_theme = "classic"

    @classmethod
    def instance(cls) -> ThemeManager:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def get_theme(self) -> str:
        return self._current_theme

    def apply(self, theme: str) -> None:
        """Apply theme by name: 'classic', 'dark', or 'light'."""
        app = QApplication.instance()
        if app is None:
            return

        if not theme:
            theme = "classic"

        if theme == "classic":
            self._current_theme = theme
            app.setStyle("Fusion")
            app.setStyleSheet("QTabWidget::tab-bar { alignment: left; }")
        elif theme in ("dark", "light"):
            try:
                import qdarktheme
                qdarktheme.setup_theme(theme, additional_qss="QTabWidget::tab-bar { alignment: left; }")
                self._current_theme = theme
            except ImportError:
                logger.warning(f"qdarktheme not installed, cannot apply {theme} theme. Falling back to classic.")
                # Fallback to classic
                self._current_theme = "classic"
                app.setStyle("Fusion")
                app.setStyleSheet("QTabWidget::tab-bar { alignment: left; }")
        else:
            logger.warning(f"Unrecognized theme: '{theme}'. Falling back to classic.")
            self._current_theme = "classic"
            app.setStyle("Fusion")
            app.setStyleSheet("QTabWidget::tab-bar { alignment: left; }")
