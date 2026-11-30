"""Preferences > Ignore List: masks of files and folders hidden from the panels (DC's frmOptionsIgnoreList)."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from ...core import ignore_list
from ...core.config import config_directory
from ...core.i18n import safe_tr, tr
from .base_page import BaseOptionsPage


class IgnoreListPage(BaseOptionsPage):
    page_title = "Ignore List"
    page_category = "General"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)

        self.enable_check = QCheckBox()
        self.masks_edit = QPlainTextEdit()
        self.masks_edit.setPlaceholderText("*.tmp\n.DS_Store\nnode_modules/\n/Users/me/Private")
        self.hint_label = QLabel()
        self.hint_label.setWordWrap(True)

        add_row = QHBoxLayout()
        self.add_names_btn = QPushButton()
        self.add_paths_btn = QPushButton()
        add_row.addWidget(self.add_names_btn)
        add_row.addWidget(self.add_paths_btn)
        add_row.addStretch()

        file_row = QHBoxLayout()
        self.file_label = QLabel()
        self.file_edit = QLineEdit()
        self.browse_btn = QPushButton()
        self.file_label.setBuddy(self.file_edit)
        file_row.addWidget(self.file_label)
        file_row.addWidget(self.file_edit, 1)
        file_row.addWidget(self.browse_btn)

        layout.addWidget(self.enable_check)
        layout.addWidget(self.masks_edit, 1)
        layout.addWidget(self.hint_label)
        layout.addLayout(add_row)
        layout.addLayout(file_row)

        self.enable_check.toggled.connect(self._update_enabled)
        self.enable_check.toggled.connect(self.mark_dirty)
        self.masks_edit.textChanged.connect(self.mark_dirty)
        self.file_edit.textChanged.connect(self.mark_dirty)
        self.add_names_btn.clicked.connect(lambda: self._add_selection(full_path=False))
        self.add_paths_btn.clicked.connect(lambda: self._add_selection(full_path=True))
        self.browse_btn.clicked.connect(self._browse)

        self.retranslate_ui()
        self.load_settings()

    def retranslate_ui(self) -> None:
        self.enable_check.setText(tr("Hide these files and folders in the panels:"))
        self.hint_label.setText(tr(
            "One mask per line, such as *.tmp. A mask that starts with / matches the full path; "
            "a mask that ends with / matches folders only."
        ))
        self.add_names_btn.setText(tr("Add Selected Names"))
        self.add_paths_btn.setText(tr("Add Selected Names with Full Path"))
        self.file_label.setText(tr("Save list in:"))
        self.browse_btn.setText(tr("Browse..."))

    def _update_enabled(self, enabled: bool) -> None:
        for widget in (self.masks_edit, self.hint_label, self.add_names_btn, self.add_paths_btn,
                       self.file_label, self.file_edit, self.browse_btn):
            widget.setEnabled(enabled)

    def _list_path(self) -> Path:
        text = self.file_edit.text().strip()
        if not text:
            return ignore_list.list_file(self._cfg)
        return Path(os.path.expandvars(os.path.expanduser(text)))

    def _add_selection(self, full_path: bool) -> None:
        """Append the names (or full paths) of the active panel's selected files."""
        main = self.window().parentWidget() if self.window() else None
        get_paths = getattr(main, "_get_selected_or_current_paths", None)
        paths = get_paths() if callable(get_paths) else []
        lines = [p if full_path else Path(p).name for p in paths if p and not p.startswith("vfs://")]
        if not lines:
            return
        existing = self.masks_edit.toPlainText().rstrip("\n")
        self.masks_edit.setPlainText("\n".join(([existing] if existing else []) + lines))

    def _browse(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save list in:"), str(self._list_path()), tr("Text files (*.txt);;All files (*)")
        )
        if path:
            self.file_edit.setText(path)

    def load_settings(self) -> None:
        enabled = ignore_list.is_enabled(self._cfg)
        self.enable_check.setChecked(enabled)
        self.file_edit.setText(str(self._cfg.get(ignore_list.SECTION, "file", default="") or ""))
        self.file_edit.setPlaceholderText(str(config_directory() / ignore_list.DEFAULT_FILE_NAME))
        self.masks_edit.setPlainText("\n".join(ignore_list.read_masks(self._list_path())))
        self._update_enabled(enabled)
        self.mark_clean()

    def save_settings(self) -> None:
        if not self.is_dirty():
            return
        masks = [line.strip() for line in self.masks_edit.toPlainText().splitlines() if line.strip()]
        path = self._list_path()
        if masks or path.exists():
            try:
                ignore_list.write_masks(path, masks)
            except OSError as exc:
                QMessageBox.warning(self, tr("Ignore List"), safe_tr("Could not save the ignore list: %s", str(exc)))
                return
        self._cfg.set(ignore_list.SECTION, "enabled", self.enable_check.isChecked())
        self._cfg.set(ignore_list.SECTION, "file", self.file_edit.text().strip())
        self._cfg.save()
        self.mark_clean()

    def reset_defaults(self) -> None:
        self.enable_check.setChecked(False)
        self.file_edit.clear()
