"""Upgrade dialogs for ATBCmder.

Provides two dialogs:

- :class:`CheckUpdateDialog` — checks for a new version in the background
  (GitHub Releases primary, self-hosted CDN fallback), then either offers to
  download it or informs the user they are up to date.
- :class:`DownloadProgressDialog` — runs preflight checks, downloads the update
  in the background (with CDN fallback on transfer error), verifies integrity,
  and installs the update off the UI thread.

On Linux the dialogs download and install updates for writable AppImage and
tarball installs (verifying Ed25519 signatures when configured, or SHA-256
otherwise). Package-manager and read-only installs (deb, rpm, AUR, read-only)
are told about the new version and offered the download page.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from .dialog_chrome import DialogCardFrame, DialogHeaderBar, make_hairline_divider
from .theme_binding import bind_style

from atbcmder.core.config import Config
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.upgrade_manager import (
    DownloadWorker,
    FetchWorker,
    InstallWorker,
    UpgradeError,
    VersionInfo,
    can_auto_install_linux,
    compare_versions,
    detect_linux_install_source,
    preflight_macos_dmg,
    sanitize_dmg_filename,
    sanitize_linux_artifact_filename,
)
from atbcmder.core.version_manager import get_current_version
from atbcmder.utils.qt_utils import delete_thread_when_finished
from atbcmder.core.theme_metrics import insets, space
from atbcmder.platform.capabilities import IS_LINUX
from .main_window_support import _safe_delete_later

AUR_HELPER_COMMANDS = ("yay -Syu atbcmder-bin", "paru -Syu atbcmder-bin")


def _normalize_download_page_url(url: str) -> str:
    cleaned = (url or "").strip()
    if cleaned.endswith("/releases/latest/download/latest.json"):
        return cleaned[: -len("/download/latest.json")]
    return cleaned


def open_download_page(url: str | None = None) -> None:
    """Open the configured release download page in the default browser."""
    target = (
        (url or "").strip()
        or str(Config().get("upgrade", "download_page_url", default="") or "").strip()
        or str(Config().get("upgrade", "check_url", default="") or "").strip()
    )
    target = _normalize_download_page_url(target)
    if target:
        QDesktopServices.openUrl(QUrl(target))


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
        layout.setContentsMargins(*insets("window"))

        self._header_bar = DialogHeaderBar(
            "",
            tr("Check for Updates"),
            symbol_name="downloads",
            parent=self,
        )
        layout.addWidget(self._header_bar)

        status_card = DialogCardFrame(self)
        status_layout = QVBoxLayout(status_card)
        status_layout.setContentsMargins(*insets("lg", "md"))
        self.status_label = QLabel(status_card)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        status_layout.addWidget(self.status_label)
        layout.addWidget(status_card)

        layout.addWidget(make_hairline_divider(self))

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.action_btn = QPushButton(self)
        self.action_btn.hide()
        self.action_btn.clicked.connect(self.start_download)
        btn_layout.addWidget(self.action_btn)

        # Linux notify-only mode: send the user to the download page instead.
        self.download_page_btn = QPushButton(self)
        self.download_page_btn.hide()
        self.download_page_btn.clicked.connect(self.open_download_page)
        btn_layout.addWidget(self.download_page_btn)

        self.cancel_btn = QPushButton(self)
        self.cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.cancel_btn)

        btn_layout.addStretch()
        layout.addLayout(btn_layout)

        self.worker: FetchWorker | None = None
        self.latest_info: VersionInfo | None = None
        self._closed = False
        self.install_source: str | None = detect_linux_install_source() if IS_LINUX else None
        # Linux notify-only hint under the version text: None | "aur" | "package" | "manual".
        self._linux_hint: str | None = None

        self.retranslate_ui()

        # Delay the network call so the dialog paints first.
        QTimer.singleShot(100, self.start_check)

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        title = tr("Check for Updates")
        self.setWindowTitle(title)
        self._header_bar.set_title(title)
        if self.install_source is None:
            self.action_btn.setText(tr("Download and Install"))
        else:
            self.action_btn.setText(tr("Download and Update"))
        self.download_page_btn.setText(tr("Open Download Page"))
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
            if self._linux_hint is not None:
                text += "\n\n" + self._linux_hint_text()
        elif kind == "error":
            text = f"{tr('Error checking for updates:')}\n{self._status[1]}"
        else:
            text = tr("Checking for updates...")
        self.status_label.setText(text)

    def _linux_hint_text(self) -> str:
        if self._linux_hint == "aur":
            return safe_tr("Update ATBCmder with your AUR helper, for example %s or %s.", *AUR_HELPER_COMMANDS)
        if self._linux_hint == "package":
            return tr("Update ATBCmder with your system's package manager.")
        return tr("Automatic updates are not available for this installation.")

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def start_check(self) -> None:
        """Kick off the background version check."""
        if self._closed:
            return  # Dismissed before the delayed check fired.
        check_url: str = str(Config().get("upgrade", "check_url", default="") or "").strip()
        fallback_url: str = str(Config().get("upgrade", "fallback_url", default="") or "").strip()
        primary = check_url or fallback_url
        if not primary:
            self.show_error(tr("Update URL not configured."))
            return
        secondary = fallback_url if (check_url and fallback_url and fallback_url != check_url) else None

        kwargs: dict[str, object] = {}
        if secondary is not None:
            kwargs["fallback_url"] = secondary
        if self.install_source is not None:
            kwargs["install_source"] = self.install_source
        self.worker = FetchWorker(primary, **kwargs)  # type: ignore[arg-type]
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
            if self.install_source is None or can_auto_install_linux(info, self.install_source):
                self.action_btn.show()
            else:
                self._show_notify_only()
        else:
            self._status = ("up_to_date", current)
        self._render_status()

    def _show_notify_only(self) -> None:
        """Linux: tell the user about the release and offer only the download page."""
        if self.install_source == "aur":
            self._linux_hint = "aur"
        elif self.install_source in ("deb", "rpm"):
            self._linux_hint = "package"
        else:
            self._linux_hint = "manual"
        self.setFixedSize(440, 240)
        self.action_btn.hide()
        self.download_page_btn.show()

    def open_download_page(self) -> None:
        """Open the release download page and close the dialog."""
        release_url = self.latest_info.release_url if self.latest_info is not None else None
        open_download_page(release_url)
        self.accept()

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
        dlg = DownloadProgressDialog(self.latest_info, self.parent(), install_source=self.install_source)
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

    def __init__(self, info: VersionInfo, parent=None, install_source: str | None = None) -> None:
        super().__init__(parent)
        self.info = info
        # Set on Linux (the install source of this copy); None keeps the macOS flow.
        if install_source is None and IS_LINUX:
            install_source = detect_linux_install_source()
        self.install_source = install_source
        self.setFixedSize(420, 160)

        layout = QVBoxLayout(self)
        layout.setSpacing(space("md"))
        layout.setContentsMargins(*insets("window"))

        self._header_bar = DialogHeaderBar(
            "",
            tr("Downloading Update"),
            symbol_name="downloads",
            parent=self,
        )
        layout.addWidget(self._header_bar)

        prog_card = DialogCardFrame(self)
        prog_layout = QVBoxLayout(prog_card)
        prog_layout.setContentsMargins(*insets("lg", "md"))
        prog_layout.setSpacing(space("xs"))

        self.label = QLabel(prog_card)
        self.label.setWordWrap(True)
        prog_layout.addWidget(self.label)

        self.progress = QProgressBar(prog_card)
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        prog_layout.addWidget(self.progress)

        self.stats_label = QLabel("0.0 MB / 0.0 MB  --  0.0 KB/s", prog_card)
        self.stats_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bind_style(self.stats_label, "color: {secondary};")
        prog_layout.addWidget(self.stats_label)
        layout.addWidget(prog_card)

        layout.addWidget(make_hairline_divider(self))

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
        title = tr("Downloading Update")
        self.setWindowTitle(title)
        self._header_bar.set_title(title)
        if self._installing:
            self.label.setText(tr("Verifying and installing update..."))
        else:
            self.label.setText(f"{tr('Downloading:')} {self.info.filename}")
        self.cancel_btn.setText(tr("Cancel"))

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _start_download_worker(self) -> None:
        """Run preflight checks, resolve destination path, and start :class:`DownloadWorker`."""
        if self._closed:
            return  # Cancelled before the delayed start fired.
        if self.install_source is None and sys.platform == "darwin":
            try:
                preflight_macos_dmg()
            except UpgradeError as exc:
                self.on_error(str(exc))
                return

        dest_dir: str = Config().get("upgrade", "download_dir", default="")
        if not dest_dir:
            dest_dir = tempfile.gettempdir()

        if self.install_source is None:
            filename = sanitize_dmg_filename(self.info.filename)
        else:
            filename = sanitize_linux_artifact_filename(self.info.filename)
        if not filename:
            self.on_error(tr("The update file name is invalid."))
            return
        self.dest_path = os.path.join(dest_dir, filename)

        fallback_url = str(Config().get("upgrade", "fallback_url", default="") or "").strip()
        use_fallback = (
            fallback_url
            if (
                self.info.source != "cdn"
                and fallback_url.startswith(("https://", "http://"))
                and fallback_url != self.info.download_url
            )
            else None
        )
        worker_kwargs: dict[str, object] = {}
        if self.info.expected_sha256:
            worker_kwargs["expected_sha256"] = self.info.expected_sha256
        if use_fallback:
            worker_kwargs["fallback_check_url"] = use_fallback
            worker_kwargs["version"] = self.info.version
        if self.install_source is not None:
            worker_kwargs["install_source"] = self.install_source

        if self.install_source is None:
            self.worker = DownloadWorker(
                self.info.download_url, self.dest_path, self.info.sha256_url, **worker_kwargs  # type: ignore[arg-type]
            )
        else:
            self.worker = DownloadWorker(
                self.info.download_url,
                self.dest_path,
                self.info.sha256_url,
                self.info.sig_url,
                **worker_kwargs,  # type: ignore[arg-type]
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
        if self.install_source is None:
            self.install_worker = InstallWorker(path)
        else:
            install_kwargs: dict[str, object] = {
                "install_source": self.install_source,
                "expected_filename": os.path.basename(path),
            }
            if self.info.expected_sha256:
                install_kwargs["expected_sha256"] = self.info.expected_sha256
            self.install_worker = InstallWorker(path, **install_kwargs)  # type: ignore[arg-type]
            self.install_worker.verification_failed.connect(self.on_verification_failed)
        self.install_worker.installed.connect(self.on_installed)
        self.install_worker.error.connect(self.on_install_error)
        self.install_worker.start()

    def _message_parent(self) -> QWidget | None:
        """Return ``self`` while this modal dialog is visible so alerts stay on top."""
        if self.isVisible():
            return self
        parent = self.parent()
        return parent if isinstance(parent, QWidget) else None

    def on_installed(self, installed: bool) -> None:
        """Report the outcome of a successful :class:`InstallWorker` run.

        Args:
            installed: ``True`` if the app was replaced, ``False`` if the image
                       was only opened for manual installation.
        """
        self._finish_install()
        if installed:
            QMessageBox.information(
                self._message_parent(),
                tr("Install Complete"),
                tr("Update installed successfully. Please restart ATBCmder manually to apply the changes."),
            )
        else:
            QMessageBox.information(
                self._message_parent(),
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
        QMessageBox.critical(self._message_parent(), tr("Install Error"), detail)
        self.reject()

    def on_verification_failed(self, msg: str) -> None:
        """Linux: the update did not verify, so nothing was installed; offer the download page."""
        self._finish_install()
        for leftover in (self.dest_path, self.dest_path + ".sig", self.dest_path + ".sha256"):
            if leftover and os.path.exists(leftover):
                try:
                    os.remove(leftover)
                except OSError:
                    pass  # Best effort: an unverified leftover in the download folder is never run.
        box = QMessageBox(QMessageBox.Icon.Warning, tr("Update Not Verified"),
                          tr("The update could not be verified and was not installed. It may have "
                             "been tampered with. You can download it from the download page instead."),
                          QMessageBox.StandardButton.Close, self._message_parent())
        box.setInformativeText(msg)
        page_btn = box.addButton(tr("Open Download Page"), QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        if box.clickedButton() is page_btn:
            open_download_page(self.info.release_url)
        _safe_delete_later(box)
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
