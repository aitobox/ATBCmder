"""
Custom dialogs for options, operations, progress tracking, and information.
"""
from __future__ import annotations

import html
import logging
import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QVBoxLayout, QHBoxLayout, QLabel, QLayout,
    QPushButton, QProgressBar, QSizePolicy, QTextBrowser, QWidget
)

from ..core.i18n import tr, safe_tr
from .. import __version__
from ..core.version_manager import (
    get_all_release_notes,
    get_incremental_release_notes,
)
from ..core.theme_manager import ThemeManager
from ..core.theme_styles import accent_button_qss
from ..utils.qmessagebox_patch import present_as_sheet
from .dialog_chrome import DialogCardFrame, DialogHeaderBar, FileCompareCardRow, make_hairline_divider
from .theme_binding import bind_style, bind_theme
from .utils import get_app_icon
from atbcmder.core.theme_metrics import font_px, insets, space

logger = logging.getLogger(__name__)


class AboutDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("About ATBCmder"))
        self.setMinimumSize(380, 240)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.title_label = QLabel(tr("ATBCmder"), self)
        font = self.title_label.font()
        font.setPointSize(18)
        font.setBold(True)
        self.title_label.setFont(font)

        self.ver_label = QLabel(f"{tr('Version:')} {__version__}", self)

        # License Info & Action
        self.license_layout = QHBoxLayout()
        self.license_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.license_layout.setSpacing(space("md"))
        self.license_label = QLabel(self)
        self.buy_btn = QPushButton(tr("Buy Pro..."), self)
        self.buy_btn.setAutoDefault(False)
        bind_theme(self.buy_btn, self._style_buy_button)
        self.buy_btn.clicked.connect(self._open_buy_dialog)
        # The free Linux edition has no StoreKit: it points to the macOS edition instead.
        self.macos_promo_btn = QPushButton(tr("Get ATBCmder for macOS..."), self)
        self.macos_promo_btn.setAutoDefault(False)
        self.macos_promo_btn.clicked.connect(self._open_macos_page)
        self.license_layout.addWidget(self.license_label)
        self.license_layout.addWidget(self.buy_btn)
        self.license_layout.addWidget(self.macos_promo_btn)
        self._update_license_info()

        self.desc_label = QLabel(self._description_text(), self)
        self.author_label = QLabel(tr("Inspired by Double Commander / Total Commander."), self)
        bind_style(self.ver_label, "color: {secondary};")
        bind_style(self.author_label, "color: {secondary};")

        self.ok_btn = QPushButton(tr("OK"), self)
        self.ok_btn.setMinimumWidth(80)
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)

        layout.addWidget(self.title_label)
        layout.addWidget(self.ver_label)
        layout.addLayout(self.license_layout)
        layout.addWidget(self.desc_label)
        layout.addWidget(self.author_label)
        layout.addWidget(make_hairline_divider(self))
        layout.addWidget(self.ok_btn, alignment=Qt.AlignmentFlag.AlignCenter)

    def _style_buy_button(self) -> None:
        self.buy_btn.setStyleSheet(
            accent_button_qss(ThemeManager.instance().tokens(), radius=4, padding="3px 10px")
        )

    @staticmethod
    def _is_free_edition() -> bool:
        from ..platform.capabilities import feature_available
        return not feature_available("storekit_licensing")

    def _description_text(self) -> str:
        if self._is_free_edition():
            return tr("A modern, keyboard-native dual-pane file manager.")
        return tr("A dual-pane file manager for macOS.")

    def _open_macos_page(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from ..platform.capabilities import MACOS_PROMO_URL
        QDesktopServices.openUrl(QUrl(MACOS_PROMO_URL))

    def _update_license_info(self) -> None:
        free_edition = self._is_free_edition()
        self.macos_promo_btn.setText(tr("Get ATBCmder for macOS..."))
        self.macos_promo_btn.setVisible(free_edition)
        if free_edition:
            self.license_label.setText(f"🟢 {tr('License: Free Edition for Linux')}")
            self.license_label.setToolTip(tr("Current license status"))
            self.buy_btn.setVisible(False)
            return
        try:
            from ..core.license_service import LicenseState, get_license_service
            service = get_license_service()
            state = service.check()
            if state == LicenseState.LICENSED:
                self.license_label.setText(f"🟢 {tr('License: ATBCmder Pro (Lifetime)')}")
                self.license_label.setToolTip(tr("Current license status"))
                self.buy_btn.setVisible(False)
            elif state == LicenseState.TRIAL_ACTIVE:
                days = service.days_remaining()
                self.license_label.setText(f"🟡 {safe_tr('License: Trial (%d days remaining)', days)}")
                self.license_label.setToolTip(tr("Current license status"))
                self.buy_btn.setText(tr("Buy Pro..."))
                self.buy_btn.setToolTip(tr("Click to upgrade or manage ATBCmder Pro license"))
                self.buy_btn.setVisible(True)
            elif state == LicenseState.TRIAL_EXPIRED:
                self.license_label.setText(f"🔴 {tr('License: Trial Expired')}")
                self.license_label.setToolTip(tr("Current license status"))
                self.buy_btn.setText(tr("Buy Pro..."))
                self.buy_btn.setToolTip(tr("Click to upgrade or manage ATBCmder Pro license"))
                self.buy_btn.setVisible(True)
            else:
                self.license_label.setText(tr("License: Unregistered"))
                self.license_label.setToolTip(tr("Current license status"))
                self.buy_btn.setText(tr("Buy Pro..."))
                self.buy_btn.setToolTip(tr("Click to upgrade or manage ATBCmder Pro license"))
                self.buy_btn.setVisible(True)
        except Exception:
            self.license_label.setText("")
            self.license_label.setToolTip("")
            self.buy_btn.setVisible(False)

    def _open_buy_dialog(self) -> None:
        try:
            from .paywall_dialog import PaywallDialog
            dlg = PaywallDialog(self)
            dlg.exec()
            self._update_license_info()
        except Exception as exc:
            logger.warning("Paywall dialog failed: %s", exc)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("About ATBCmder"))
        self.title_label.setText(tr("ATBCmder"))
        self.ver_label.setText(f"{tr('Version:')} {__version__}")
        self.desc_label.setText(self._description_text())
        self.author_label.setText(tr("Inspired by Double Commander / Total Commander."))
        self._update_license_info()
        self.ok_btn.setText(tr("OK"))


