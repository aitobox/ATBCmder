"""Directory playlist popup widget showing all video files in current folder with filtering."""
from __future__ import annotations

import logging
import os
from typing import Optional

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
    QLineEdit, QLabel, QPushButton, QWidget
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.ui.utils import _is_dark_mode
from atbcmder.core.theme_metrics import font_px, insets, space
from atbcmder.ui.theme_binding import accent_fill

logger = logging.getLogger(__name__)


def _popup_is_dark() -> bool:
    """Return True if either the Qt palette or ThemeManager indicates dark mode."""
    if _is_dark_mode():
        return True
    try:
        from atbcmder.core.theme_manager import ThemeManager
        return ThemeManager.instance().is_dark()
    except Exception:  # Theme lookup is cosmetic; fall back to the light palette.
        return False


class PlaylistPopup(QDialog):
    """Popup window listing sibling video files in the directory with search filter."""

    video_selected = Signal(str)

    def __init__(self, video_files: list[str], current_path: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.video_files = video_files
        self.current_path = os.path.abspath(current_path)

        self.setObjectName("PlaylistPopup")
        self.setMinimumWidth(280)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("lg"))
        layout.setSpacing(space("md"))

        # Header
        header_row = QHBoxLayout()
        self.lbl_title = QLabel(safe_tr("Playlist (%d videos)", len(self.video_files)), self)
        self.btn_close = QPushButton("✕", self)
        self.btn_close.setToolTip(tr("Close"))
        self.btn_close.setFixedSize(24, 24)
        self.btn_close.clicked.connect(self.close)
        header_row.addWidget(self.lbl_title)
        header_row.addStretch()
        header_row.addWidget(self.btn_close)
        layout.addLayout(header_row)

        # Filter box
        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText(tr("Filter videos..."))
        self.search_input.textChanged.connect(self._filter_items)
        layout.addWidget(self.search_input)

        # List
        self.list_widget = QListWidget(self)
        self.list_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.list_widget)

        self._populate_items()
        self._apply_theme()
        try:
            from atbcmder.core.theme_manager import ThemeManager
            ThemeManager.instance().theme_changed.connect(self._on_theme_changed)
        except Exception as exc:  # Theme signal optional; the panel keeps its current colours.
            logger.debug("Failed to connect ThemeManager.theme_changed: %s", exc)

    def _on_theme_changed(self, _theme: str = "") -> None:
        self._apply_theme()

    def _apply_theme(self) -> None:
        """Apply light/dark contrast styling to popup, title, filter, and list."""
        if getattr(self, "_updating_theme", False):
            return
        self._updating_theme = True
        try:
            dark = _popup_is_dark()
            if dark:
                root_style = (
                    "QDialog#PlaylistPopup { background-color: #1E1E20; color: #F5F5F7; "
                    "border: 1px solid #3A3A3C; border-radius: 10px; }"
                )
                title_style = f"font-weight: bold; color: #F5F5F7; font-size: {font_px('body')}px; background: transparent;"
                close_style = (
                    "QPushButton { background: transparent; color: #AEAEB2; border: none; border-radius: 4px; "
                    "padding: 0px; min-height: 0px; } "
                    "QPushButton:hover { background-color: rgba(255, 255, 255, 0.12); color: #FFFFFF; }"
                )
                search_style = (
                    "QLineEdit { background-color: #2C2C2E; color: #F5F5F7; border: 1px solid #48484E; "
                    "border-radius: 6px; padding: 4px 8px; } "
                    f"QLineEdit:focus {{ border-color: {accent_fill()}; }}"
                )
                list_style = (
                    "QListWidget { background-color: #242426; color: #F5F5F7; border: 1px solid #3A3A3C; "
                    "border-radius: 6px; padding: 2px; } "
                    "QListWidget::item { color: #F5F5F7; padding: 4px 8px; border-radius: 4px; } "
                    "QListWidget::item:hover { background-color: #323236; color: #FFFFFF; } "
                    f"QListWidget::item:selected {{ background-color: {accent_fill()}; color: #FFFFFF; }}"
                )
            else:
                root_style = (
                    "QDialog#PlaylistPopup { background-color: #FFFFFF; color: #0F172A; "
                    "border: 1px solid #CBD5E1; border-radius: 10px; }"
                )
                title_style = f"font-weight: bold; color: #0F172A; font-size: {font_px('body')}px; background: transparent;"
                close_style = (
                    "QPushButton { background: transparent; color: #64748B; border: none; border-radius: 4px; "
                    "padding: 0px; min-height: 0px; } "
                    "QPushButton:hover { background-color: rgba(0, 0, 0, 0.08); color: #0F172A; }"
                )
                search_style = (
                    "QLineEdit { background-color: #F8FAFC; color: #0F172A; border: 1px solid #CBD5E1; "
                    "border-radius: 6px; padding: 4px 8px; } "
                    f"QLineEdit:focus {{ border-color: {accent_fill()}; }}"
                )
                list_style = (
                    "QListWidget { background-color: #FFFFFF; color: #0F172A; border: 1px solid #E2E8F0; "
                    "border-radius: 6px; padding: 2px; } "
                    "QListWidget::item { color: #0F172A; padding: 4px 8px; border-radius: 4px; } "
                    "QListWidget::item:hover { background-color: #EEF2FF; color: #0F172A; } "
                    f"QListWidget::item:selected {{ background-color: {accent_fill()}; color: #FFFFFF; }}"
                )

            for widget, style in (
                (self, root_style),
                (self.lbl_title, title_style),
                (self.btn_close, close_style),
                (self.search_input, search_style),
                (self.list_widget, list_style),
            ):
                if widget.styleSheet() != style:
                    widget.setStyleSheet(style)
        finally:
            self._updating_theme = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def retranslate_ui(self) -> None:
        """Update translated UI strings."""
        self.lbl_title.setText(safe_tr("Playlist (%d videos)", len(self.video_files)))
        self.btn_close.setToolTip(tr("Close"))
        self.search_input.setPlaceholderText(tr("Filter videos..."))

    def _populate_items(self, filter_text: str = "") -> None:
        self.list_widget.clear()
        filter_lower = filter_text.strip().lower()

        for fpath in self.video_files:
            fname = os.path.basename(fpath)
            if filter_lower and filter_lower not in fname.lower():
                continue
            item = QListWidgetItem(f"🎬  {fname}")
            item.setData(Qt.ItemDataRole.UserRole, fpath)
            if os.path.abspath(fpath) == self.current_path:
                item.setText(f"▶  {fname}")
                item.setSelected(True)
            self.list_widget.addItem(item)

        if self.list_widget.selectedItems():
            self.list_widget.scrollToItem(self.list_widget.selectedItems()[0])

    def _filter_items(self, text: str) -> None:
        self._populate_items(text)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        fpath = item.data(Qt.ItemDataRole.UserRole)
        if fpath:
            self.video_selected.emit(fpath)
            self.close()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            selected = self.list_widget.selectedItems()
            if selected:
                self._on_item_double_clicked(selected[0])
                event.accept()
                return
        elif event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)
