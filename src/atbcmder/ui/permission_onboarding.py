"""
Onboarding and on-demand dialog for Mac App Store Sandbox permissions.
"""
from __future__ import annotations

import os
from pathlib import Path
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QPushButton, QMessageBox
)
from PySide6.QtCore import Qt
from ..core.i18n import tr
from ..platform.macos_sandbox import get_bookmark_manager


class PermissionOnboardingDialog(QDialog):
    def __init__(self, parent=None, target_path: str | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Grant Filesystem Access"))
        self.setModal(True)
        self.resize(520, 320)
        self.target_path = target_path

        layout = QVBoxLayout(self)

        lbl_title = QLabel(tr("Grant Filesystem Access"))
        lbl_title.setStyleSheet("font-size: 18px; font-weight: bold;")
        layout.addWidget(lbl_title)

        if target_path:
            desc_text = tr(
                "ATBCmder requires your permission to access the following location:\n\n"
                "%s\n\n"
                "Please choose an authorization option below to grant access."
            ) % target_path
        else:
            desc_text = tr(
                "Because this version of ATBCmder is distributed via the Mac App Store, "
                "it runs inside a secure Sandbox.\n\n"
                "To function properly as a file manager, it needs your permission to access "
                "critical folders. Please click the buttons below to grant access."
            )

        lbl_desc = QLabel(desc_text)
        lbl_desc.setWordWrap(True)
        layout.addWidget(lbl_desc)

        self.btn_root = QPushButton(tr("Grant Full Disk Access (/)"))
        self.btn_root.clicked.connect(self._grant_root)
        layout.addWidget(self.btn_root)

        self.btn_volumes = QPushButton(tr("Grant Access to External Disks (/Volumes)"))
        self.btn_volumes.clicked.connect(self._grant_volumes)
        layout.addWidget(self.btn_volumes)

        if self.target_path and self.target_path not in ("/", "/Volumes"):
            self.btn_target = QPushButton(tr("Grant Access to Folder (%s)") % self.target_path)
            self.btn_target.clicked.connect(self._grant_target)
            layout.addWidget(self.btn_target)
        else:
            self.btn_target = None

        layout.addStretch()

        btn_close = QPushButton(tr("Done"))
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

        self._update_button_states()

    def _update_button_states(self) -> None:
        if os.access("/", os.R_OK):
            self.btn_root.setText(tr("Full Disk Access Granted (/)"))
            self.btn_root.setEnabled(False)
        if os.access("/Volumes", os.R_OK):
            self.btn_volumes.setText(tr("External Disks Access Granted (/Volumes)"))
            self.btn_volumes.setEnabled(False)
        if self.btn_target and self.target_path and os.access(self.target_path, os.R_OK):
            self.btn_target.setText(tr("Folder Access Granted (%s)") % self.target_path)
            self.btn_target.setEnabled(False)

    def _grant_root(self) -> None:
        mgr = get_bookmark_manager()
        if mgr.request_access("/", self):
            self._update_button_states()
        else:
            QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))

    def _grant_volumes(self) -> None:
        mgr = get_bookmark_manager()
        if mgr.request_access("/Volumes", self):
            self._update_button_states()
        else:
            QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))

    def _grant_target(self) -> None:
        if not self.target_path:
            return
        mgr = get_bookmark_manager()
        if mgr.request_access(self.target_path, self):
            self._update_button_states()
        else:
            QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))
