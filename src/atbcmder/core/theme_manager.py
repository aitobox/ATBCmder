"""Theme manager for handling application styles and QSS."""
from __future__ import annotations

from PySide6.QtWidgets import QApplication


class ThemeManager:
    """Singleton manager for applying application themes."""
    _instance: ThemeManager | None = None

    @classmethod
    def instance(cls) -> ThemeManager:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def apply(self, theme: str) -> None:
        """Apply theme by name: 'classic', 'dark', or 'light'."""
        app = QApplication.instance()
        if app is None:
            return

        if theme == "classic":
            app.setStyle("Fusion")
            app.setStyleSheet("")
        elif theme in ("dark", "light"):
            try:
                import qdarktheme
                qdarktheme.setup_theme(theme)
            except ImportError:
                print(f"Warning: qdarktheme not installed, cannot apply {theme} theme.")
                # Fallback to classic
                app.setStyle("Fusion")
                app.setStyleSheet("")
