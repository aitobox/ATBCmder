"""
File Properties and Attributes Dialog (cm_FileProperties / ffileproperties.pas).
Displays metadata (size, path, times) and allows editing permissions (chmod) and ownership (chown).
"""
from __future__ import annotations

import os
import sys
import stat
import datetime
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QCheckBox, QGroupBox, QFormLayout, QDialogButtonBox, QMessageBox,
    QLineEdit
)

from ..core.i18n import safe_tr, tr


class PropertiesDialog(QDialog):
    """
    File Properties dialog supporting unix chmod permissions and metadata review.
    """
    def __init__(self, filepath: str, parent=None) -> None:
        super().__init__(parent)
        self.filepath = filepath
        self.setWindowTitle(safe_tr("Properties - %s", os.path.basename(filepath)))
        self.resize(450, 440)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        layout = QVBoxLayout(self)

        # Metadata section
        self.meta_group = QGroupBox(tr("Metadata"), self)
        meta_form = QFormLayout(self.meta_group)
        from .typography import configure_form
        configure_form(meta_form)

        self.path_lbl = QLabel(filepath, self.meta_group)
        self.path_lbl.setWordWrap(True)
        self.lbl_full_path = QLabel(tr("Full Path:"))
        meta_form.addRow(self.lbl_full_path, self.path_lbl)

        # Read stats
        try:
            self.st = os.stat(filepath, follow_symlinks=False)
            size_str = f"{self.st.st_size} bytes"
            mtime_str = datetime.datetime.fromtimestamp(self.st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            atime_str = datetime.datetime.fromtimestamp(self.st.st_atime).strftime("%Y-%m-%d %H:%M:%S")

            btime = getattr(self.st, "st_birthtime", None)
            if btime is None and sys.platform == "win32":
                btime = getattr(self.st, "st_ctime", None)

            self._btime_available = False
            if btime is not None and btime > 0:
                try:
                    btime_str = datetime.datetime.fromtimestamp(btime).strftime("%Y-%m-%d %H:%M:%S")
                    self._btime_available = True
                except (ValueError, OSError):
                    btime_str = tr("N/A")
            else:
                btime_str = tr("N/A")

            mode = self.st.st_mode
        except OSError as e:
            QMessageBox.critical(self, tr("Error"), safe_tr("Could not read properties:\n%s", str(e)))
            self.reject()
            return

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

        # Octal representation QLineEdit
        self.octal_input = QLineEdit(oct(mode & 0o777)[2:], self.perm_group)
        self.octal_input.textChanged.connect(self._on_octal_changed)

        octal_layout = QHBoxLayout()
        self.lbl_octal_mode = QLabel(tr("Octal Mode:"))
        octal_layout.addWidget(self.lbl_octal_mode)
        octal_layout.addWidget(self.octal_input)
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
            
        # Dialog Button Box
        self.btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            self
        )
        self.btn_box.accepted.connect(self.accept)
        self.btn_box.rejected.connect(self.reject)
        layout.addWidget(self.btn_box)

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
        # Calculate new octal value based on checkboxes
        mode = 0
        if self.chk_owner_read.isChecked(): mode |= stat.S_IRUSR
        if self.chk_owner_write.isChecked(): mode |= stat.S_IWUSR
        if self.chk_owner_exec.isChecked(): mode |= stat.S_IXUSR
        
        if self.chk_group_read.isChecked(): mode |= stat.S_IRGRP
        if self.chk_group_write.isChecked(): mode |= stat.S_IWGRP
        if self.chk_group_exec.isChecked(): mode |= stat.S_IXGRP
        
        if self.chk_other_read.isChecked(): mode |= stat.S_IROTH
        if self.chk_other_write.isChecked(): mode |= stat.S_IWOTH
        if self.chk_other_exec.isChecked(): mode |= stat.S_IXOTH
        
        self.octal_input.blockSignals(True)
        self.octal_input.setText(oct(mode)[2:])
        self.octal_input.blockSignals(False)

    def _on_octal_changed(self, text: str) -> None:
        try:
            mode = int(text, 8)
            self.chk_owner_read.blockSignals(True)
            self.chk_owner_write.blockSignals(True)
            self.chk_owner_exec.blockSignals(True)
            self.chk_group_read.blockSignals(True)
            self.chk_group_write.blockSignals(True)
            self.chk_group_exec.blockSignals(True)
            self.chk_other_read.blockSignals(True)
            self.chk_other_write.blockSignals(True)
            self.chk_other_exec.blockSignals(True)
            
            self._update_checkboxes_from_mode(mode)
            
            self.chk_owner_read.blockSignals(False)
            self.chk_owner_write.blockSignals(False)
            self.chk_owner_exec.blockSignals(False)
            self.chk_group_read.blockSignals(False)
            self.chk_group_write.blockSignals(False)
            self.chk_group_exec.blockSignals(False)
            self.chk_other_read.blockSignals(False)
            self.chk_other_write.blockSignals(False)
            self.chk_other_exec.blockSignals(False)
        except ValueError:
            pass

    def accept(self) -> None:
        mode = 0
        if self.chk_owner_read.isChecked(): mode |= stat.S_IRUSR
        if self.chk_owner_write.isChecked(): mode |= stat.S_IWUSR
        if self.chk_owner_exec.isChecked(): mode |= stat.S_IXUSR
        
        if self.chk_group_read.isChecked(): mode |= stat.S_IRGRP
        if self.chk_group_write.isChecked(): mode |= stat.S_IWGRP
        if self.chk_group_exec.isChecked(): mode |= stat.S_IXGRP
        
        if self.chk_other_read.isChecked(): mode |= stat.S_IROTH
        if self.chk_other_write.isChecked(): mode |= stat.S_IWOTH
        if self.chk_other_exec.isChecked(): mode |= stat.S_IXOTH
        
        try:
            os.chmod(self.filepath, mode)
            super().accept()
        except Exception as e:
            QMessageBox.critical(self, tr("Error Applying Permissions"), str(e))

    def retranslate_ui(self) -> None:
        self.setWindowTitle(safe_tr("Properties - %s", os.path.basename(self.filepath)))
        self.meta_group.setTitle(tr("Metadata"))
        self.lbl_full_path.setText(tr("Full Path:"))
        self.lbl_size.setText(tr("Size:"))
        self.lbl_created.setText(tr("Created:"))
        self.lbl_modified.setText(tr("Last Modified:"))
        self.lbl_accessed.setText(tr("Last Accessed:"))
        if not self._btime_available:
            self.btime_value_lbl.setText(tr("N/A"))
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