class _ElidedLabel(QLabel):
    """Single-line label that elides its text in the middle to fit its width.

    ``text()`` still returns the full string and the full string is shown as a
    tooltip, so long paths never overflow or force the dialog to resize.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setToolTip(text)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        rect = self.contentsRect()
        elided = self.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideMiddle, rect.width()
        )
        self.style().drawItemText(
            painter, rect,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self.palette(), self.isEnabled(), elided, self.foregroundRole(),
        )


class FileOpProgressDialog(QDialog):
    """
    Dialog displaying current progress of Copy/Move/Delete operations.
    """
    cancel_requested = Signal()
    pause_requested = Signal()
    resume_requested = Signal()
    background_requested = Signal()

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._title = title
        self.setWindowTitle(title)
        self.setMinimumWidth(520)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))
        # Grow the window whenever the content's minimum size grows (e.g. when
        # the speed/ETA row and Pause/Background buttons become visible), so
        # buttons are never clipped at the bottom.
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        self._header_bar = DialogHeaderBar("", title, symbol_name="document", parent=self)
        layout.addWidget(self._header_bar)

        card = DialogCardFrame(self)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(*insets("lg"))
        card_layout.setSpacing(space("sm"))

        self._init_file_text = tr("Initializing...")
        self.file_label = _ElidedLabel(self._init_file_text, card)
        card_layout.addWidget(self.file_label)

        self.progress_bar = QProgressBar(card)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setMinimumHeight(22)
        card_layout.addWidget(self.progress_bar)

        # Speed & ETA layout
        self.metrics_layout = QHBoxLayout()
        self._init_speed_text = tr("Speed: N/A")
        self._init_eta_text = tr("ETA: N/A")
        self.speed_label = QLabel(self._init_speed_text, card)
        self.eta_label = QLabel(self._init_eta_text, card)
        self.metrics_layout.addWidget(self.speed_label)
        self.metrics_layout.addWidget(self.eta_label)
        card_layout.addLayout(self.metrics_layout)

        self.status_label = QLabel("", card)
        card_layout.addWidget(self.status_label)
        layout.addWidget(card)

        for lbl in (self.speed_label, self.eta_label, self.status_label):
            bind_style(lbl, "color: {secondary};")

        self.pause_btn = QPushButton(tr("Pause"), self)
        self.pause_btn.setAutoDefault(False)
        self.pause_btn.clicked.connect(self._on_pause)

        self.cancel_btn = QPushButton(tr("Cancel"), self)
        self.cancel_btn.setAutoDefault(False)
        self.cancel_btn.clicked.connect(self._on_cancel)

        self.bg_btn = QPushButton(tr("Background"), self)
        self.bg_btn.setAutoDefault(False)
        self.bg_btn.clicked.connect(self.background_requested.emit)
        self.bg_btn.setVisible(False)

        self._footer_divider = make_hairline_divider(self)
        layout.addWidget(self._footer_divider)

        # Platform order via roles (macOS: [Background][Pause] ... [Cancel]).
        self.button_box = QDialogButtonBox(self)
        self.button_box.addButton(self.bg_btn, QDialogButtonBox.ButtonRole.ActionRole)
        self.button_box.addButton(self.pause_btn, QDialogButtonBox.ButtonRole.ActionRole)
        self.button_box.addButton(self.cancel_btn, QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(self.button_box)

        # Hide metrics and pause button by default
        self._is_paused = False
        self._cancel_pending = False
        self._closing_programmatically = False
        self.enable_detailed_metrics(False)
        self.resize(600, self.sizeHint().height())

    def retranslate_ui(self) -> None:
        self.setWindowTitle(self._title)
        self._header_bar.set_title(self._title)
        new_init_file = tr("Initializing...")
        if self.file_label.text() == self._init_file_text:
            self.file_label.setText(new_init_file)
        self._init_file_text = new_init_file

        new_init_speed = tr("Speed: N/A")
        if self.speed_label.text() == self._init_speed_text:
            self.speed_label.setText(new_init_speed)
        self._init_speed_text = new_init_speed

        new_init_eta = tr("ETA: N/A")
        if self.eta_label.text() == self._init_eta_text:
            self.eta_label.setText(new_init_eta)
        self._init_eta_text = new_init_eta

        if not self._is_paused:
            self.pause_btn.setText(tr("Pause"))
        else:
            self.pause_btn.setText(tr("Resume"))
        self.bg_btn.setText(tr("Background"))
        self.cancel_btn.setText(tr("Cancel"))

    def enable_detailed_metrics(self, enabled: bool) -> None:
        self.speed_label.setVisible(enabled)
        self.eta_label.setVisible(enabled)
        self.pause_btn.setVisible(enabled)
        self.bg_btn.setVisible(enabled)

    def update_progress(self, current_file: str, value: int, total: int) -> None:
        self.file_label.setText(safe_tr("Processing: %s", current_file))
        if total > 0:
            if self.progress_bar.maximum() == 0:
                self.progress_bar.setRange(0, 100)
            percentage = max(0, min(100, int((value / total) * 100)))
            self.progress_bar.setValue(percentage)
            self.status_label.setText(safe_tr("%d of %d files completed.", value, total))
        else:
            self.progress_bar.setRange(0, 0)  # Indeterminate

    def update_progress_detailed(
        self,
        current_file: str,
        bytes_done: float,
        bytes_total: float,
        files_done: int,
        files_total: int,
        speed_bps: float,
        eta_seconds: float
    ) -> None:
        self.file_label.setText(safe_tr("Processing: %s", current_file))
        if bytes_total > 0:
            if self.progress_bar.maximum() == 0:
                self.progress_bar.setRange(0, 100)
            percentage = max(0, min(100, int((bytes_done / bytes_total) * 100)))
            self.progress_bar.setValue(percentage)
            self.status_label.setText(
                safe_tr("%d of %d files completed (%s of %s)", files_done, files_total, self._format_size(bytes_done), self._format_size(bytes_total))
            )
        else:
            if self.progress_bar.maximum() == 0:
                self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(0)
            self.status_label.setText(safe_tr("%d of %d files completed.", files_done, files_total))

        # Format speed
        if speed_bps > 0:
            self.speed_label.setText(safe_tr("Speed: %s/s", self._format_size(speed_bps)))
        else:
            self.speed_label.setText(tr("Speed: --"))

        # Format ETA
        if eta_seconds > 0:
            self.eta_label.setText(safe_tr("ETA: %s", self._format_time(eta_seconds)))
        else:
            self.eta_label.setText(tr("ETA: --"))

    def _format_size(self, size: float) -> str:
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size < 1024.0:
                return f"{size:.2f} {unit}" if unit != 'B' else f"{int(size)} B"
            size /= 1024.0
        return f"{size:.2f} PB"

    def _format_time(self, seconds: float) -> str:
        if seconds <= 0:
            return "--:--"
        if seconds < 60:
            return f"{int(seconds)}s"
        minutes = int(seconds // 60)
        seconds = int(seconds % 60)
        if minutes < 60:
            return f"{minutes}m {seconds}s"
        hours = minutes // 60
        minutes = minutes % 60
        return f"{hours}h {minutes}m {seconds}s"

    def _on_pause(self) -> None:
        if self._is_paused:
            self._is_paused = False
            self.pause_btn.setText(tr("Pause"))
            self.status_label.setText(tr("Resuming... Please wait."))
            self.resume_requested.emit()
        else:
            self._is_paused = True
            self.pause_btn.setText(tr("Resume"))
            self.status_label.setText(tr("Paused."))
            self.pause_requested.emit()

    def _on_cancel(self) -> None:
        self._cancel_pending = True
        self.cancel_requested.emit()
        self.cancel_btn.setEnabled(False)
        self.pause_btn.setEnabled(False)
        self.status_label.setText(tr("Cancelling... Please wait."))

    def close(self) -> bool:
        """Close the dialog on behalf of its owner without requesting cancellation."""
        self._closing_programmatically = True
        try:
            return super().close()
        finally:
            self._closing_programmatically = False

    def reject(self) -> None:
        """Treat ``Esc`` / the window close button like the Cancel button.

        The first request cancels the operation and keeps the dialog visible
        while it winds down; a second request hides the dialog.
        """
        if self._closing_programmatically:
            super().reject()
            return
        if not self._cancel_pending:
            self._on_cancel()
            return
        super().reject()



def __getattr__(name: str) -> type:
    """Re-export ``OptionsDialog`` lazily; importing it pulls in every options page."""
    if name == "OptionsDialog":
        from atbcmder.ui.options.options_dialog import OptionsDialog
        return OptionsDialog
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class DirConflictDialog(QDialog):
    """Dialog shown when a destination directory already exists during copy/move.

    Offers Merge (copy into), Skip (skip entire dir tree), and batch variants,
    plus Cancel.  Resolution is stored in ``self.resolution``:
    'merge', 'merge_all', 'skip', 'skip_all', 'cancel'.
    """

    def __init__(self, src: str, dest: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._src = src
        self._dest = dest
        self.resolution = "cancel"
        self.setWindowTitle(tr("Directory Already Exists"))
        self.setMinimumWidth(480)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        present_as_sheet(self)
        self._build_ui()

    def _build_msg_text(self) -> str:
        return (
            tr("<b>The destination directory already exists.</b><br><br>")
            + safe_tr("<b>Source:</b> %s<br>", html.escape(self._src))
            + safe_tr("<b>Destination:</b> %s<br><br>", html.escape(self._dest))
            + tr("How do you want to handle this?")
        )

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(space("lg"))
        layout.setContentsMargins(*insets("window"))

        self._header_bar = DialogHeaderBar(
            "conflict",
            tr("The destination directory already exists."),
            tr("How do you want to handle this?"),
            parent=self,
        )
        layout.addWidget(self._header_bar)

        self._compare_cards = FileCompareCardRow(self)
        self._compare_cards.set_entries(self._src, self._dest, is_dir=True)
        layout.addWidget(self._compare_cards)

        self.msg_label = QLabel(self._build_msg_text(), self)
        self.msg_label.setTextFormat(Qt.TextFormat.RichText)
        self.msg_label.setWordWrap(True)
        layout.addWidget(self.msg_label)

        # Batch row
        batch_row = QHBoxLayout()
        batch_row.setSpacing(space("sm"))
        self.btn_skip_all = QPushButton(tr("Skip All"), self)
        self.btn_skip_all.setAutoDefault(False)
        self.btn_merge_all = QPushButton(tr("Merge All"), self)
        self.btn_merge_all.setAutoDefault(False)
        batch_row.addWidget(self.btn_skip_all)
        batch_row.addWidget(self.btn_merge_all)
        batch_row.addStretch()
        layout.addLayout(batch_row)

        self._footer_divider = make_hairline_divider(self)
        layout.addWidget(self._footer_divider)

        # Action row: platform order via roles (macOS: [Skip] ... [Cancel][Merge]).
        self.btn_cancel = QPushButton(tr("Cancel"), self)
        self.btn_cancel.setAutoDefault(False)
        self.btn_skip = QPushButton(tr("Skip"), self)
        self.btn_skip.setAutoDefault(False)
        self.btn_merge = QPushButton(tr("Merge"), self)
        self.btn_merge.setDefault(True)
        self.button_box = QDialogButtonBox(self)
        self.button_box.addButton(self.btn_skip, QDialogButtonBox.ButtonRole.ActionRole)
        self.button_box.addButton(self.btn_cancel, QDialogButtonBox.ButtonRole.RejectRole)
        self.button_box.addButton(self.btn_merge, QDialogButtonBox.ButtonRole.AcceptRole)
        layout.addWidget(self.button_box)

        self.btn_merge.clicked.connect(lambda: self._resolve("merge"))
        self.btn_merge_all.clicked.connect(lambda: self._resolve("merge_all"))
        self.btn_skip.clicked.connect(lambda: self._resolve("skip"))
        self.btn_skip_all.clicked.connect(lambda: self._resolve("skip_all"))
        self.btn_cancel.clicked.connect(lambda: self._resolve("cancel"))
        bind_theme(self, self._apply_theme_mode)

    def _apply_theme_mode(self) -> None:
        is_stylish = ThemeManager.instance().get_theme() == "stylish"
        self._header_bar.setVisible(is_stylish)
        self._compare_cards.setVisible(is_stylish)
        self._footer_divider.setVisible(is_stylish)
        self.msg_label.setVisible(not is_stylish)

    def _resolve(self, resolution: str) -> None:
        self.resolution = resolution
        if resolution == "cancel":
            self.reject()
        else:
            self.accept()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Directory Already Exists"))
        self.msg_label.setText(self._build_msg_text())
        self._header_bar.set_title(tr("The destination directory already exists."))
        self._header_bar.set_subtitle(tr("How do you want to handle this?"))
        self._compare_cards.retranslate_ui()
        self.btn_merge.setText(tr("Merge"))
        self.btn_merge_all.setText(tr("Merge All"))
        self.btn_skip.setText(tr("Skip"))
        self.btn_skip_all.setText(tr("Skip All"))
        self.btn_cancel.setText(tr("Cancel"))


class OverwriteDialog(QDialog):
    """
    Dialog displaying options for handling file overwrite conflicts.
    Shows size and date comparison between source and destination.
    """
    def __init__(self, src: str, dest: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._src = src
        self._dest = dest
        self.setWindowTitle(tr("Confirm File Overwrite"))
        self.setMinimumWidth(520)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resolution = "cancel"
        present_as_sheet(self)

        layout = QVBoxLayout(self)
        layout.setSpacing(space("md"))
        layout.setContentsMargins(*insets("window"))

        self._header_bar = DialogHeaderBar(
            "conflict",
            tr("File already exists at the destination."),
            tr("Would you like to overwrite it?"),
            parent=self,
        )
        layout.addWidget(self._header_bar)

        src_size, src_mtime = self._stat_pair(self._src)
        dest_size, dest_mtime = self._stat_pair(self._dest)
        self._compare_cards = FileCompareCardRow(self)
        self._compare_cards.set_entries(
            self._src,
            self._dest,
            src_size=src_size,
            src_mtime=src_mtime,
            dest_size=dest_size,
            dest_mtime=dest_mtime,
        )
        layout.addWidget(self._compare_cards)

        # Message with size/date comparison (kept for classic mode & HTML escaping contract).
        self.msg_label = QLabel(self._build_msg_text(), self)
        self.msg_label.setTextFormat(Qt.TextFormat.RichText)
        self.msg_label.setWordWrap(True)
        layout.addWidget(self.msg_label)

        # Buttons layout: 2 rows
        self.btn_overwrite = QPushButton(tr("Overwrite"), self)
        self.btn_overwrite.setDefault(True)
        self.btn_overwrite_all = QPushButton(tr("Overwrite All"), self)
        self.btn_overwrite_all.setAutoDefault(False)
        self.btn_skip = QPushButton(tr("Skip"), self)
        self.btn_skip.setAutoDefault(False)
        self.btn_skip_all = QPushButton(tr("Skip All"), self)
        self.btn_skip_all.setAutoDefault(False)
        self.btn_rename = QPushButton(tr("Rename"), self)
        self.btn_rename.setAutoDefault(False)
        self.btn_auto_rename = QPushButton(tr("Auto-rename"), self)
        self.btn_auto_rename.setAutoDefault(False)
        self.btn_cancel = QPushButton(tr("Cancel"), self)
        self.btn_cancel.setAutoDefault(False)

        self.btn_overwrite.clicked.connect(lambda: self._resolve("overwrite"))
        self.btn_overwrite_all.clicked.connect(lambda: self._resolve("overwrite_all"))
        self.btn_skip.clicked.connect(lambda: self._resolve("skip"))
        self.btn_skip_all.clicked.connect(lambda: self._resolve("skip_all"))
        self.btn_rename.clicked.connect(lambda: self._resolve("rename_copied"))
        self.btn_auto_rename.clicked.connect(lambda: self._resolve("auto_rename"))
        self.btn_cancel.clicked.connect(lambda: self._resolve("cancel"))

        # Row 1: Batch / secondary options (affirmative Overwrite All before Skip All)
        batch_layout = QHBoxLayout()
        batch_layout.setSpacing(space("sm"))
        batch_layout.addWidget(self.btn_overwrite_all)
        batch_layout.addWidget(self.btn_skip_all)
        batch_layout.addWidget(self.btn_rename)
        batch_layout.addWidget(self.btn_auto_rename)
        batch_layout.addStretch()
        layout.addLayout(batch_layout)

        self._footer_divider = make_hairline_divider(self)
        layout.addWidget(self._footer_divider)

        # Row 2: current-file decisions, platform order via roles
        # (macOS: [Skip] ... [Cancel][Overwrite]).
        self.button_box = QDialogButtonBox(self)
        self.button_box.addButton(self.btn_skip, QDialogButtonBox.ButtonRole.ActionRole)
        self.button_box.addButton(self.btn_cancel, QDialogButtonBox.ButtonRole.RejectRole)
        self.button_box.addButton(self.btn_overwrite, QDialogButtonBox.ButtonRole.AcceptRole)
        layout.addWidget(self.button_box)
        bind_theme(self, self._apply_theme_mode)

    @staticmethod
    def _stat_pair(path: str) -> tuple[int | None, float | None]:
        try:
            st = os.lstat(path)
            return st.st_size, st.st_mtime
        except OSError:  # size is informational; an unreadable entry is omitted
            return None, None

    def _apply_theme_mode(self) -> None:
        is_stylish = ThemeManager.instance().get_theme() == "stylish"
        self._header_bar.setVisible(is_stylish)
        self._compare_cards.setVisible(is_stylish)
        self._footer_divider.setVisible(is_stylish)
        self.msg_label.setVisible(not is_stylish)

    def _build_msg_text(self) -> str:
        """Build the comparison message with size and date info."""
        import time as _time

        def _file_info(path: str) -> str:
            try:
                st = os.lstat(path)
                size = st.st_size
                mtime = _time.strftime("%Y-%m-%d %H:%M", _time.localtime(st.st_mtime))
                return f"{size:,} {tr('bytes')}, {mtime}"
            except OSError:  # size is informational (progress/usage); an unreadable entry is skipped
                return tr("(unknown)")

        src_info = _file_info(self._src)
        dest_info = _file_info(self._dest)

        return (
            tr("<b>File already exists at the destination.</b><br><br>")
            + safe_tr("<b>Source:</b> %s<br>", html.escape(self._src))
            + safe_tr("<b>Source info:</b> %s<br><br>", html.escape(src_info))
            + safe_tr("<b>Destination:</b> %s<br>", html.escape(self._dest))
            + safe_tr("<b>Destination info:</b> %s<br><br>", html.escape(dest_info))
            + tr("Would you like to overwrite it?")
        )

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("Confirm File Overwrite"))
        self.msg_label.setText(self._build_msg_text())
        self._header_bar.set_title(tr("File already exists at the destination."))
        self._header_bar.set_subtitle(tr("Would you like to overwrite it?"))
        self._compare_cards.retranslate_ui()
        self.btn_overwrite.setText(tr("Overwrite"))
        self.btn_overwrite_all.setText(tr("Overwrite All"))
        self.btn_skip.setText(tr("Skip"))
        self.btn_skip_all.setText(tr("Skip All"))
        self.btn_rename.setText(tr("Rename"))
        self.btn_auto_rename.setText(tr("Auto-rename"))
        self.btn_cancel.setText(tr("Cancel"))

    def _resolve(self, resolution: str) -> None:
        if resolution == "rename_copied":
            # Ask the user for a custom new filename; return without changing
            # state if they cancel so they stay in OverwriteDialog.
            from PySide6.QtWidgets import QInputDialog, QLineEdit

            default_name = os.path.basename(self._src)
            new_name, ok = QInputDialog.getText(
                self,
                tr("Rename copied file"),
                tr("New filename:"),
                QLineEdit.EchoMode.Normal,
                default_name,
            )
            if not ok:
                return
            cleaned = new_name.strip()
            if cleaned and cleaned != default_name:
                self.resolution = f"rename:{cleaned}"
            else:
                # User confirmed empty or the same name → auto-rename with counter
                self.resolution = "rename_copied"
        else:
            self.resolution = resolution

        if self.resolution == "cancel" or resolution == "cancel":
            self.resolution = "cancel"
            self.reject()
        else:
            self.accept()


class ReleaseNotesDialog(QDialog):
    """Dialog displaying release notes on fresh install, upgrade, or via Help menu."""
    def __init__(
        self,
        parent: QWidget | None = None,
        from_version: str | None = None,
        target_version: str | None = None,
        version: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._from_version = from_version
        self._target_version = target_version or version or __version__
        self.is_showing_all = False

        self.resize(580, 500)
        self.setMinimumSize(460, 360)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        # Header layout
        header_layout = QHBoxLayout()
        header_layout.setSpacing(space("lg"))

        self.icon_label = QLabel(self)
        app_icon = get_app_icon()
        if not app_icon.isNull():
            self.icon_label.setPixmap(app_icon.pixmap(48, 48))
        header_layout.addWidget(self.icon_label)

        title_vbox = QVBoxLayout()
        title_vbox.setSpacing(space("xxs"))
        self.title_label = QLabel(self)
        bind_style(self.title_label, f"font-size: {font_px('title3')}px; font-weight: bold; color: {{text}};")
        self.subtitle_label = QLabel(self)
        bind_style(self.subtitle_label, f"color: {{secondary}}; font-size: {font_px('footnote')}px;")
        title_vbox.addWidget(self.title_label)
        title_vbox.addWidget(self.subtitle_label)
        header_layout.addLayout(title_vbox)
        header_layout.addStretch()

        layout.addLayout(header_layout)

        # Text Browser for Markdown
        self.browser = QTextBrowser(self)
        self.browser.setOpenExternalLinks(True)
        self.browser.setStyleSheet(f"QTextBrowser {{ font-size: {font_px('body')}px; line-height: 1.4; }}")
        layout.addWidget(self.browser)

        layout.addWidget(make_hairline_divider(self))

        # Button bar: platform order via roles (history toggle left, OK right)
        self.toggle_btn = QPushButton(self)
        self.toggle_btn.setAutoDefault(False)
        self.toggle_btn.clicked.connect(self.toggle_history_mode)

        self.ok_btn = QPushButton(tr("OK"), self)
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)

        self.button_box = QDialogButtonBox(self)
        self.button_box.addButton(self.toggle_btn, QDialogButtonBox.ButtonRole.ActionRole)
        self.button_box.addButton(self.ok_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        layout.addWidget(self.button_box)

        self.retranslate_ui()

    def toggle_history_mode(self) -> None:
        self.is_showing_all = not self.is_showing_all
        self._update_content()
        self._update_toggle_btn_text()

    def _update_content(self) -> None:
        if self.is_showing_all:
            notes = get_all_release_notes()
        else:
            notes = get_incremental_release_notes(self._from_version, self._target_version)
        if not notes:
            notes = tr("No release notes found.")
        self.browser.setMarkdown(notes)

    def _update_toggle_btn_text(self) -> None:
        if self.is_showing_all:
            self.toggle_btn.setText(tr("Show Latest Only"))
        else:
            self.toggle_btn.setText(tr("View Full Changelog"))

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("What's New in ATBCmder"))
        self.title_label.setText(f"{tr('ATBCmder')} v{self._target_version}")
        if self._from_version:
            self.subtitle_label.setText(tr("Upgraded from v{0}").format(self._from_version))
        else:
            self.subtitle_label.setText(tr("Welcome! Here are the latest features and improvements:"))
        self.ok_btn.setText(tr("OK"))
        self._update_toggle_btn_text()
        self._update_content()


WhatsNewDialog = ReleaseNotesDialog