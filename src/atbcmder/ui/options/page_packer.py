"""Packer/archive programs configuration page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QComboBox, QLineEdit, QLabel,
                                QVBoxLayout, QGroupBox, QCheckBox, QSpinBox,
                                QHBoxLayout, QPushButton, QFileDialog, QWidget)

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import tr


ARCHIVE_FORMATS = ["zip", "7z", "rar", "tar.gz", "tar.bz2", "tar.xz", "tar", "gz", "bz2", "xz"]


class PackerPage(BaseOptionsPage):
    """Packer/archive programs options page."""

    page_title = "Packer"
    page_category = "Programs"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Default format group
        self._fmt_group = QGroupBox()
        fmt_form = QFormLayout(self._fmt_group)
        self._format_combo = QComboBox()
        self._format_combo.addItems(ARCHIVE_FORMATS)
        self._format_combo.currentTextChanged.connect(self.mark_dirty)
        self._format_label = QLabel()
        fmt_form.addRow(self._format_label, self._format_combo)
        layout.addWidget(self._fmt_group)

        # External programs group
        self._prog_group = QGroupBox()
        prog_form = QFormLayout(self._prog_group)

        self._sevenzip_edit = self._make_browse_edit()
        self._sevenzip_label = QLabel()
        prog_form.addRow(self._sevenzip_label, self._sevenzip_edit)

        self._tar_edit = self._make_browse_edit()
        self._tar_label = QLabel()
        prog_form.addRow(self._tar_label, self._tar_edit)

        self._gzip_edit = self._make_browse_edit()
        self._gzip_label = QLabel()
        prog_form.addRow(self._gzip_label, self._gzip_edit)

        self._bzip2_edit = self._make_browse_edit()
        self._bzip2_label = QLabel()
        prog_form.addRow(self._bzip2_label, self._bzip2_edit)

        self._xz_edit = self._make_browse_edit()
        self._xz_label = QLabel()
        prog_form.addRow(self._xz_label, self._xz_edit)

        self._zip_edit = self._make_browse_edit()
        self._zip_label = QLabel()
        prog_form.addRow(self._zip_label, self._zip_edit)

        layout.addWidget(self._prog_group)

        # RAR packing runs RARLAB's rar tool; extraction is built in.
        self._rar_group = QGroupBox()
        rar_form = QFormLayout(self._rar_group)
        self._rar_edit = self._make_browse_edit()
        self._rar_edit.edit.textChanged.connect(self._update_rar_status)
        self._rar_label = QLabel()
        rar_form.addRow(self._rar_label, self._rar_edit)
        self._rar_status = QLabel()
        self._rar_status.setWordWrap(True)
        rar_form.addRow(self._rar_status)
        layout.addWidget(self._rar_group)

        # Compression group
        self._comp_group = QGroupBox()
        comp_form = QFormLayout(self._comp_group)

        self._level_spin = QSpinBox()
        self._level_spin.setRange(0, 9)
        self._level_spin.valueChanged.connect(self.mark_dirty)
        self._level_label = QLabel()
        comp_form.addRow(self._level_label, self._level_spin)

        self._encrypt_check = QCheckBox()
        self._encrypt_check.toggled.connect(self.mark_dirty)
        comp_form.addRow(self._encrypt_check)

        self._repeat_pw_check = QCheckBox()
        self._repeat_pw_check.toggled.connect(self.mark_dirty)
        comp_form.addRow(self._repeat_pw_check)

        self._overwrite_check = QCheckBox()
        self._overwrite_check.toggled.connect(self.mark_dirty)
        comp_form.addRow(self._overwrite_check)

        layout.addWidget(self._comp_group)
        layout.addStretch()

        # Archives are packed and unpacked by the built-in engine
        # (core/archive_drivers.py), so these settings have no effect yet.
        # Keep them visible but disabled instead of pretending they work.
        self._prog_group.setEnabled(False)
        self._repeat_pw_check.setEnabled(False)
        from atbcmder.platform.macos_sandbox import is_sandboxed
        self._sandboxed = is_sandboxed()
        # The App Store build may not run outside tools, so rar cannot pack there.
        self._rar_group.setEnabled(not self._sandboxed)
        self._encrypt_check.setEnabled(not self._sandboxed)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._fmt_group.setTitle(tr("Default Archive Format"))
        self._format_label.setText(tr("Default format:"))

        self._prog_group.setTitle(tr("External Archive Programs"))
        self._sevenzip_label.setText(tr("7za/7z path:"))
        self._tar_label.setText(tr("tar path:"))
        self._gzip_label.setText(tr("gzip path:"))
        self._bzip2_label.setText(tr("bzip2 path:"))
        self._xz_label.setText(tr("xz path:"))
        self._zip_label.setText(tr("zip path:"))

        self._comp_group.setTitle(tr("Compression"))
        self._level_label.setText(tr("Default compression level:"))
        self._encrypt_check.setText(tr("Encrypt archive header"))
        self._repeat_pw_check.setText(tr("Repeat password when packing"))
        self._overwrite_check.setText(tr("Overwrite on extract by default"))

        builtin_tip = tr("Archives are handled by the built-in engine, so external programs are not used.")
        self._prog_group.setToolTip(builtin_tip)
        for w in (self._sevenzip_edit, self._tar_edit, self._gzip_edit,
                  self._bzip2_edit, self._xz_edit, self._zip_edit):
            w.setToolTip(builtin_tip)
        self._rar_group.setTitle(tr("RAR Archives"))
        self._rar_label.setText(tr("rar path:"))
        if self._sandboxed:
            sandbox_tip = tr("Creating RAR archives is not available in the App Store version.")
            self._rar_group.setToolTip(sandbox_tip)
            self._rar_edit.setToolTip(sandbox_tip)
            self._encrypt_check.setToolTip(sandbox_tip)
        else:
            self._rar_edit.setToolTip(tr("Path to RARLAB's rar tool, used only to create RAR archives."))
            self._encrypt_check.setToolTip(tr("Hide file names too: applies to RAR archives created with a password."))
        self._update_rar_status()
        self._repeat_pw_check.setToolTip(tr("Not available yet: the password is entered once in the pack dialog."))

    def _update_rar_status(self, *_args: object) -> None:
        from atbcmder.core.archive_drivers import find_rar_executable
        if self._sandboxed:
            self._rar_status.setText(tr("Creating RAR archives is not available in the App Store version."))
            return
        found = find_rar_executable(self._rar_edit.text())
        if found:
            self._rar_status.setText(tr("Found: {path}").format(path=found))
        else:
            self._rar_status.setText(tr(
                "rar was not found. RAR archives can still be extracted; to create them, "
                "install rar (for example with \"brew install rar\")."))

    def _make_browse_edit(self) -> _BrowseWrapper:
        """Create a QLineEdit with a browse button."""
        wrapper = _BrowseWrapper(self)
        wrapper.edit.textChanged.connect(self.mark_dirty)
        wrapper.btn.clicked.connect(lambda: self._browse(wrapper.edit))
        return wrapper

    def _browse(self, edit: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Select executable"))
        if path:
            edit.setText(path)

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._format_combo.setCurrentText(cfg.get("packer", "default_format", default="zip"))
        self._sevenzip_edit.setText(cfg.get("packer", "seven_zip_path", default="7z"))
        self._tar_edit.setText(cfg.get("packer", "tar_path", default="tar"))
        self._gzip_edit.setText(cfg.get("packer", "gzip_path", default="gzip"))
        self._bzip2_edit.setText(cfg.get("packer", "bzip2_path", default="bzip2"))
        self._xz_edit.setText(cfg.get("packer", "xz_path", default="xz"))
        self._zip_edit.setText(cfg.get("packer", "zip_path", default="zip"))
        self._rar_edit.setText(cfg.get("packer", "rar_path", default="rar"))
        self._level_spin.setValue(cfg.get("packer", "compression_level", default=5))
        self._encrypt_check.setChecked(cfg.get("packer", "encrypt_header", default=False))
        self._repeat_pw_check.setChecked(cfg.get("packer", "repeat_password", default=True))
        self._overwrite_check.setChecked(cfg.get("packer", "extract_overwrite", default=False))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("packer", "default_format", self._format_combo.currentText())
        cfg.set("packer", "seven_zip_path", self._sevenzip_edit.text())
        cfg.set("packer", "tar_path", self._tar_edit.text())
        cfg.set("packer", "gzip_path", self._gzip_edit.text())
        cfg.set("packer", "bzip2_path", self._bzip2_edit.text())
        cfg.set("packer", "xz_path", self._xz_edit.text())
        cfg.set("packer", "zip_path", self._zip_edit.text())
        cfg.set("packer", "rar_path", self._rar_edit.text().strip() or "rar")
        cfg.set("packer", "compression_level", self._level_spin.value())
        cfg.set("packer", "encrypt_header", self._encrypt_check.isChecked())
        cfg.set("packer", "repeat_password", self._repeat_pw_check.isChecked())
        cfg.set("packer", "extract_overwrite", self._overwrite_check.isChecked())
        cfg.save()
        self.mark_clean()

    def reset_defaults(self) -> None:
        self.load_settings()


class _BrowseWrapper(QWidget):
    """Wrapper widget for QLineEdit + browse button."""
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.edit = QLineEdit()
        self.btn = QPushButton("...")
        self.btn.setMinimumWidth(36)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.edit)
        layout.addWidget(self.btn)

    def text(self) -> str:
        return self.edit.text()

    def setText(self, text: str) -> None:
        self.edit.setText(text)