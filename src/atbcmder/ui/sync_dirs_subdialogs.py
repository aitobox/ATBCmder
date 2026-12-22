"""
Secondary dialogs of the Directory Synchronizer (cm_SyncDirs):
overwrite confirmation, perform-sync options and error summary.
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QCheckBox, QGroupBox,
    QDialogButtonBox, QPlainTextEdit
)

from ..core.i18n import ntr, tr, safe_tr
from ..core.theme_manager import ThemeManager
from ..utils.qmessagebox_patch import present_as_sheet
from .dialog_chrome import DialogHeaderBar, FileCompareCardRow, make_hairline_divider
from .theme_binding import bind_style, bind_theme

from ..core.sync_dirs_common import (
    OP_COPY_RIGHT,
    OP_COPY_LEFT,
    OP_DELETE_RIGHT,
    OP_DELETE_LEFT,
    OP_DELETE_BOTH,
    SyncDiffItem,
)
from .sync_dirs_common import _format_file_size, _format_mtime
from atbcmder.core.theme_metrics import font_px, insets, space


class OverwriteConfirmDialog(QDialog):
    """Modal prompt to confirm overwriting an individual file during synchronization."""
    def __init__(
        self,
        src: str,
        dst: str,
        src_size: int,
        src_mtime: float,
        dst_size: int,
        dst_mtime: float,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.resize(540, 260)
        self.decision = "cancel"
        self._src, self._dst = src, dst
        self._src_size, self._src_mtime = src_size, src_mtime
        self._dst_size, self._dst_mtime = dst_size, dst_mtime
        present_as_sheet(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            "conflict",
            tr("Target file already exists. Overwrite?"),
            "",
            parent=self,
        )
        layout.addWidget(self._header_bar)

        self._compare_cards = FileCompareCardRow(self)
        self._compare_cards.set_entries(
            self._src,
            self._dst,
            src_size=self._src_size,
            src_mtime=self._src_mtime,
            dest_size=self._dst_size,
            dest_mtime=self._dst_mtime,
        )
        layout.addWidget(self._compare_cards)

        self._msg_lbl = QLabel(self)
        self._msg_lbl.setStyleSheet(f"font-weight: bold; font-size: {font_px('body')}px;")
        layout.addWidget(self._msg_lbl)

        self._info_gb = QGroupBox(self)
        info_layout = QVBoxLayout(self._info_gb)
        self._lbl_target = QLabel(self)
        self._lbl_existing = QLabel(self)
        self._lbl_source = QLabel(self)
        self._lbl_new = QLabel(self)
        for lbl in (self._lbl_target, self._lbl_existing, self._lbl_source, self._lbl_new):
            info_layout.addWidget(lbl)
        layout.addWidget(self._info_gb)

        batch_layout = QHBoxLayout()
        batch_layout.setSpacing(space("sm"))
        self._btn_overwrite = QPushButton(self)
        self._btn_overwrite.setDefault(True)
        self._btn_overwrite_all = QPushButton(self)
        self._btn_overwrite_all.setAutoDefault(False)
        self._btn_skip = QPushButton(self)
        self._btn_skip.setAutoDefault(False)
        self._btn_skip_all = QPushButton(self)
        self._btn_skip_all.setAutoDefault(False)
        self._btn_cancel = QPushButton(self)
        self._btn_cancel.setAutoDefault(False)

        def make_handler(dec: str):
            def handler():
                self.decision = dec
                self.accept()
            return handler

        self._btn_overwrite.clicked.connect(make_handler("overwrite"))
        self._btn_overwrite_all.clicked.connect(make_handler("overwrite_all"))
        self._btn_skip.clicked.connect(make_handler("skip"))
        self._btn_skip_all.clicked.connect(make_handler("skip_all"))
        self._btn_cancel.clicked.connect(make_handler("cancel"))

        batch_layout.addWidget(self._btn_overwrite_all)
        batch_layout.addWidget(self._btn_skip_all)
        batch_layout.addStretch()
        layout.addLayout(batch_layout)

        self._footer_divider = make_hairline_divider(self)
        layout.addWidget(self._footer_divider)

        self.button_box = QDialogButtonBox(self)
        self.button_box.addButton(self._btn_skip, QDialogButtonBox.ButtonRole.ActionRole)
        self.button_box.addButton(self._btn_cancel, QDialogButtonBox.ButtonRole.RejectRole)
        self.button_box.addButton(self._btn_overwrite, QDialogButtonBox.ButtonRole.AcceptRole)
        layout.addWidget(self.button_box)

        self.retranslate_ui()
        bind_theme(self, self._apply_theme_mode)

    def _apply_theme_mode(self) -> None:
        is_stylish = ThemeManager.instance().get_theme() == "stylish"
        self._header_bar.setVisible(is_stylish)
        self._compare_cards.setVisible(is_stylish)
        self._footer_divider.setVisible(is_stylish)
        self._msg_lbl.setVisible(not is_stylish)
        self._info_gb.setVisible(not is_stylish)

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        self.setWindowTitle(tr("Confirm File Overwrite"))
        self._msg_lbl.setText(tr("Target file already exists. Overwrite?"))
        self._header_bar.set_title(tr("Target file already exists. Overwrite?"))
        self._compare_cards.retranslate_ui()
        self._info_gb.setTitle(tr("File Details"))
        self._lbl_target.setText(f"<b>{tr('Target:')}</b> {self._dst}")
        self._lbl_existing.setText(
            f"   {tr('Existing:')} {_format_file_size(self._dst_size)}, {_format_mtime(self._dst_mtime)}"
        )
        self._lbl_source.setText(f"<b>{tr('Source:')}</b> {self._src}")
        self._lbl_new.setText(
            f"   {tr('New:')} {_format_file_size(self._src_size)}, {_format_mtime(self._src_mtime)}"
        )
        self._btn_overwrite.setText(tr("Overwrite"))
        self._btn_overwrite_all.setText(tr("Overwrite All"))
        self._btn_skip.setText(tr("Skip"))
        self._btn_skip_all.setText(tr("Skip All"))
        self._btn_cancel.setText(tr("Cancel"))


class SyncPerformDialog(QDialog):
    """
    Pre-flight execution modal for directory synchronization (fsyncdirsperformdlg.pas).
    Allows fine-grained selection of directional operations and overwrite confirmations.
    """
    def __init__(
        self,
        diffs: list[SyncDiffItem],
        left_dir: str,
        right_dir: str,
        parent=None,
        skipped_count: int = 0,
    ) -> None:
        super().__init__(parent)
        self.resize(540, 380)
        self.skipped_count = skipped_count
        self._left_dir, self._right_dir = left_dir, right_dir
        present_as_sheet(self)

        self.copy_r = sum(1 for d in diffs if d.operation == OP_COPY_RIGHT)
        self.copy_l = sum(1 for d in diffs if d.operation == OP_COPY_LEFT)
        self.del_r = sum(1 for d in diffs if d.operation == OP_DELETE_RIGHT)
        self.del_l = sum(1 for d in diffs if d.operation == OP_DELETE_LEFT)
        self.del_b = sum(1 for d in diffs if d.operation == OP_DELETE_BOTH)

        # Count how many files will be overwritten
        self.overwrites = sum(
            1 for d in diffs
            if (d.operation == OP_COPY_RIGHT and os.path.lexists(d.right_path) and not d.is_directory)
            or (d.operation == OP_COPY_LEFT and os.path.lexists(d.left_path) and not d.is_directory)
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        self._header_bar = DialogHeaderBar(
            "info",
            tr("Synchronize"),
            "",
            parent=self,
        )
        layout.addWidget(self._header_bar)

        # Paths overview
        self._paths_gb = QGroupBox(self)
        paths_layout = QVBoxLayout(self._paths_gb)
        self._lbl_l = QLabel(self)
        self._lbl_l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._lbl_r = QLabel(self)
        self._lbl_r.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        paths_layout.addWidget(self._lbl_l)
        paths_layout.addWidget(self._lbl_r)
        layout.addWidget(self._paths_gb)

        # Operations group
        self._ops_gb = QGroupBox(self)
        ops_layout = QVBoxLayout(self._ops_gb)

        self.chk_copy_right = QCheckBox(self)
        self.chk_copy_right.setChecked(self.copy_r > 0)
        self.chk_copy_right.setEnabled(self.copy_r > 0)
        ops_layout.addWidget(self.chk_copy_right)

        self.chk_copy_left = QCheckBox(self)
        self.chk_copy_left.setChecked(self.copy_l > 0)
        self.chk_copy_left.setEnabled(self.copy_l > 0)
        ops_layout.addWidget(self.chk_copy_left)

        self.chk_delete_right = QCheckBox(self)
        self.chk_delete_right.setChecked(self.del_r > 0)
        self.chk_delete_right.setEnabled(self.del_r > 0)
        ops_layout.addWidget(self.chk_delete_right)

        self.chk_delete_left = QCheckBox(self)
        self.chk_delete_left.setChecked(self.del_l > 0)
        self.chk_delete_left.setEnabled(self.del_l > 0)
        ops_layout.addWidget(self.chk_delete_left)

        self.chk_delete_both = QCheckBox(self)
        self.chk_delete_both.setChecked(self.del_b > 0)
        self.chk_delete_both.setEnabled(self.del_b > 0)
        ops_layout.addWidget(self.chk_delete_both)

        # Overwrite confirm
        self.chk_confirm_overwrites = QCheckBox(self)
        self.chk_confirm_overwrites.setChecked(self.overwrites > 0)
        self.chk_confirm_overwrites.setEnabled(self.overwrites > 0)
        ops_layout.addWidget(self.chk_confirm_overwrites)

        self.lbl_skipped: QLabel | None = None
        if self.skipped_count > 0:
            self.lbl_skipped = QLabel(self)
            bind_style(self.lbl_skipped, "color: {secondary}; font-style: italic;")
            ops_layout.addWidget(self.lbl_skipped)

        layout.addWidget(self._ops_gb)

        self._footer_divider = make_hairline_divider(self)
        layout.addWidget(self._footer_divider)

        # Buttons
        self.button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        layout.addWidget(self.button_box)

        self.retranslate_ui()
        bind_theme(self, self._apply_theme_mode)

    def _apply_theme_mode(self) -> None:
        is_stylish = ThemeManager.instance().get_theme() == "stylish"
        self._header_bar.setVisible(is_stylish)
        self._footer_divider.setVisible(is_stylish)

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change)."""
        self.setWindowTitle(tr("Synchronize"))
        self._header_bar.set_title(tr("Synchronize"))
        self._paths_gb.setTitle(tr("Paths"))
        self._lbl_l.setText(f"<b>{tr('Left:')}</b> {self._left_dir}")
        self._lbl_r.setText(f"<b>{tr('Right:')}</b> {self._right_dir}")
        self._ops_gb.setTitle(tr("Operations"))
        self.chk_copy_right.setText(
            safe_tr("Copy Left -> Right (%d %s)", self.copy_r, ntr("item", "items", self.copy_r))
        )
        self.chk_copy_left.setText(
            safe_tr("Copy Right -> Left (%d %s)", self.copy_l, ntr("item", "items", self.copy_l))
        )
        self.chk_delete_right.setText(
            safe_tr("Delete from Right (%d %s)", self.del_r, ntr("item", "items", self.del_r))
        )
        self.chk_delete_left.setText(
            safe_tr("Delete from Left (%d %s)", self.del_l, ntr("item", "items", self.del_l))
        )
        self.chk_delete_both.setText(
            safe_tr("Delete on Both (%d %s)", self.del_b, ntr("item", "items", self.del_b))
        )
        if self.overwrites > 0:
            self.chk_confirm_overwrites.setText(
                safe_tr("Confirm overwrite of existing files (%d will be overwritten)", self.overwrites)
            )
        else:
            self.chk_confirm_overwrites.setText(tr("Confirm overwrite of existing files"))
        if self.lbl_skipped is not None:
            self.lbl_skipped.setText(
                safe_tr("Skipped / Conflicts: %d items (will not be synchronized)", self.skipped_count)
            )
        ok_btn = self.button_box.button(QDialogButtonBox.StandardButton.Ok)
        if ok_btn:
            ok_btn.setText(tr("Start Synchronization"))

    def enabled_operations(self) -> set[str]:
        ops: set[str] = set()
        if self.chk_copy_right.isChecked():
            ops.add(OP_COPY_RIGHT)
        if self.chk_copy_left.isChecked():
            ops.add(OP_COPY_LEFT)
        if self.chk_delete_right.isChecked():
            ops.add(OP_DELETE_RIGHT)
        if self.chk_delete_left.isChecked():
            ops.add(OP_DELETE_LEFT)
        if self.chk_delete_both.isChecked():
            ops.add(OP_DELETE_BOTH)
        return ops

    def confirm_overwrites(self) -> bool:
        return self.chk_confirm_overwrites.isChecked()


