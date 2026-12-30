"""Accessible decimal capacity summaries, including unknown and used-only quotas."""
from __future__ import annotations

from PySide6.QtCore import QLocale, QSize, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QWidget

from ..core.i18n import current_language, tr
from ..core.theme_manager import ThemeManager
from ..core.theme_tokens import ensure_contrast
from .typography import font_for
from atbcmder.core.theme_metrics import insets, space


def _format_capacity(size_bytes: int) -> str:
    divisor, unit = (10**12, "TB") if size_bytes >= 10**12 else (10**9, "GB")
    locale = QLocale(current_language())
    return f"{locale.toString(max(0, size_bytes) / divisor, 'f', 1)} {unit}"


class MacStorageMeter(QWidget):
    """Compact visual meter with a complete, independently readable description."""
    description_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._used_bytes = self._total_bytes = self._pct = 0
        self._compact = False
        self._show_bar = True
        self._display_text = self._description = ""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*insets("none", "none", "xs", "none"))
        layout.setSpacing(space("sm"))
        self.bar = QProgressBar(self)
        self.bar.setFixedSize(48, 6)
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.label = QLabel(self)
        layout.addWidget(self.bar)
        layout.addWidget(self.label)
        ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        self._update_colors()
        self.retranslate_ui()

    def minimumSizeHint(self) -> QSize:
        return QSize(66, self.label.fontMetrics().height() + 4)

    def _on_theme_changed(self, theme: str) -> None:
        self._update_colors()
        self.retranslate_ui()

    def _update_colors(self) -> None:
        manager = ThemeManager.instance()
        tokens = manager.tokens()
        if manager.get_theme() == "stylish":
            self.bar.setFixedSize(48, 5)
            track = tokens.pill_bg
            color = ensure_contrast(tokens.danger if self._pct >= 90 else tokens.accent, track, 3)
            radius = 2
        else:
            self.bar.setFixedSize(48, 6)
            track = tokens.inactive
            normal = "#30D158" if manager.is_dark() else "#34C759"
            color = ensure_contrast(tokens.danger if self._pct >= 90 else normal, track, 3)
            radius = 3
        self.bar.setStyleSheet(
            f"QProgressBar {{ background: {track}; border: none; border-radius: {radius}px; }} "
            f"QProgressBar::chunk {{ background: {color}; border-radius: {radius}px; }}"
        )
        self.label.setStyleSheet(f"color: {tokens.secondary}; background: transparent; border: none;")
        from ..core.config import Config
        self.label.setFont(font_for("caption", Config().get("ui", "font_size", default=14)))

    def set_usage(self, used_bytes: int, total_bytes: int) -> None:
        self._used_bytes, self._total_bytes = max(0, used_bytes), max(0, total_bytes)
        self._pct = min(100, round(self._used_bytes * 100 / self._total_bytes)) if self._total_bytes else 0
        self.bar.setValue(self._pct)
        self._update_colors()
        self.retranslate_ui()

    def set_compact(self, compact: bool) -> None:
        if self._compact != compact:
            self._compact = compact
            self.retranslate_ui()

    def set_show_bar(self, show_bar: bool) -> None:
        show_bar = bool(show_bar)
        if self._show_bar != show_bar:
            self._show_bar = show_bar
            self.retranslate_ui()

    def show_bar(self) -> bool:
        return self._show_bar

    def retranslate_ui(self) -> None:
        stylish = ThemeManager.instance().get_theme() == "stylish"
        if self._total_bytes:
            free = _format_capacity(max(0, self._total_bytes - self._used_bytes))
            self._description = tr("{free} free of {total}").format(free=free, total=_format_capacity(self._total_bytes))
            use_short = stylish or self._compact
            self._display_text = tr("{free} available").format(free=free) if use_short else self._description
        elif self._used_bytes:
            self._description = self._display_text = tr("{used} used").format(used=_format_capacity(self._used_bytes))
        else:
            self._description = self._display_text = tr("Capacity unavailable")
        if stylish:
            bar_visible = bool(self._total_bytes) and self._show_bar
        else:
            bar_visible = bool(self._total_bytes) and self._show_bar and not self._compact
        self.bar.setVisible(bar_visible)
        self.label.setText(self._display_text)
        self.setToolTip(self._description)
        self.setAccessibleName(self._display_text)
        self.setAccessibleDescription(self._description)
        self.description_changed.emit(self._description)
        self.updateGeometry()

    def description(self) -> str:
        return self._description

    def text(self) -> str:
        return self._display_text

    def percentage(self) -> int:
        return self._pct
