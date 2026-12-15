"""Options group for the global external viewer or editor (``tools.viewer`` / ``tools.editor``)."""
from __future__ import annotations

import os
import sys
from typing import Callable

from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from atbcmder.core.config import Config
from atbcmder.core.i18n import tr


class ExternalToolGroup(QGroupBox):
    """Enable flag, application path and parameters for one external tool.

    *key* is ``"viewer"`` or ``"editor"``; values live under ``tools.<key>``,
    ``tools.<key>_enabled`` and ``tools.<key>_params``.
    """

    def __init__(self, key: str, on_change: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._key = key
        form = QFormLayout(self)

        self.enabled_check = QCheckBox()
        self.enabled_check.toggled.connect(on_change)
        self.enabled_check.toggled.connect(self._sync_enabled)
        form.addRow(self.enabled_check)

        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        self.path_edit = QLineEdit()
        self.path_edit.textChanged.connect(on_change)
        self.browse_button = QPushButton()
        self.browse_button.clicked.connect(self._browse)
        row_layout.addWidget(self.path_edit, 1)
        row_layout.addWidget(self.browse_button)
        self._path_label = QLabel()
        form.addRow(self._path_label, row)

        self.params_edit = QLineEdit()
        self.params_edit.textChanged.connect(on_change)
        self._params_label = QLabel()
        form.addRow(self._params_label, self.params_edit)

        self.retranslate_ui()
        self._sync_enabled()

    def retranslate_ui(self) -> None:
        if self._key == "viewer":
            self.setTitle(tr("External Viewer"))
            self.enabled_check.setText(tr("Open files with an external viewer instead of the built-in one (F3)"))
        else:
            self.setTitle(tr("External Editor"))
            self.enabled_check.setText(tr("Open files with an external editor instead of the built-in one (F4)"))
        self._path_label.setText(tr("Application:"))
        self.browse_button.setText(tr("Browse…"))
        self._params_label.setText(tr("Parameters:"))
        self.params_edit.setPlaceholderText(tr("%f (the selected file)"))
        self.enabled_check.setToolTip(tr("Shift+F3 always opens the built-in viewer."))

    def _sync_enabled(self) -> None:
        on = self.enabled_check.isChecked()
        for widget in (self.path_edit, self.browse_button, self.params_edit):
            widget.setEnabled(on)

    def _browse(self) -> None:
        if sys.platform == "darwin":
            default_dir = "/Applications"
        elif sys.platform == "win32":
            default_dir = os.environ.get("ProgramFiles", "C:\\Program Files")
        else:
            default_dir = "/usr/bin"
        start = self.path_edit.text().strip() or default_dir
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose Application"), start)
        if path:
            if sys.platform == "darwin":
                # macOS returns the executable inside a bundle; keep the bundle itself.
                bundle_end = path.find(".app/")
                self.path_edit.setText(path[: bundle_end + 4] if bundle_end != -1 else path)
            else:
                self.path_edit.setText(path)

    def load(self, cfg: Config) -> None:
        self.enabled_check.setChecked(bool(cfg.get("tools", f"{self._key}_enabled", default=False)))
        self.path_edit.setText(str(cfg.get("tools", self._key, default="") or ""))
        self.params_edit.setText(str(cfg.get("tools", f"{self._key}_params", default="") or ""))
        self._sync_enabled()

    def save(self, cfg: Config) -> None:
        path = self.path_edit.text().strip()
        cfg.set("tools", self._key, path)
        cfg.set("tools", f"{self._key}_enabled", self.enabled_check.isChecked() and bool(path))
        cfg.set("tools", f"{self._key}_params", self.params_edit.text().strip())
