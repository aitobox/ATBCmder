"""
File operations configuration page (copy/move/delete defaults).

Exposes all CopyOptions defaults plus copy buffer size, persisted to the
operations config block. Mirrors the structure of page_packer.py.
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QFormLayout, QComboBox, QLabel, QVBoxLayout, QGroupBox,
    QCheckBox, QSpinBox, QHBoxLayout, QWidget,
)

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.copy_options import ConflictMode
from atbcmder.core.i18n import tr


class OperationsPage(BaseOptionsPage):
    """File operations options page (copy/move defaults)."""

    page_title = "Operations"
    page_category = "File Ops"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._loading = False
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # --- Conflict resolution group ---
        self._conflict_group = QGroupBox()
        conflict_form = QFormLayout(self._conflict_group)

        self._file_exists_combo = QComboBox()
        self._file_exists_combo.addItems([
            tr("Ask"), tr("Overwrite"), tr("Skip"), tr("Overwrite older"),
            tr("Rename copied"), tr("Auto-rename target"),
        ])
        self._file_exists_label = QLabel()
        conflict_form.addRow(self._file_exists_label, self._file_exists_combo)

        self._dir_exists_combo = QComboBox()
        self._dir_exists_combo.addItems([
            tr("Ask"), tr("Overwrite"), tr("Skip"), tr("Merge"),
        ])
        self._dir_exists_label = QLabel()
        conflict_form.addRow(self._dir_exists_label, self._dir_exists_combo)

        self._attr_combo = QComboBox()
        self._attr_combo.addItems([tr("Ask"), tr("Skip")])
        self._attr_label = QLabel()
        conflict_form.addRow(self._attr_label, self._attr_combo)

        layout.addWidget(self._conflict_group)

        # --- File attributes group ---
        self._attr_group = QGroupBox()
        attr_layout = QVBoxLayout(self._attr_group)

        self._check_free_space_check = QCheckBox()
        attr_layout.addWidget(self._check_free_space_check)

        self._reserve_space_check = QCheckBox()
        attr_layout.addWidget(self._reserve_space_check)

        self._follow_links_check = QCheckBox()
        self._follow_links_check.setTristate(True)
        attr_layout.addWidget(self._follow_links_check)

        self._correct_links_check = QCheckBox()
        attr_layout.addWidget(self._correct_links_check)

        self._copy_attributes_check = QCheckBox()
        attr_layout.addWidget(self._copy_attributes_check)

        self._drop_readonly_check = QCheckBox()
        self._drop_readonly_check.setStyleSheet("QCheckBox { margin-left: 20px; }")
        attr_layout.addWidget(self._drop_readonly_check)

        self._copy_datetime_check = QCheckBox()
        attr_layout.addWidget(self._copy_datetime_check)

        self._copy_ownership_check = QCheckBox()
        attr_layout.addWidget(self._copy_ownership_check)

        layout.addWidget(self._attr_group)

        # --- Filter & verify group ---
        self._filter_group = QGroupBox()
        filter_form = QFormLayout(self._filter_group)

        self._exclude_empty_check = QCheckBox()
        filter_form.addRow(self._exclude_empty_check)

        self._verify_check = QCheckBox()
        filter_form.addRow(self._verify_check)

        verify_algo_row = QHBoxLayout()
        self._verify_algo_combo = QComboBox()
        self._verify_algo_combo.addItems(["SHA-256", "MD5", "SHA-1", "CRC32"])
        self._verify_algo_label = QLabel()
        verify_algo_row.addWidget(self._verify_algo_label)
        verify_algo_row.addWidget(self._verify_algo_combo)
        verify_algo_row.addStretch()
        filter_form.addRow("", verify_algo_row)

        layout.addWidget(self._filter_group)

        # --- Buffer size group ---
        self._buffer_group = QGroupBox()
        buffer_form = QFormLayout(self._buffer_group)

        self._buffer_spin = QSpinBox()
        self._buffer_spin.setRange(1024, 16777216)
        self._buffer_spin.setSingleStep(1024)
        self._buffer_label = QLabel()
        buffer_form.addRow(self._buffer_label, self._buffer_spin)

        layout.addWidget(self._buffer_group)
        layout.addStretch()

        for combo in (
            self._file_exists_combo,
            self._dir_exists_combo,
            self._attr_combo,
            self._verify_algo_combo,
        ):
            combo.currentIndexChanged.connect(self._on_control_changed)
        for check in (
            self._check_free_space_check,
            self._reserve_space_check,
            self._follow_links_check,
            self._correct_links_check,
            self._copy_attributes_check,
            self._drop_readonly_check,
            self._copy_datetime_check,
            self._copy_ownership_check,
            self._exclude_empty_check,
            self._verify_check,
        ):
            check.stateChanged.connect(self._on_control_changed)
        self._buffer_spin.valueChanged.connect(self._on_control_changed)

        self.retranslate_ui()

    def _on_control_changed(self, *_args) -> None:
        if not self._loading:
            self.mark_dirty()

    def retranslate_ui(self) -> None:
        self._conflict_group.setTitle(tr("Conflict Resolution"))
        self._file_exists_label.setText(tr("When file exists:"))
        self._dir_exists_label.setText(tr("When directory exists:"))
        self._attr_label.setText(tr("When cannot set property:"))
        self._file_exists_combo.setItemText(0, tr("Ask"))
        self._file_exists_combo.setItemText(1, tr("Overwrite"))
        self._file_exists_combo.setItemText(2, tr("Skip"))
        self._file_exists_combo.setItemText(3, tr("Overwrite older"))
        self._file_exists_combo.setItemText(4, tr("Rename copied"))
        self._file_exists_combo.setItemText(5, tr("Auto-rename target"))
        self._dir_exists_combo.setItemText(0, tr("Ask"))
        self._dir_exists_combo.setItemText(1, tr("Overwrite"))
        self._dir_exists_combo.setItemText(2, tr("Skip"))
        self._dir_exists_combo.setItemText(3, tr("Merge"))
        self._attr_combo.setItemText(0, tr("Ask"))
        self._attr_combo.setItemText(1, tr("Skip"))


        self._attr_group.setTitle(tr("File Attributes"))
        self._check_free_space_check.setText(tr("Check free space"))
        self._reserve_space_check.setText(tr("Reserve space"))
        self._follow_links_check.setText(tr("Follow links (tri-state)"))
        self._correct_links_check.setText(tr("Correct links"))
        self._copy_attributes_check.setText(tr("Copy attributes (xattr)"))
        self._drop_readonly_check.setText(tr("Drop readonly flag"))
        self._copy_datetime_check.setText(tr("Copy date/time"))
        self._copy_ownership_check.setText(tr("Copy ownership"))

        self._filter_group.setTitle(tr("Filter & Verification").replace("&&", "&").replace("&", "&&"))
        self._exclude_empty_check.setText(tr("Exclude empty directories"))
        self._verify_check.setText(tr("Verify after copy"))
        self._verify_algo_label.setText(tr("Verify algorithm:"))

        self._buffer_group.setTitle(tr("Copy Buffer"))
        self._buffer_label.setText(tr("Buffer size (bytes):"))

    def _apply_values(self, getter) -> None:
        """Populate all 15 widgets from *getter(key, default)* without firing dirty signals."""
        self._loading = True
        try:
            file_modes = [ConflictMode.ASK, ConflictMode.OVERWRITE, ConflictMode.SKIP,
                          ConflictMode.OVERWRITE_OLDER, ConflictMode.RENAME_COPIED,
                          ConflictMode.AUTO_RENAME_TARGET]
            val = getter("conflict_file", ConflictMode.ASK)
            if val in file_modes:
                self._file_exists_combo.setCurrentIndex(file_modes.index(val))

            dir_modes = [ConflictMode.ASK, ConflictMode.OVERWRITE, ConflictMode.SKIP, ConflictMode.MERGE]
            val = getter("conflict_dir", ConflictMode.ASK)
            if val in dir_modes:
                self._dir_exists_combo.setCurrentIndex(dir_modes.index(val))

            attr_modes = [ConflictMode.ASK, ConflictMode.SKIP_ATTR]
            val = getter("conflict_attr", ConflictMode.ASK)
            if val in attr_modes:
                self._attr_combo.setCurrentIndex(attr_modes.index(val))

            self._check_free_space_check.setChecked(bool(getter("check_free_space", True)))
            self._reserve_space_check.setChecked(bool(getter("reserve_space", True)))

            fl = getter("follow_links", True)
            from PySide6.QtCore import Qt
            if fl == "default" or fl is None:
                self._follow_links_check.setCheckState(Qt.CheckState.PartiallyChecked)
            elif fl:
                self._follow_links_check.setCheckState(Qt.CheckState.Checked)
            else:
                self._follow_links_check.setCheckState(Qt.CheckState.Unchecked)

            self._correct_links_check.setChecked(bool(getter("correct_links", False)))
            self._copy_attributes_check.setChecked(bool(getter("copy_attributes", True)))
            self._drop_readonly_check.setChecked(bool(getter("drop_readonly", False)))
            self._copy_datetime_check.setChecked(bool(getter("copy_date_time", True)))
            self._copy_ownership_check.setChecked(bool(getter("copy_ownership", False)))

            self._exclude_empty_check.setChecked(bool(getter("exclude_empty_dirs", True)))
            self._verify_check.setChecked(bool(getter("verify", False)))
            algo_map = {"sha256": "SHA-256", "md5": "MD5", "sha1": "SHA-1", "crc32": "CRC32"}
            self._verify_algo_combo.setCurrentText(
                algo_map.get(getter("verify_algorithm", "sha256"), "SHA-256")
            )

            self._buffer_spin.setValue(int(getter("copy_buffer_size", 524288)))
        finally:
            self._loading = False

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._apply_values(lambda key, default: cfg.get("operations", key, default=default))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()

        file_modes = [ConflictMode.ASK, ConflictMode.OVERWRITE, ConflictMode.SKIP,
                      ConflictMode.OVERWRITE_OLDER, ConflictMode.RENAME_COPIED,
                      ConflictMode.AUTO_RENAME_TARGET]
        dir_modes = [ConflictMode.ASK, ConflictMode.OVERWRITE, ConflictMode.SKIP, ConflictMode.MERGE]
        attr_modes = [ConflictMode.ASK, ConflictMode.SKIP_ATTR]

        cfg.set("operations", "conflict_file", file_modes[self._file_exists_combo.currentIndex()])
        cfg.set("operations", "conflict_dir", dir_modes[self._dir_exists_combo.currentIndex()])
        cfg.set("operations", "conflict_attr", attr_modes[self._attr_combo.currentIndex()])
        cfg.set("operations", "check_free_space", self._check_free_space_check.isChecked())
        cfg.set("operations", "reserve_space", self._reserve_space_check.isChecked())

        from PySide6.QtCore import Qt
        state = self._follow_links_check.checkState()
        fl_val = "default" if state == Qt.CheckState.PartiallyChecked else (
            True if state == Qt.CheckState.Checked else False
        )
        cfg.set("operations", "follow_links", fl_val)

        cfg.set("operations", "correct_links", self._correct_links_check.isChecked())
        cfg.set("operations", "copy_attributes", self._copy_attributes_check.isChecked())
        cfg.set("operations", "drop_readonly", self._drop_readonly_check.isChecked())
        cfg.set("operations", "copy_date_time", self._copy_datetime_check.isChecked())
        cfg.set("operations", "copy_ownership", self._copy_ownership_check.isChecked())
        cfg.set("operations", "exclude_empty_dirs", self._exclude_empty_check.isChecked())
        cfg.set("operations", "verify", self._verify_check.isChecked())

        algo_map = {"SHA-256": "sha256", "MD5": "md5", "SHA-1": "sha1", "CRC32": "crc32"}
        cfg.set("operations", "verify_algorithm", algo_map.get(self._verify_algo_combo.currentText(), "sha256"))

        cfg.set("operations", "copy_buffer_size", self._buffer_spin.value())

        cfg.save()
        self.mark_clean()

    def reset_defaults(self) -> None:
        from atbcmder.core.config import _DEFAULTS
        defaults = _DEFAULTS.get("operations", {})
        self._apply_values(lambda key, fallback: defaults.get(key, fallback))
        self.mark_dirty()
