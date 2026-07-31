"""
Onboarding and on-demand dialog for Mac App Store Sandbox permissions.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QPushButton, QMessageBox
)
from PySide6.QtCore import Qt, QTimer
from ..core.i18n import tr
from ..platform.macos_sandbox import get_bookmark_manager


def _open_full_disk_access_settings() -> None:
    """Open macOS System Settings → Privacy & Security → Full Disk Access.

    Full Disk Access is a TCC permission that cannot be granted via
    NSOpenPanel.  The only way to request it is to direct the user to
    the System Settings pane.  The URL scheme works on macOS 13+ (Ventura)
    as well as older System Preferences (Monterey and below).
    """
    url = "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"
    try:
        subprocess.Popen(["open", url])
    except Exception as exc:  # noqa: BLE001
        print(f"[PermissionOnboarding] Failed to open system settings: {exc}")


class PermissionOnboardingDialog(QDialog):
    def __init__(self, parent=None, target_path: str | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Grant Filesystem Access"))
        self.setModal(True)
        self.resize(540, 340)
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

        # --- Full Disk Access (TCC) ---
        self.btn_fda = QPushButton(tr("Request Full Disk Access…"))
        self.btn_fda.setToolTip(
            tr("Opens macOS System Settings → Privacy & Security → Full Disk Access.\n"
               "Enable ATBCmder in the list, then return here and click Done.")
        )
        self.btn_fda.clicked.connect(self._request_full_disk_access)
        layout.addWidget(self.btn_fda)

        # --- External volumes via NSOpenPanel ---
        self.btn_volumes = QPushButton(tr("Grant Access to External Disks (/Volumes)"))
        self.btn_volumes.clicked.connect(self._grant_volumes)
        layout.addWidget(self.btn_volumes)

        # --- Specific target folder via NSOpenPanel ---
        if self.target_path and self.target_path not in ("/", "/Volumes"):
            self.btn_target = QPushButton(tr("Grant Access to Folder (%s)") % self.target_path)
            self.btn_target.clicked.connect(self._grant_target_deferred)
            layout.addWidget(self.btn_target)
        else:
            self.btn_target = None

        lbl_hint = QLabel(tr(
            "<i>Tip: Granting Full Disk Access is the most comprehensive option — "
            "it removes all sandbox restrictions for ATBCmder.</i>"
        ))
        lbl_hint.setWordWrap(True)
        lbl_hint.setStyleSheet("color: gray; font-size: 11px;")
        layout.addWidget(lbl_hint)

        layout.addStretch()

        btn_close = QPushButton(tr("Done"))
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

        self._update_button_states()

    # ------------------------------------------------------------------
    # Button state
    # ------------------------------------------------------------------

    def _update_button_states(self) -> None:
        # A cheap proxy for FDA: if / is readable, the user likely has FDA.
        if os.access("/", os.R_OK):
            self.btn_fda.setText(tr("Full Disk Access Granted ✓"))
            self.btn_fda.setEnabled(False)
        if os.access("/Volumes", os.R_OK):
            self.btn_volumes.setText(tr("External Disks Access Granted ✓"))
            self.btn_volumes.setEnabled(False)
        if self.btn_target and self.target_path and os.access(self.target_path, os.R_OK):
            self.btn_target.setText(tr("Folder Access Granted ✓"))
            self.btn_target.setEnabled(False)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _request_full_disk_access(self) -> None:
        """Open System Settings → Full Disk Access and instruct the user."""
        _open_full_disk_access_settings()
        QMessageBox.information(
            self,
            tr("Full Disk Access"),
            tr(
                "The macOS System Settings window has been opened to the Full Disk Access page.\n\n"
                "Please:\n"
                "  1. Find 'ATBCmder' in the list (click + to add it if missing).\n"
                "  2. Toggle the switch to ON.\n"
                "  3. Return here and click Done."
            )
        )
        # Re-check state in case the user already had FDA
        self._update_button_states()

    def _grant_volumes(self) -> None:
        mgr = get_bookmark_manager()
        if mgr.request_access("/Volumes", self):
            self._update_button_states()
        else:
            QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))

    def _grant_target_deferred(self) -> None:
        """Defer the NSOpenPanel call so the Qt event loop is idle first.

        Calling NSOpenPanel.runModal() synchronously from within a Qt signal
        handler can block Qt's native event processing and cause the UI to
        appear frozen.  Deferring via QTimer.singleShot(0) lets the current
        handler return before the modal sheet opens.
        """
        if self.btn_target:
            self.btn_target.setEnabled(False)
            self.btn_target.setText(tr("Opening file picker…"))
        QTimer.singleShot(0, self._grant_target)

    def _grant_target(self) -> None:
        if not self.target_path:
            return
        mgr = get_bookmark_manager()
        granted = mgr.request_access(self.target_path, self)
        if granted:
            self._update_button_states()
        else:
            # Re-enable button so user can try again
            if self.btn_target:
                self.btn_target.setText(tr("Grant Access to Folder (%s)") % self.target_path)
                self.btn_target.setEnabled(True)
            QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))
