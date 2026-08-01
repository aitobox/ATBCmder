"""Onboarding and on-demand dialog for macOS filesystem permissions."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.i18n import tr
from ..platform.macos import open_full_disk_access_settings
from ..platform.macos_sandbox import get_bookmark_manager, is_sandboxed


class PermissionOnboardingDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None = None,
        target_path: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Grant Filesystem Access"))
        self.setModal(True)
        self.resize(540, 340)
        self.target_path = target_path
        self._sandboxed = is_sandboxed()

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
        elif self._sandboxed:
            desc_text = tr(
                "Because this version of ATBCmder is distributed via the Mac App Store, "
                "it runs inside a secure Sandbox.\n\n"
                "To function properly as a file manager, it needs your permission to access "
                "critical folders. Please click the buttons below to grant access."
            )
        else:
            desc_text = tr(
                "macOS protects some user data separately from normal filesystem permissions.\n\n"
                "You can open System Settings below and manually allow ATBCmder to access "
                "protected data."
            )

        lbl_desc = QLabel(desc_text)
        lbl_desc.setWordWrap(True)
        layout.addWidget(lbl_desc)

        if self._sandboxed:
            self.btn_root: QPushButton | None = QPushButton(
                tr("Grant Access to Root Directory (/)")
            )
            self.btn_root.clicked.connect(self._grant_root_deferred)
            layout.addWidget(self.btn_root)
        else:
            self.btn_root = None

        self.btn_fda = QPushButton(tr("Open Full Disk Access Settings…"))
        self.btn_fda.setToolTip(
            tr(
                "Opens macOS System Settings → Privacy & Security → Full Disk Access.\n"
                "macOS requires this permission to be enabled manually."
            )
        )
        self.btn_fda.clicked.connect(self._request_full_disk_access)
        layout.addWidget(self.btn_fda)

        if self._sandboxed:
            self.btn_volumes: QPushButton | None = QPushButton(
                tr("Grant Access to External Disks (/Volumes)")
            )
            self.btn_volumes.clicked.connect(self._grant_volumes)
            layout.addWidget(self.btn_volumes)
        else:
            self.btn_volumes = None

        # --- Specific target folder via NSOpenPanel ---
        if (
            self._sandboxed
            and self.target_path
            and self.target_path not in ("/", "/Volumes")
        ):
            self.btn_target = QPushButton(tr("Grant Access to Folder (%s)") % self.target_path)
            self.btn_target.clicked.connect(self._grant_target_deferred)
            layout.addWidget(self.btn_target)
        else:
            self.btn_target = None

        if self._sandboxed:
            hint_text = tr(
                "<i>Root directory access is required by the App Sandbox. Full Disk Access "
                "is a separate macOS permission for protected user data.</i>"
            )
        else:
            hint_text = tr(
                "<i>macOS does not provide an API for granting Full Disk Access. "
                "It must be enabled manually in System Settings.</i>"
            )
        lbl_hint = QLabel(hint_text)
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
        if not self._sandboxed:
            return

        mgr = get_bookmark_manager()
        if self.btn_root and mgr.has_access_to("/"):
            self.btn_root.setText(tr("Root Directory Access Granted"))
            self.btn_root.setEnabled(False)
        if self.btn_volumes and mgr.has_access_to("/Volumes"):
            self.btn_volumes.setText(tr("External Disks Access Granted ✓"))
            self.btn_volumes.setEnabled(False)
        if self.btn_target and self.target_path and mgr.has_access_to(self.target_path):
            self.btn_target.setText(tr("Folder Access Granted ✓"))
            self.btn_target.setEnabled(False)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _request_full_disk_access(self) -> None:
        if open_full_disk_access_settings():
            return
        QMessageBox.warning(
            self,
            tr("Unable to Open System Settings"),
            tr(
                "Open System Settings → Privacy & Security → Full Disk Access, "
                "then enable ATBCmder manually."
            ),
        )

    def _grant_root_deferred(self) -> None:
        if self.btn_root:
            self.btn_root.setEnabled(False)
            self.btn_root.setText(tr("Opening file picker…"))
        QTimer.singleShot(0, self._grant_root)

    def _grant_root(self) -> None:
        mgr = get_bookmark_manager()
        if mgr.request_access("/", self):
            self._update_button_states()
            return
        if self.btn_root:
            self.btn_root.setText(tr("Grant Access to Root Directory (/)"))
            self.btn_root.setEnabled(True)
        QMessageBox.warning(self, tr("Access Denied"), tr("Permission was not granted."))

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
