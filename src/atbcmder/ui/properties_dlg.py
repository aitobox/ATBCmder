"""
File Properties and Attributes Dialog (cm_FileProperties / ffileproperties.pas).
Displays metadata (size, path, times) and allows editing permissions (chmod) and ownership (chown).
"""
from __future__ import annotations

import os
import sys
import stat
import datetime
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QCheckBox, QGroupBox, QFormLayout, QDialogButtonBox, QMessageBox,
    QLineEdit, QSizePolicy
)

from ..core.i18n import safe_tr, tr
from atbcmder.core.theme_metrics import base_font_size, insets, space
from .dialog_chrome import DialogHeaderBar, make_hairline_divider
from .typography import monospace_font


class PropertiesDialog(QDialog):
    """
    File Properties dialog supporting unix chmod permissions and metadata review.
    """
    def __init__(self, filepath: str, parent=None) -> None:
        super().__init__(parent)
        self.filepath = filepath
        self.setWindowTitle(safe_tr("Properties - %s", os.path.basename(filepath)))
        self.resize(480, 460)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        self.st: os.stat_result | None = None
        self._stat_available: bool = False
        self._stat_error: str | None = None
        self._is_symlink: bool = False
        self._btime_available: bool = False
        self._special_mode_bits: int = 0
        self._last_path_avail_w: int = -1

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            symbol_name="folder" if os.path.isdir(filepath) else "document",
            title=self._header_title_text(),
            subtitle=os.path.dirname(filepath.rstrip(os.sep)) or filepath,
            parent=self,
        )
        layout.addWidget(self._header_bar)

        # Metadata section
        self.meta_group = QGroupBox(tr("Metadata"), self)
        meta_form = QFormLayout(self.meta_group)
        from .typography import configure_form
        configure_form(meta_form)

        self.path_lbl = QLabel(filepath, self.meta_group)
        self.path_lbl.setWordWrap(True)
        self.path_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.path_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.path_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.path_lbl.setContentsMargins(*insets("none", "xxs", "none", "xs"))
        self.path_lbl.setMinimumWidth(260)
        self.lbl_full_path = QLabel(tr("Full Path:"))
        meta_form.addRow(self.lbl_full_path, self.path_lbl)

        # Read stats (always build complete widget tree even on OSError)
        try:
            self.st = os.stat(filepath, follow_symlinks=False)
            self._stat_available = True
            mode = self.st.st_mode
            self._is_symlink = stat.S_ISLNK(mode)
            self._special_mode_bits = mode & 0o7000
            size_str = f"{self.st.st_size} {tr('bytes')}"
            mtime_str = datetime.datetime.fromtimestamp(self.st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            atime_str = datetime.datetime.fromtimestamp(self.st.st_atime).strftime("%Y-%m-%d %H:%M:%S")

            btime = getattr(self.st, "st_birthtime", None)
            if btime is None and sys.platform == "win32":
                btime = getattr(self.st, "st_ctime", None)

            if btime is not None and btime > 0:
                try:
                    btime_str = datetime.datetime.fromtimestamp(btime).strftime("%Y-%m-%d %H:%M:%S")
                    self._btime_available = True
                except (ValueError, OSError):
                    btime_str = tr("N/A")
            else:
                btime_str = tr("N/A")
        except OSError as exc:
            self._stat_error = str(exc)
            mode = 0
            na_text = tr("N/A")
            size_str = na_text
            btime_str = na_text
            mtime_str = na_text
            atime_str = na_text

        self.size_value_lbl = QLabel(size_str, self.meta_group)
        self.btime_value_lbl = QLabel(btime_str, self.meta_group)
        self.mtime_value_lbl = QLabel(mtime_str, self.meta_group)
        self.atime_value_lbl = QLabel(atime_str, self.meta_group)
        self.lbl_size = QLabel(tr("Size:"))
        self.lbl_created = QLabel(tr("Created:"))
        self.lbl_modified = QLabel(tr("Last Modified:"))
        self.lbl_accessed = QLabel(tr("Last Accessed:"))
        meta_form.addRow(self.lbl_size, self.size_value_lbl)
        meta_form.addRow(self.lbl_created, self.btime_value_lbl)
        meta_form.addRow(self.lbl_modified, self.mtime_value_lbl)
        meta_form.addRow(self.lbl_accessed, self.atime_value_lbl)

        layout.addWidget(self.meta_group)

        # Permissions section (chmod)
        self.perm_group = QGroupBox(tr("Permissions (UNIX)"), self)
        perm_layout = QVBoxLayout(self.perm_group)

        # Octal representation QLineEdit (preserve special mode bits 0o7777)
        self.octal_input = QLineEdit(self._format_octal_mode(mode), self.perm_group)
        octal_pt = self.octal_input.font().pointSize()
        self.octal_input.setFont(monospace_font(octal_pt if octal_pt > 0 else base_font_size()))
        self.octal_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.octal_input.setFixedWidth(
            self.octal_input.fontMetrics().horizontalAdvance("00000") + 2 * space("xxl")
        )
        self.octal_input.textChanged.connect(self._on_octal_changed)

        octal_layout = QHBoxLayout()
        octal_layout.setSpacing(space("md"))
        self.lbl_octal_mode = QLabel(tr("Octal Mode:"))
        octal_layout.addWidget(self.lbl_octal_mode)
        octal_layout.addWidget(self.octal_input)
        octal_layout.addStretch()
        perm_layout.addLayout(octal_layout)

        # Checkbox matrix
        matrix_layout = QHBoxLayout()

        # Owner Checkboxes
        self.owner_box = QGroupBox(tr("Owner"), self.perm_group)
        owner_form = QFormLayout(self.owner_box)
        from .typography import configure_form
        configure_form(owner_form)
        self.chk_owner_read = QCheckBox(tr("Read"), self.owner_box)
        self.chk_owner_write = QCheckBox(tr("Write"), self.owner_box)
        self.chk_owner_exec = QCheckBox(tr("Execute"), self.owner_box)
        owner_form.addRow(self.chk_owner_read)
        owner_form.addRow(self.chk_owner_write)
        owner_form.addRow(self.chk_owner_exec)
        matrix_layout.addWidget(self.owner_box)

        # Group Checkboxes
        self.group_box = QGroupBox(tr("Group"), self.perm_group)
        group_form = QFormLayout(self.group_box)
        from .typography import configure_form
        configure_form(group_form)
        self.chk_group_read = QCheckBox(tr("Read"), self.group_box)
        self.chk_group_write = QCheckBox(tr("Write"), self.group_box)
        self.chk_group_exec = QCheckBox(tr("Execute"), self.group_box)
        group_form.addRow(self.chk_group_read)
        group_form.addRow(self.chk_group_write)
        group_form.addRow(self.chk_group_exec)
        matrix_layout.addWidget(self.group_box)

        # Others Checkboxes
        self.other_box = QGroupBox(tr("Others"), self.perm_group)
        other_form = QFormLayout(self.other_box)
        from .typography import configure_form
        configure_form(other_form)
        self.chk_other_read = QCheckBox(tr("Read"), self.other_box)
        self.chk_other_write = QCheckBox(tr("Write"), self.other_box)
        self.chk_other_exec = QCheckBox(tr("Execute"), self.other_box)
        other_form.addRow(self.chk_other_read)
        other_form.addRow(self.chk_other_write)
        other_form.addRow(self.chk_other_exec)
        matrix_layout.addWidget(self.other_box)

        perm_layout.addLayout(matrix_layout)
        layout.addWidget(self.perm_group)
        
        # Sync checkboxes to octal
        self._update_checkboxes_from_mode(mode)
        
        # Connect checkboxes
        for cb in [self.chk_owner_read, self.chk_owner_write, self.chk_owner_exec,
                   self.chk_group_read, self.chk_group_write, self.chk_group_exec,
                   self.chk_other_read, self.chk_other_write, self.chk_other_exec]:
            cb.stateChanged.connect(self._on_checkbox_toggled)

        if not self._stat_available:
            self.perm_group.setEnabled(False)
            self.perm_group.setToolTip(safe_tr("Could not read properties:\n%s", self._stat_error or ""))
        elif self._is_symlink:
            # Never follow symlinks on chmod after lstat
            self.perm_group.setEnabled(False)
            self.perm_group.setToolTip(tr("Symbolic Link"))
            
        # Dialog Button Box
        self.btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self
        )
        self.btn_box.accepted.connect(self.accept)
        self.btn_box.rejected.connect(self.reject)
        layout.addWidget(make_hairline_divider(self))
        layout.addWidget(self.btn_box)

        self._update_path_label_height(force=True)
        self.adjustSize()

    @staticmethod
    def _format_octal_mode(mode: int) -> str:
        """Format Unix mode preserving special bits (0o7777)."""
        full = mode & 0o7777
        if full & 0o7000:
            return f"{full:04o}"
        return f"{full & 0o777:03o}"

    def _header_title_text(self) -> str:
        return os.path.basename(self.filepath.rstrip(os.sep)) or self.filepath

    def _update_path_label_height(self, force: bool = False) -> None:
        """Ensure Full Path label reserves enough height for wrapped lines and bottom descenders."""
        avail_w = max(260, self.path_lbl.width())
        if not force and avail_w == self._last_path_avail_w:
            return
        self._last_path_avail_w = avail_w
        # Reset minimumHeight before querying heightForWidth so QLabel does not
        # feed its previous minimumHeight back into the next calculation.
        self.path_lbl.setMinimumHeight(0)
        fm_h = self.path_lbl.fontMetrics().height()
        hfw = self.path_lbl.heightForWidth(avail_w)
        needed = max(fm_h + 6, hfw if hfw > 0 else fm_h + 6)
        self.path_lbl.setMinimumHeight(needed)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "path_lbl"):
            self._update_path_label_height()

    def _current_rwx_mode(self) -> int:
        mode = 0
        if self.chk_owner_read.isChecked():
            mode |= stat.S_IRUSR
        if self.chk_owner_write.isChecked():
            mode |= stat.S_IWUSR
        if self.chk_owner_exec.isChecked():
            mode |= stat.S_IXUSR

        if self.chk_group_read.isChecked():
            mode |= stat.S_IRGRP
        if self.chk_group_write.isChecked():
            mode |= stat.S_IWGRP
        if self.chk_group_exec.isChecked():
            mode |= stat.S_IXGRP

        if self.chk_other_read.isChecked():
            mode |= stat.S_IROTH
        if self.chk_other_write.isChecked():
            mode |= stat.S_IWOTH
        if self.chk_other_exec.isChecked():
            mode |= stat.S_IXOTH
        return mode

    def _update_checkboxes_from_mode(self, mode: int) -> None:
        self.chk_owner_read.setChecked(bool(mode & stat.S_IRUSR))
        self.chk_owner_write.setChecked(bool(mode & stat.S_IWUSR))
        self.chk_owner_exec.setChecked(bool(mode & stat.S_IXUSR))
        
        self.chk_group_read.setChecked(bool(mode & stat.S_IRGRP))
        self.chk_group_write.setChecked(bool(mode & stat.S_IWGRP))
        self.chk_group_exec.setChecked(bool(mode & stat.S_IXGRP))
        
        self.chk_other_read.setChecked(bool(mode & stat.S_IROTH))
        self.chk_other_write.setChecked(bool(mode & stat.S_IWOTH))
        self.chk_other_exec.setChecked(bool(mode & stat.S_IXOTH))

    def _on_checkbox_toggled(self) -> None:
        # Calculate new octal value based on checkboxes while preserving special mode bits
        mode = self._special_mode_bits | self._current_rwx_mode()
        self.octal_input.blockSignals(True)
        self.octal_input.setText(self._format_octal_mode(mode))
        self.octal_input.blockSignals(False)

    def _on_octal_changed(self, text: str) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        try:
            mode = int(cleaned, 8)
        except ValueError:
            return
        if not 0 <= mode <= 0o7777:
            return
        self._special_mode_bits = mode & 0o7000
        checkboxes = (
            self.chk_owner_read, self.chk_owner_write, self.chk_owner_exec,
            self.chk_group_read, self.chk_group_write, self.chk_group_exec,
            self.chk_other_read, self.chk_other_write, self.chk_other_exec,
        )
        for cb in checkboxes:
            cb.blockSignals(True)
        try:
            self._update_checkboxes_from_mode(mode)
        finally:
            for cb in checkboxes:
                cb.blockSignals(False)

    def accept(self) -> None:
        if not self._stat_available or self._is_symlink:
            super().accept()
            return
        mode = self._special_mode_bits | self._current_rwx_mode()
        try:
            os.chmod(self.filepath, mode)
            super().accept()
        except Exception as e:
            QMessageBox.critical(self, tr("Error Applying Permissions"), str(e))

    def retranslate_ui(self) -> None:
        self.setWindowTitle(safe_tr("Properties - %s", os.path.basename(self.filepath)))
        self._header_bar.set_title(self._header_title_text())
        self.meta_group.setTitle(tr("Metadata"))
        self.lbl_full_path.setText(tr("Full Path:"))
        self.lbl_size.setText(tr("Size:"))
        self.lbl_created.setText(tr("Created:"))
        self.lbl_modified.setText(tr("Last Modified:"))
        self.lbl_accessed.setText(tr("Last Accessed:"))
        if self._stat_available and self.st is not None:
            self.size_value_lbl.setText(f"{self.st.st_size} {tr('bytes')}")
        else:
            na_text = tr("N/A")
            self.size_value_lbl.setText(na_text)
            self.mtime_value_lbl.setText(na_text)
            self.atime_value_lbl.setText(na_text)
            self.perm_group.setToolTip(safe_tr("Could not read properties:\n%s", self._stat_error or ""))
        if not self._btime_available:
            self.btime_value_lbl.setText(tr("N/A"))
        if self._stat_available and self._is_symlink:
            self.perm_group.setToolTip(tr("Symbolic Link"))
        self.perm_group.setTitle(tr("Permissions (UNIX)"))
        self.lbl_octal_mode.setText(tr("Octal Mode:"))
        self.owner_box.setTitle(tr("Owner"))
        self.group_box.setTitle(tr("Group"))
        self.other_box.setTitle(tr("Others"))
        self.chk_owner_read.setText(tr("Read"))
        self.chk_owner_write.setText(tr("Write"))
        self.chk_owner_exec.setText(tr("Execute"))
        self.chk_group_read.setText(tr("Read"))
        self.chk_group_write.setText(tr("Write"))
        self.chk_group_exec.setText(tr("Execute"))
        self.chk_other_read.setText(tr("Read"))
        self.chk_other_write.setText(tr("Write"))
        self.chk_other_exec.setText(tr("Execute"))
        self._update_path_label_height(force=True)
