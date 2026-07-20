"""
First-launch onboarding dialog for Mac App Store Sandbox permissions.
"""
from __future__ import annotations
from pathlib import Path
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QPushButton, QMessageBox
)
from PySide6.QtCore import Qt
from ..core.i18n import tr
from ..platform.macos_sandbox import get_bookmark_manager

class PermissionOnboardingDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Grant Filesystem Access"))
        self.setModal(True)
        self.resize(500, 300)
        
        layout = QVBoxLayout(self)
        
        lbl_title = QLabel(tr("Welcome to ATBCmder!"))
        lbl_title.setStyleSheet("font-size: 18px; font-weight: bold;")
        layout.addWidget(lbl_title)
        
        lbl_desc = QLabel(tr(
            "Because this version of ATBCmder is distributed via the Mac App Store, "
            "it runs inside a secure Sandbox.\n\n"
            "To function properly as a file manager, it needs your permission to access "
            "critical folders. Please click the buttons below to grant access."
        ))
        lbl_desc.setWordWrap(True)
        layout.addWidget(lbl_desc)
        
        self.btn_home = QPushButton(tr("Grant Access to Home (~)"))
        self.btn_home.clicked.connect(self._grant_home)
        layout.addWidget(self.btn_home)
        
        self.btn_volumes = QPushButton(tr("Grant Access to External Disks (/Volumes)"))
        self.btn_volumes.clicked.connect(self._grant_volumes)
        layout.addWidget(self.btn_volumes)
        
        layout.addStretch()
        
        btn_close = QPushButton(tr("Done"))
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

    def _grant_home(self) -> None:
        mgr = get_bookmark_manager()
        if mgr.request_access(str(Path.home()), self):
            self.btn_home.setEnabled(False)
            self.btn_home.setText(tr("Home Access Granted"))
        else:
            QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))

    def _grant_volumes(self) -> None:
        mgr = get_bookmark_manager()
        if mgr.request_access("/Volumes", self):
            self.btn_volumes.setEnabled(False)
            self.btn_volumes.setText(tr("External Disks Granted"))
        else:
            QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))
