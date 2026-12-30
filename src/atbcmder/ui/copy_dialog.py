"""
Copy/Move Dialog (fcopydlg.pas port).

Full TC/Double Commander-style copy dialog with:
  1. Header & Destination: title, prompt, destination input (supports copy-and-rename)
  2. Action Buttons: Options toggle, Add to Queue #1 (F2) with dropdown for #2/#3, Cancel, Copy/Move
  3. Advanced Options: conflict resolution dropdowns, filter/template, file attributes & behaviors
  4. Save these options as default button

The dialog returns CopyDialogResult with the destination path, CopyOptions,
and the queue index (None = foreground Start, 0/1/2 = Queue #1/#2/#3).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QGroupBox, QCheckBox, QComboBox, QFormLayout, QFileDialog,
    QToolButton, QMenu, QWidget,
)

from atbcmder.core.copy_options import (
    CopyOptions, ConflictMode, from_config, to_config,
)
from atbcmder.core.i18n import safe_ntr, safe_tr, tr
from atbcmder.core.transfer_queue import get_queue_manager
from atbcmder.utils.path_utils import real_home
from atbcmder.utils.qmessagebox_patch import present_as_sheet
from atbcmder.core.theme_metrics import insets, space
from .dialog_chrome import DialogCardFrame, DialogHeaderBar, make_hairline_divider


@dataclass
class CopyDialogResult:
    """Result returned by CopyDialog.exec()."""
    accepted: bool
    dest_path: str = ""
    options: Optional[CopyOptions] = None
    queue_index: Optional[int] = None  # None = foreground, 0/1/2 = Queue #1/#2/#3


class CopyDialog(QDialog):
    """TC-style Copy/Move file dialog with advanced options panel."""

    def __init__(
        self,
        sources: list[str],
        dest_dir: str,
        move: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._sources = sources
        self._move = move
        self._dest_dir = dest_dir
        self._result = CopyDialogResult(accepted=False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        self.setWindowTitle(self._title_text())
        self.setMinimumWidth(620)
        present_as_sheet(self)
        self._build_ui()
        self._load_options()
        self.advanced_group.setVisible(False)
        self.save_default_btn.setVisible(False)
        self.retranslate_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*insets("window"))
        layout.setSpacing(space("md"))

        # --- Section 1: Header & Destination ---
        # The heading repeats the title: a macOS sheet has no title bar (#454).
        prompt_text = self._title_text()

        self._header_bar = DialogHeaderBar(
            symbol_name=self._header_symbol(),
            title=prompt_text,
            parent=self,
        )
        # Compatibility alias: callers/tests read the heading through prompt_label.
        self.prompt_label = self._header_bar.title_label
        layout.addWidget(self._header_bar)

        # Destination input row (inside a rounded card)
        self.dest_card = DialogCardFrame(self)
        dest_layout = QHBoxLayout(self.dest_card)
        dest_layout.setContentsMargins(*insets("md"))
        dest_layout.setSpacing(space("md"))
        self.dest_label = QLabel(tr("To:"), self)
        self.dest_edit = QLineEdit(self._dest_dir, self)
        self.dest_label.setBuddy(self.dest_edit)
        self.dest_edit.textChanged.connect(self._update_dest_description)
        self._select_destination()
        self.dest_edit.setFocus()
        self.browse_btn = QPushButton("...", self)
        self.browse_btn.setMinimumWidth(34)
        self.browse_btn.setProperty("variant", "inline")
        self.browse_btn.setAutoDefault(False)
        self.browse_btn.clicked.connect(self._on_browse)
        dest_layout.addWidget(self.dest_label)
        dest_layout.addWidget(self.dest_edit)
        dest_layout.addWidget(self.browse_btn)
        layout.addWidget(self.dest_card)

        layout.addWidget(make_hairline_divider(self))

        # --- Section 2: Action Buttons ---
        btn_layout = QHBoxLayout()

        self.options_btn = QPushButton(tr("Options"), self)
        self.options_btn.setCheckable(True)
        self.options_btn.setChecked(False)
        self.options_btn.setAutoDefault(False)
        self.options_btn.clicked.connect(self._on_toggle_options)
        btn_layout.addWidget(self.options_btn)

        btn_layout.addStretch()

        # Add To Queue (F2) with dropdown for Queue #2/#3
        self.queue_tool = QToolButton(self)
        self.queue_tool.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.queue_tool.setText(safe_tr("Add to Queue #%d", 1))
        self.queue_tool.clicked.connect(lambda: self._on_queue(0))
        queue_menu = QMenu(self.queue_tool)
        self._queue_act1 = queue_menu.addAction("")
        self._queue_act1.triggered.connect(lambda: self._on_queue(0))
        self._queue_act2 = queue_menu.addAction("")
        self._queue_act2.triggered.connect(lambda: self._on_queue(1))
        self._queue_act3 = queue_menu.addAction("")
        self._queue_act3.triggered.connect(lambda: self._on_queue(2))
        queue_menu.aboutToShow.connect(self._refresh_queue_labels)
        self.queue_tool.setMenu(queue_menu)
        btn_layout.addWidget(self.queue_tool)
        self._refresh_queue_labels()

        # F2 = Add To Queue #1 (fcopymovedlg.pas cm_AddToQueue on the default queue).
        self._queue_shortcut = QShortcut(QKeySequence(Qt.Key.Key_F2), self)
        self._queue_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._queue_shortcut.activated.connect(lambda: self._on_queue(0))

        self.cancel_btn = QPushButton(tr("Cancel"), self)
        self.cancel_btn.setAutoDefault(False)
        self.cancel_btn.clicked.connect(self.reject)

        # The main button names the action (HIG "Be action oriented").
        self.start_btn = QPushButton(self._action_text(), self)
        self.start_btn.setDefault(True)
        self.start_btn.clicked.connect(self._on_start)

        # Platform order via roles (macOS: Cancel left of the default Start button).
        self.button_box = QDialogButtonBox(self)
        self.button_box.addButton(self.cancel_btn, QDialogButtonBox.ButtonRole.RejectRole)
        self.button_box.addButton(self.start_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        btn_layout.addWidget(self.button_box)

        layout.addLayout(btn_layout)

        # --- Section 3: Advanced Options Panel ---
        self.advanced_group = QGroupBox(tr("Options"), self)
        advanced_layout = QVBoxLayout(self.advanced_group)

        # 3.1 Conflict Resolution (top-left)
        conflict_form = QFormLayout()
        from .typography import configure_form
        configure_form(conflict_form)

        self.file_exists_combo = QComboBox(self)
        self.file_exists_combo.addItems([
            tr("Ask"), tr("Overwrite"), tr("Skip"), tr("Overwrite older"),
            tr("Rename copied"), tr("Auto-rename target"),
        ])
        self.file_exists_label = QLabel(tr("When f&ile exists:"), self)
        conflict_form.addRow(self.file_exists_label, self.file_exists_combo)

        self.dir_exists_combo = QComboBox(self)
        self.dir_exists_combo.addItems([
            tr("Ask"), tr("Overwrite"), tr("Skip"), tr("Merge"),
        ])
        self.dir_exists_label = QLabel(tr("When &directory exists:"), self)
        conflict_form.addRow(self.dir_exists_label, self.dir_exists_combo)

        self.attr_combo = QComboBox(self)
        self.attr_combo.addItems([tr("Ask"), tr("Skip")])
        self.attr_label = QLabel(tr("When cannot set &property:"), self)
        conflict_form.addRow(self.attr_label, self.attr_combo)

        # 3.2 Filter & Templates (bottom-left)
        filter_form = QFormLayout()
        from .typography import configure_form
        configure_form(filter_form)

        self.exclude_empty_check = QCheckBox(tr("Exclude empty directories"), self)
        filter_form.addRow(self.exclude_empty_check)

        # 3.3 Attributes & Behaviors (right side)
        attr_layout = QVBoxLayout()

        self.check_free_space_check = QCheckBox(tr("Check free space"), self)
        attr_layout.addWidget(self.check_free_space_check)

        self.reserve_space_check = QCheckBox(tr("Reserve space"), self)
        attr_layout.addWidget(self.reserve_space_check)

        self.follow_links_check = QCheckBox(tr("Follow links"), self)
        self.follow_links_check.setTristate(True)
        attr_layout.addWidget(self.follow_links_check)

        self.correct_links_check = QCheckBox(tr("Correct links"), self)
        attr_layout.addWidget(self.correct_links_check)

        self.copy_attributes_check = QCheckBox(tr("Copy attributes"), self)
        self.copy_attributes_check.toggled.connect(self._on_copy_attributes_toggled)
        attr_layout.addWidget(self.copy_attributes_check)

        self.drop_readonly_check = QCheckBox(tr("Drop readonly flag"), self)
        # Indent the dependent option under "Copy attributes" via layout margins.
        drop_readonly_row = QHBoxLayout()
        drop_readonly_row.setContentsMargins(*insets("window", "none", "none", "none"))
        drop_readonly_row.addWidget(self.drop_readonly_check)
        attr_layout.addLayout(drop_readonly_row)

        self.copy_datetime_check = QCheckBox(tr("Copy date/time"), self)
        attr_layout.addWidget(self.copy_datetime_check)

        self.copy_ownership_check = QCheckBox(tr("Copy ownership"), self)
        attr_layout.addWidget(self.copy_ownership_check)

        # Verify section
        verify_layout = QHBoxLayout()
        self.verify_check = QCheckBox(tr("Verify after copy"), self)
        verify_layout.addWidget(self.verify_check)
        self.verify_algo_combo = QComboBox(self)
        self.verify_algo_combo.addItems(["SHA-256", "MD5", "SHA-1", "CRC32"])
        self.verify_algo_combo.setCurrentText("SHA-256")
        verify_layout.addWidget(self.verify_algo_combo)
        attr_layout.addLayout(verify_layout)

        # Put conflict+filter on left, attributes on right in a horizontal layout
        left_col = QVBoxLayout()
        left_col.addLayout(conflict_form)
        left_col.addLayout(filter_form)
        left_col.addStretch()
        options_row = QHBoxLayout()
        options_row.addLayout(left_col)
        options_row.addLayout(attr_layout)
        advanced_layout.addLayout(options_row)

        layout.addWidget(self.advanced_group)

        # --- Save as default button ---
        self.save_default_btn = QPushButton(tr("Save these options as default"), self)
        self.save_default_btn.setAutoDefault(False)
        self.save_default_btn.clicked.connect(self._on_save_default)
        layout.addWidget(self.save_default_btn)

    def _load_options(self) -> None:
        """Load CopyOptions from config and populate all widgets."""
        opts = from_config()
        self._opts = opts

        # Conflict modes
        self._set_combo_by_data(self.file_exists_combo, opts.conflict_file, [
            ConflictMode.ASK, ConflictMode.OVERWRITE, ConflictMode.SKIP,
            ConflictMode.OVERWRITE_OLDER, ConflictMode.RENAME_COPIED,
            ConflictMode.AUTO_RENAME_TARGET,
        ])
        self._set_combo_by_data(self.dir_exists_combo, opts.conflict_dir, [
            ConflictMode.ASK, ConflictMode.OVERWRITE, ConflictMode.SKIP,
            ConflictMode.MERGE,
        ])
        self._set_combo_by_data(self.attr_combo, opts.conflict_attr, [
            ConflictMode.ASK, ConflictMode.SKIP_ATTR,
        ])

        # Filters
        self.exclude_empty_check.setChecked(opts.exclude_empty_dirs)

        # Attributes
        self.check_free_space_check.setChecked(opts.check_free_space)
        self.reserve_space_check.setChecked(opts.reserve_space)

        # Follow links tristate: None = PartiallyChecked, True = Checked, False = Unchecked
        if opts.follow_links is None:
            self.follow_links_check.setCheckState(Qt.CheckState.PartiallyChecked)
        elif opts.follow_links:
            self.follow_links_check.setCheckState(Qt.CheckState.Checked)
        else:
            self.follow_links_check.setCheckState(Qt.CheckState.Unchecked)

        self.correct_links_check.setChecked(opts.correct_links)
        self.copy_attributes_check.setChecked(opts.copy_attributes)
        self.drop_readonly_check.setChecked(opts.drop_readonly)
        self.drop_readonly_check.setEnabled(opts.copy_attributes)
        self.copy_datetime_check.setChecked(opts.copy_date_time)
        self.copy_ownership_check.setChecked(opts.copy_ownership)

        # Verify
        self.verify_check.setChecked(opts.verify)
        algo_map = {"sha256": "SHA-256", "md5": "MD5", "sha1": "SHA-1", "crc32": "CRC32"}
        self.verify_algo_combo.setCurrentText(algo_map.get(opts.verify_algorithm, "SHA-256"))

    def _set_combo_by_data(self, combo: QComboBox, value: str, data_list: list[str]) -> None:
        """Set combo index by matching the value against a data list."""
        if value in data_list:
            combo.setCurrentIndex(data_list.index(value))

    def _collect_options(self) -> CopyOptions:
        """Build a CopyOptions from the current widget states."""
        file_modes = [
            ConflictMode.ASK, ConflictMode.OVERWRITE, ConflictMode.SKIP,
            ConflictMode.OVERWRITE_OLDER, ConflictMode.RENAME_COPIED,
            ConflictMode.AUTO_RENAME_TARGET,
        ]
        dir_modes = [ConflictMode.ASK, ConflictMode.OVERWRITE, ConflictMode.SKIP, ConflictMode.MERGE]
        attr_modes = [ConflictMode.ASK, ConflictMode.SKIP_ATTR]

        state = self.follow_links_check.checkState()
        if state == Qt.CheckState.PartiallyChecked:
            fl: bool | None = None
        elif state == Qt.CheckState.Checked:
            fl = True
        else:
            fl = False

        algo_map = {"SHA-256": "sha256", "MD5": "md5", "SHA-1": "sha1", "CRC32": "crc32"}

        return CopyOptions(
            conflict_file=file_modes[self.file_exists_combo.currentIndex()],
            conflict_dir=dir_modes[self.dir_exists_combo.currentIndex()],
            conflict_attr=attr_modes[self.attr_combo.currentIndex()],
            check_free_space=self.check_free_space_check.isChecked(),
            reserve_space=self.reserve_space_check.isChecked(),
            follow_links=fl,
            correct_links=self.correct_links_check.isChecked(),
            copy_attributes=self.copy_attributes_check.isChecked(),
            drop_readonly=self.drop_readonly_check.isChecked(),
            copy_date_time=self.copy_datetime_check.isChecked(),
            copy_ownership=self.copy_ownership_check.isChecked(),
            exclude_empty_dirs=self.exclude_empty_check.isChecked(),
            verify=self.verify_check.isChecked(),
            verify_algorithm=algo_map.get(self.verify_algo_combo.currentText(), "sha256"),
        )

    def _on_copy_attributes_toggled(self, checked: bool) -> None:
        """Enable/disable Drop readonly flag based on Copy attributes state."""
        self.drop_readonly_check.setEnabled(checked)

    def _on_toggle_options(self) -> None:
        """Show/hide the advanced options panel and save-as-default button."""
        visible = self.options_btn.isChecked()
        self.advanced_group.setVisible(visible)
        self.save_default_btn.setVisible(visible)
        self.adjustSize()

    def _on_browse(self) -> None:
        """Open directory browser for destination."""
        path = QFileDialog.getExistingDirectory(
            self, tr("Select destination"),
            self.dest_edit.text() or real_home(),
        )
        if path:
            self.dest_edit.setText(path)
            self._select_destination()

    def _on_start(self) -> None:
        """Start copy in foreground."""
        self._result.accepted = True
        self._result.dest_path = self.dest_edit.text().strip()
        self._result.options = self._collect_options()
        self._result.queue_index = None
        self.accept()

    def _on_queue(self, queue_index: int) -> None:
        """Add to the specified background queue."""
        self._result.accepted = True
        self._result.dest_path = self.dest_edit.text().strip()
        self._result.options = self._collect_options()
        self._result.queue_index = queue_index
        self.accept()

    def _refresh_queue_labels(self) -> None:
        """Show how many tasks each queue already holds so an idle one is easy to pick."""
        queues = get_queue_manager().queues
        for i, act in enumerate((self._queue_act1, self._queue_act2, self._queue_act3)):
            count = queues[i].active_count()
            if count:
                act.setText(safe_tr("Queue #%d (%d active)", i + 1, count))
            else:
                act.setText(safe_tr("Queue #%d", i + 1))
        self.queue_tool.setToolTip(tr("Add to background queue #1 (F2)"))

    def _on_save_default(self) -> None:
        """Persist current options as the default for future copy dialogs."""
        opts = self._collect_options()
        to_config(opts)

    @property
    def result(self) -> CopyDialogResult:
        return self._result

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslate_ui()
        super().changeEvent(event)

    def _title_text(self) -> str:
        """Name the items: 'Copy “beta.md”' or 'Copy 12 Items' (#454)."""
        count = len(self._sources)
        if count == 1:
            name = os.path.basename(self._sources[0].rstrip("/")) or self._sources[0]
            return safe_tr("Move “%s”", name) if self._move else safe_tr("Copy “%s”", name)
        if self._move:
            return safe_ntr("Move %d Item", "Move %d Items", count)
        return safe_ntr("Copy %d Item", "Copy %d Items", count)

    def _action_text(self) -> str:
        return tr("Move") if self._move else tr("Copy")

    def _header_symbol(self) -> str:
        return "folder" if self._move else "document"

    def _select_destination(self) -> None:
        """Select the whole destination with the cursor at its start, so the start stays in view."""
        text = self.dest_edit.text()
        self.dest_edit.setSelection(len(text), -len(text))

    def _update_dest_description(self, text: str) -> None:
        """Expose the full destination path in a tooltip and to VoiceOver."""
        self.dest_edit.setToolTip(text)
        self.dest_edit.setAccessibleDescription(text)
        self.dest_edit.setAccessibleName(tr("Destination"))

    def retranslate_ui(self) -> None:
        self.prompt_label.setText(self._title_text())
        self.setWindowTitle(self._title_text())
        self.dest_label.setText(tr("To:"))
        self.options_btn.setText(tr("Options"))
        self.queue_tool.setText(safe_tr("Add to Queue #%d", 1))
        self._refresh_queue_labels()
        self.cancel_btn.setText(tr("Cancel"))
        self.start_btn.setText(self._action_text())
        self._update_dest_description(self.dest_edit.text())
        self.advanced_group.setTitle(tr("Options"))
        self.file_exists_label.setText(tr("When f&ile exists:"))
        for i, label in enumerate((
            tr("Ask"), tr("Overwrite"), tr("Skip"), tr("Overwrite older"),
            tr("Rename copied"), tr("Auto-rename target"),
        )):
            if i < self.file_exists_combo.count():
                self.file_exists_combo.setItemText(i, label)
        self.dir_exists_label.setText(tr("When &directory exists:"))
        for i, label in enumerate((tr("Ask"), tr("Overwrite"), tr("Skip"), tr("Merge"))):
            if i < self.dir_exists_combo.count():
                self.dir_exists_combo.setItemText(i, label)
        self.attr_label.setText(tr("When cannot set &property:"))
        for i, label in enumerate((tr("Ask"), tr("Skip"))):
            if i < self.attr_combo.count():
                self.attr_combo.setItemText(i, label)
        self.exclude_empty_check.setText(tr("Exclude empty directories"))
        self.check_free_space_check.setText(tr("Check free space"))
        self.reserve_space_check.setText(tr("Reserve space"))
        self.follow_links_check.setText(tr("Follow links"))
        self.correct_links_check.setText(tr("Correct links"))
        self.copy_attributes_check.setText(tr("Copy attributes"))
        self.drop_readonly_check.setText(tr("Drop readonly flag"))
        self.copy_datetime_check.setText(tr("Copy date/time"))
        self.copy_ownership_check.setText(tr("Copy ownership"))
        self.verify_check.setText(tr("Verify after copy"))
        self.save_default_btn.setText(tr("Save these options as default"))
