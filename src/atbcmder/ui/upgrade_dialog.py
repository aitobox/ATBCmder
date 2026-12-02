"""Upgrade dialogs for ATBCmder.

Provides two dialogs:

- :class:`CheckUpdateDialog` — checks for a new version in the background,
  then either offers to download it or informs the user they are up to date.
- :class:`DownloadProgressDialog` — downloads the update in the background,
  shows live progress, and optionally installs the DMG on completion
  (installation runs on a background thread and reports its real outcome).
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
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.upgrade_manager import (
    DownloadWorker,
    FetchWorker,
    InstallWorker,
    VersionInfo,
    compare_versions,
    sanitize_dmg_filename,
)
from atbcmder.core.version_manager import get_current_version
from atbcmder.utils.qt_utils import delete_thread_when_finished
from atbcmder.core.theme_metrics import insets, space
from .main_window_support import _safe_delete_later


class CheckUpdateDialog(QDialog):
    """Modal dialog that checks for a newer ATBCmder release.

    State machine:
        checking → up_to_date | update_available | error

    On open the dialog fires a :class:`FetchWorker` after 100 ms so the UI
    is rendered before the network request starts.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(380, 180)
        # Current status, re-rendered on language change:
        # ("checking",) | ("up_to_date", current) | ("available", latest, current) | ("error", msg)
        self._status: tuple[str, ...] = ("checking",)

        layout = QVBoxLayout(self)
        layout.setSpacing(space("md"))
        layout.setContentsMargins(*insets("xl"))

        self.status_label = QLabel(self)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.action_btn = QPushButton(self)
        self.action_btn.hide()
        self.action_btn.clicked.connect(self.start_download)
        btn_layout.addWidget(self.action_btn)

        self.cancel_btn = QPushButton(self)
        self.cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.cancel_btn)

        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        self.worker: FetchWorker | None = None
        self.latest_info: VersionInfo | None = None
        self._closed = False

        self.retranslate_ui()

        # Delay the network call so the dialog paints first.
        QTimer.singleShot(100, self.start_check)

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        self.setWindowTitle(tr("Check for Updates"))
        self.action_btn.setText(tr("Download and Install"))
        self.cancel_btn.setText(tr("Cancel"))
        self._render_status()

    def _render_status(self) -> None:
        kind = self._status[0]
        if kind == "up_to_date":
            text = f"{tr('You are up to date.')}\n{tr('Current version:')} {self._status[1]}"
        elif kind == "available":
            text = (
                f"{tr('New version available:')} {self._status[1]}\n"
                f"{tr('Current version:')} {self._status[2]}"
            )
        elif kind == "error":
            text = f"{tr('Error checking for updates:')}\n{self._status[1]}"
        else:
            text = tr("Checking for updates...")
        self.status_label.setText(text)

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def start_check(self) -> None:
        """Kick off the background version check."""
        if self._closed:
            return  # Dismissed before the delayed check fired.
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
        if self._closed:
            return
        current = get_current_version()
        
        if info and compare_versions(info.version, current) > 0:
            self.latest_info = info
            self._status = ("available", info.version, current)
            self.action_btn.show()
        else:
            self._status = ("up_to_date", current)
        self._render_status()

    def show_error(self, msg: str) -> None:
        """Display *msg* in the status label (does not close the dialog)."""
        if self._closed:
            return
        self._status = ("error", msg)
        self._render_status()

    def reject(self) -> None:
        """Close via Cancel, ``Esc`` or the window button and retire the check thread."""
        self._release_worker()
        super().reject()

    def done(self, result: int) -> None:
        self._release_worker()
        super().done(result)

    def _release_worker(self) -> None:
        """Detach the fetch thread so a late result cannot touch this dialog."""
        self._closed = True
        worker, self.worker = self.worker, None
        if worker is None:
            return
        for sig, slot in ((worker.result_ready, self.on_result), (worker.error, self.show_error)):
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        # The HTTP request cannot be interrupted; delete the thread once it ends.
        delete_thread_when_finished(worker)

    def start_download(self) -> None:
        """Accept this dialog and open the download progress dialog."""
        self.accept()
        dlg = DownloadProgressDialog(self.latest_info, self.parent())
        try:
            dlg.exec()
        finally:
            _safe_delete_later(dlg)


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
        self.setFixedSize(420, 160)

        layout = QVBoxLayout(self)
        layout.setSpacing(space("md"))
        layout.setContentsMargins(*insets("xl"))

        self.label = QLabel(self)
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
        self.cancel_btn = QPushButton(self)
        self.cancel_btn.clicked.connect(self.cancel_download)
        btn_layout.addWidget(self.cancel_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        # Track start time; reset again when worker actually begins.
        self.start_time: float = time.time()
        self.worker: DownloadWorker | None = None
        self.install_worker: InstallWorker | None = None
        self._installing = False
        self._closed = False
        self.dest_path: str = ""

        self.retranslate_ui()
        QTimer.singleShot(100, self._start_download_worker)

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        self.setWindowTitle(tr("Downloading Update"))
        if self._installing:
            self.label.setText(tr("Verifying and installing update..."))
        else:
            self.label.setText(f"{tr('Downloading:')} {self.info.filename}")
        self.cancel_btn.setText(tr("Cancel"))

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _start_download_worker(self) -> None:
        """Resolve destination path, create and start :class:`DownloadWorker`."""
        if self._closed:
            return  # Cancelled before the delayed start fired.
        dest_dir: str = Config().get("upgrade", "download_dir", default="")
        if not dest_dir:
            dest_dir = tempfile.gettempdir()

        filename = sanitize_dmg_filename(self.info.filename)
        if not filename:
            self.on_error(tr("The update file name is invalid."))
            return
        self.dest_path = os.path.join(dest_dir, filename)
        self.worker = DownloadWorker(
            self.info.download_url, self.dest_path, self.info.sha256_url
        )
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
        if self._installing:
            return  # Installation cannot be interrupted safely.
        self.reject()

    def on_finished(self, path: str) -> None:
        """Ask the user whether to install the update, then install off the UI thread.

        Args:
            path: Absolute path to the downloaded DMG file.
        """
        if self._closed:
            return  # The user cancelled while the download was finishing.
        reply = QMessageBox.question(
            self,
            tr("Download Complete"),
            tr("Update downloaded successfully. Do you want to install it now?\n(Please restart ATBCmder manually after installation)"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            self.accept()
            return
        self.dest_path = path
        self._installing = True
        self.retranslate_ui()
        self.progress.setRange(0, 0)
        self.cancel_btn.setEnabled(False)
        self.install_worker = InstallWorker(path)
        self.install_worker.installed.connect(self.on_installed)
        self.install_worker.error.connect(self.on_install_error)
        self.install_worker.start()

    def on_installed(self, installed: bool) -> None:
        """Report the outcome of a successful :class:`InstallWorker` run.

        Args:
            installed: ``True`` if the app was replaced, ``False`` if the image
                       was only opened for manual installation.
        """
        self._finish_install()
        if installed:
            QMessageBox.information(
                self.parent(),
                tr("Install Complete"),
                tr("Update installed successfully. Please restart ATBCmder manually to apply the changes."),
            )
        else:
            QMessageBox.information(
                self.parent(),
                tr("Manual Installation Required"),
                tr("The update has been opened. Please complete the installation manually."),
            )
        self.accept()

    def on_install_error(self, msg: str) -> None:
        """Show the real install failure; the installed app is left unchanged.

        Args:
            msg: Human-readable error description from :class:`InstallWorker`.
        """
        self._finish_install()
        detail = msg
        if self.dest_path and os.path.exists(self.dest_path):
            detail += "\n\n" + safe_tr("The downloaded file was kept at: %s", self.dest_path)
        QMessageBox.critical(self.parent(), tr("Install Error"), detail)
        self.reject()

    def _finish_install(self) -> None:
        """Clear the busy flag and retire the finished install thread asynchronously."""
        self._installing = False
        worker, self.install_worker = self.install_worker, None
        if worker is not None:
            delete_thread_when_finished(worker)

    def reject(self) -> None:
        """Cancel the download on Cancel, ``Esc`` or window close; never interrupt installation."""
        if self._installing:
            return
        self._release_worker()
        super().reject()

    def done(self, result: int) -> None:
        self._release_worker()
        super().done(result)

    def _release_worker(self) -> None:
        """Cancel and detach the download thread so late signals cannot reach this dialog."""
        self._closed = True
        worker, self.worker = self.worker, None
        if worker is None:
            return
        worker.cancel()
        for sig, slot in ((worker.progress, self.on_progress), (worker.finished, self.on_finished),
                          (worker.error, self.on_error)):
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        delete_thread_when_finished(worker)

    def on_error(self, msg: str) -> None:
        """Show an error message box and close the dialog.

        Args:
            msg: Human-readable error description from :class:`DownloadWorker`.
        """
        if self._closed:
            return
        QMessageBox.critical(self, tr("Download Error"), msg)
        self.reject()
