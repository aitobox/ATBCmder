"""Modern macOS-style visual storage capacity meter widget."""
from __future__ import annotations

from PySide6.QtWidgets import QWidget, QHBoxLayout, QProgressBar, QLabel
from PySide6.QtCore import Qt, QSize


class MacStorageMeter(QWidget):
    """Visual storage capacity meter featuring a mini progress bar and text summary."""

    def minimumSizeHint(self) -> QSize:
        return QSize(66, 16)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._used_bytes = 0
        self._total_bytes = 0
        self._pct = 0
        self._display_text = ""

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.bar = QProgressBar(self)
        self.bar.setFixedHeight(6)
        self.bar.setFixedWidth(60)
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)

        self.label = QLabel(self)
        self.label.setStyleSheet("font-size: 12px;")

        self._layout.addWidget(self.bar)
        self._layout.addWidget(self.label)

        try:
            from ..core.theme_manager import ThemeManager
            ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        except Exception:
            pass

        self._update_colors()

    def _is_dark_theme(self) -> bool:
        try:
            from ..core.theme_manager import ThemeManager
            return ThemeManager.instance().is_dark()
        except Exception:
            return False

    def _on_theme_changed(self, theme: str) -> None:
        self._update_colors()

    def _update_colors(self) -> None:
        is_dark = self._is_dark_theme()
        track_bg = "#3A3A3C" if is_dark else "#E5E5EA"
        chunk_color = "#FF453A" if self._pct >= 90 else ("#30D158" if is_dark else "#34C759")
        text_color = "#E5E5EA" if is_dark else "#333333"

        self.bar.setStyleSheet(f"""
            QProgressBar {{
                border: none;
                border-radius: 3px;
                background-color: {track_bg};
            }}
            QProgressBar::chunk {{
                border-radius: 3px;
                background-color: {chunk_color};
            }}
        """)
        self.label.setStyleSheet(f"font-size: 12px; color: {text_color};")

    def set_usage(self, used_bytes: int, total_bytes: int) -> None:
        # Use decimal SI units (1 GB = 1 000 000 000 bytes) to match macOS
        # Storage panel conventions.  NSFileManager volume-capacity keys return
        # byte counts intended to be divided by powers of 1 000, not 1 024.
        _GB = 1_000_000_000
        _TB = 1_000_000_000_000

        self._used_bytes = used_bytes
        self._total_bytes = total_bytes
        if total_bytes > 0:
            self._pct = int(round((used_bytes / total_bytes) * 100))
            self._pct = max(0, min(100, self._pct))
            free_bytes = max(0, total_bytes - used_bytes)
            if total_bytes >= _TB:
                free_tb = free_bytes / _TB
                total_tb = total_bytes / _TB
                self._display_text = f"{free_tb:.1f} TB free of {total_tb:.1f} TB"
            else:
                free_gb = free_bytes / _GB
                total_gb = total_bytes / _GB
                self._display_text = f"{free_gb:.1f} GB free of {total_gb:.1f} GB"
        elif used_bytes > 0:
            self._pct = 0
            if used_bytes >= _TB:
                used_tb = used_bytes / _TB
                self._display_text = f"{used_tb:.1f} TB used"
            else:
                used_gb = used_bytes / _GB
                self._display_text = f"{used_gb:.1f} GB used"
        else:
            self._pct = 0
            self._display_text = "0 GB free of 0 GB"

        self.bar.setValue(self._pct)
        self._update_colors()
        self.label.setText(self._display_text)

    def text(self) -> str:
        return self._display_text

    def percentage(self) -> int:
        return self._pct