class SyncErrorsDialog(QDialog):
    """Scrollable error report dialog shown after a sync with failures."""
    def __init__(self, errors: list[str], summary: str, parent=None) -> None:
        super().__init__(parent)
        self.resize(640, 400)
        layout = QVBoxLayout(self)
        lbl = QLabel(summary, self)
        lbl.setWordWrap(True)
        layout.addWidget(lbl)
        self._error_text = QPlainTextEdit(self)
        self._error_text.setReadOnly(True)
        self._error_text.setPlainText("\n".join(errors))
        layout.addWidget(self._error_text)
        btn_layout = QHBoxLayout()
        self._copy_btn = QPushButton(self)
        self._copy_btn.clicked.connect(self._copy_all)
        self._close_btn = QPushButton(self)
        self._close_btn.clicked.connect(self.accept)
        btn_layout.addWidget(self._copy_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self._close_btn)
        layout.addLayout(btn_layout)

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """Re-apply every translatable string (called on live language change).

        The summary and error lines are produced (already translated) by the
        caller at sync time and are left as-is.
        """
        self.setWindowTitle(tr("Sync Errors Summary"))
        self._copy_btn.setText(tr("Copy All"))
        self._close_btn.setText(tr("Close"))

    def _copy_all(self) -> None:
        QApplication.clipboard().setText(self._error_text.toPlainText())


