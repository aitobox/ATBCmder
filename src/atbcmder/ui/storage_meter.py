"""Modern macOS-style visual storage capacity meter widget."""

from PySide6.QtWidgets import QWidget, QHBoxLayout, QProgressBar, QLabel
from PySide6.QtCore import Qt


class MacStorageMeter(QWidget):
    """Visual storage capacity meter featuring a mini progress bar and text summary."""

    def __init__(self, parent: QWidget | None = None):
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
        self._update_bar_style("#34C759")

        self.label = QLabel(self)
        self.label.setStyleSheet("font-size: 11px;")

        self._layout.addWidget(self.bar)
        self._layout.addWidget(self.label)

    def _update_bar_style(self, color: str) -> None:
        self.bar.setStyleSheet(f"""
            QProgressBar {{
                border: none;
                border-radius: 3px;
                background-color: #E5E5EA;
            }}
            QProgressBar::chunk {{
                border-radius: 3px;
                background-color: {color};
            }}
        """)

    def set_usage(self, used_bytes: int, total_bytes: int) -> None:
        self._used_bytes = used_bytes
        self._total_bytes = total_bytes
        if total_bytes > 0:
            self._pct = int(round((used_bytes / total_bytes) * 100))
            self._pct = max(0, min(100, self._pct))
            free_bytes = max(0, total_bytes - used_bytes)
            free_gb = free_bytes / (1024 ** 3)
            total_gb = total_bytes / (1024 ** 3)
            self._display_text = f"{free_gb:.1f} GB free of {total_gb:.1f} GB"
        else:
            self._pct = 0
            self._display_text = "0 GB free of 0 GB"

        self.bar.setValue(self._pct)
        color = "#FF3B30" if self._pct >= 90 else "#34C759"
        self._update_bar_style(color)
        self.label.setText(self._display_text)

    def text(self) -> str:
        return self._display_text

    def percentage(self) -> int:
        return self._pct
