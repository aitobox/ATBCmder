"""Upgrade dialogs for ATBCmder.

Provides two dialogs:

- :class:`CheckUpdateDialog` — checks for a new version in the background,
  then either offers to download it or informs the user they are up to date.
- :class:`DownloadProgressDialog` — downloads the update in the background,
  shows live progress, and optionally installs the DMG on completion.
"""
from __future__ import annotations

import os
import tempfile
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from atbcmder.core.config import Config
from atbcmder.core.i18n import tr
from atbcmder.core.upgrade_manager import (
    DownloadWorker,
    FetchWorker,
    VersionInfo,
    compare_versions,
    install_dmg,
)
from atbcmder.core.version_manager import get_current_version


class CheckUpdateDialog(QDialog):
    """Modal dialog that checks for a newer ATBCmder release.

    State machine:
        checking → up_to_date | update_available | error

    On open the dialog fires a :class:`FetchWorker` after 100 ms so the UI
    is rendered before the network request starts.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Check for Updates"))
        self.setFixedSize(380, 180)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(16, 16, 16, 16)

        self.status_label = QLabel(tr("Checking for updates..."), self)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.action_btn = QPushButton(tr("Download and Install"), self)
        self.action_btn.hide()
        self.action_btn.clicked.connect(self.start_download)
        btn_layout.addWidget(self.action_btn)

        self.cancel_btn = QPushButton(tr("Cancel"), self)
        self.cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.cancel_btn)

        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        self.worker: FetchWorker | None = None
        self.latest_info: VersionInfo | None = None

        # Delay the network call so the dialog paints first.
        QTimer.singleShot(100, self.start_check)

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def start_check(self) -> None:
        """Kick off the background version check."""
        url: str = Config().get("upgrade", "check_url", default="")
        if not url:
            self.show_error(tr("Update URL not configured."))
            return

        self.worker = FetchWorker(url)
        self.worker.result_ready.connect(self.on_result)
        self.worker.error.connect(self.show_error)
        self.worker.start()

    def on_result(self, info: VersionInfo | None) -> None:
        """Handle the result from :class:`FetchWorker`.

        Args:
            info: :class:`VersionInfo` from the remote check, or ``None``
                  when no parseable DMG was found on the releases page.
        """
        current = get_current_version()
        
        if not info:
            self.status_label.setText(
                f"{tr('You are up to date.')}\n"
                f"{tr('Current version:')} {current}"
            )
            return

        if compare_versions(info.version, current) > 0:
            self.latest_info = info
            self.status_label.setText(
                f"{tr('New version available:')} {info.version}\n"
                f"{tr('Current version:')} {current}"
            )
            self.action_btn.show()
        else:
            self.status_label.setText(
                f"{tr('You are up to date.')}\n"
                f"{tr('Current version:')} {current}"
            )

    def show_error(self, msg: str) -> None:
        """Display *msg* in the status label (does not close the dialog)."""
        self.status_label.setText(
            f"{tr('Error checking for updates:')}\n{msg}"
        )

    def start_download(self) -> None:
        """Accept this dialog and open the download progress dialog."""
        self.accept()
        dlg = DownloadProgressDialog(self.latest_info, self.parent())
        dlg.exec()


# ---------------------------------------------------------------------------
# DownloadProgressDialog
# ---------------------------------------------------------------------------


class DownloadProgressDialog(QDialog):
    """Modal dialog that downloads an update DMG and optionally installs it.

    Shows a progress bar, downloaded/total sizes, and transfer speed.
    Fires :class:`DownloadWorker` after 100 ms so the dialog is visible first.
    """

    def __init__(self, info: VersionInfo, parent=None) -> None:
        super().__init__(parent)
        self.info = info
        self.setWindowTitle(tr("Downloading Update"))
        self.setFixedSize(420, 160)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(16, 16, 16, 16)

        self.label = QLabel(
            f"{tr('Downloading:')} {info.filename}", self
        )
        self.label.setWordWrap(True)
        layout.addWidget(self.label)

        self.progress = QProgressBar(self)
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.stats_label = QLabel("0.0 MB / 0.0 MB  --  0.0 KB/s", self)
        self.stats_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.stats_label)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.cancel_btn = QPushButton(tr("Cancel"), self)
        self.cancel_btn.clicked.connect(self.cancel_download)
        btn_layout.addWidget(self.cancel_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        # Track start time; reset again when worker actually begins.
        self.start_time: float = time.time()
        self.worker: DownloadWorker | None = None
        self.dest_path: str = ""

        QTimer.singleShot(100, self._start_download_worker)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _start_download_worker(self) -> None:
        """Resolve destination path, create and start :class:`DownloadWorker`."""
        dest_dir: str = Config().get("upgrade", "download_dir", default="")
        if not dest_dir:
            dest_dir = tempfile.gettempdir()

        self.dest_path = os.path.join(dest_dir, self.info.filename)
        self.worker = DownloadWorker(self.info.download_url, self.dest_path)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished.connect(self.on_finished)
        self.worker.error.connect(self.on_error)
        # Reset start time just before the transfer begins.
        self.start_time = time.time()
        self.worker.start()

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def on_progress(self, downloaded: int, total: int) -> None:
        """Update progress bar and stats label.

        Args:
            downloaded: Bytes received so far.
            total:      Expected file size in bytes, or 0 if unknown.
        """
        if total > 0:
            self.progress.setRange(0, 1000)
            pct = min(1000, max(0, int((downloaded / total) * 1000)))
            self.progress.setValue(pct)
        else:
            # Indeterminate — keep the bar busy-spinning.
            self.progress.setRange(0, 0)

        elapsed = time.time() - self.start_time
        speed_kbs: float = (downloaded / 1024) / elapsed if elapsed > 0 else 0.0

        dl_mb = downloaded / (1024 * 1024)
        tot_mb = total / (1024 * 1024) if total > 0 else 0.0

        self.stats_label.setText(
            f"{dl_mb:.1f} MB / {tot_mb:.1f} MB  --  {speed_kbs:.1f} KB/s"
        )

    def cancel_download(self) -> None:
        """Cancel the in-progress download and close the dialog."""
        if self.worker is not None:
            self.worker.cancel()
        self.reject()

    def on_finished(self, path: str) -> None:
        """Ask the user whether to install the update.

        Args:
            path: Absolute path to the downloaded DMG file.
        """
        reply = QMessageBox.question(
            self,
            tr("Download Complete"),
            tr("Update downloaded successfully. Do you want to install it now?\n(Please restart ATBCmder manually after installation)"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.hide()
            try:
                install_dmg(path)
                QMessageBox.information(
                    self.parent(),
                    tr("Install Complete"),
                    tr("Update installed successfully. Please restart ATBCmder manually to apply the changes."),
                )
            except Exception as exc:  # noqa: BLE001
                QMessageBox.critical(
                    self.parent(),
                    tr("Install Error"),
                    str(exc),
                )
        self.accept()

    def on_error(self, msg: str) -> None:
        """Show an error message box and close the dialog.

        Args:
            msg: Human-readable error description from :class:`DownloadWorker`.
        """
        QMessageBox.critical(self, tr("Download Error"), msg)
        self.reject()
