"""File view advanced options page — columns, sorting, case sensitivity, date format."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFormLayout, QCheckBox, QComboBox, QLineEdit,
                                QVBoxLayout, QGroupBox, QLabel, QDoubleSpinBox,
                                QAbstractItemView, QHBoxLayout, QListWidget,
                                QListWidgetItem, QPushButton)

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import tr
from atbcmder.core.panel_columns import (
    DEFAULT_ORDER, DEFAULT_VISIBLE, ORDER_KEY, VISIBLE_KEY,
    load_column_config, normalize_order, normalize_visible,
)

# Header captions of the configurable columns; the same msgids as the
# file panel header (core/fs_entry.COLUMNS) so both read identically.
_COLUMN_CAPTIONS = {
    "ext": "Ext",
    "size": "Size",
    "modified": "Modified",
    "permissions": "Permissions",
    "owner": "Owner",
}
_DRAG_HANDLE = "\u283f"  # ⠿


class FileViewPage(BaseOptionsPage):
    """File view configuration options page."""

    page_title = "File Views"
    page_category = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Columns group (issue #237): drag to reorder, check to show.
        self._columns_group = QGroupBox()
        columns_layout = QVBoxLayout(self._columns_group)
        self._columns_hint = QLabel()
        self._columns_hint.setWordWrap(True)
        columns_layout.addWidget(self._columns_hint)
        self._columns_list = QListWidget()
        self._columns_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self._columns_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self._columns_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._columns_list.itemChanged.connect(self.mark_dirty)
        self._columns_list.model().rowsMoved.connect(self.mark_dirty)
        columns_layout.addWidget(self._columns_list)
        reset_row = QHBoxLayout()
        reset_row.addStretch()
        self._columns_reset_btn = QPushButton()
        self._columns_reset_btn.clicked.connect(self._reset_columns)
        reset_row.addWidget(self._columns_reset_btn)
        columns_layout.addLayout(reset_row)
        layout.addWidget(self._columns_group)

        # Sorting group
        self._sort_group = QGroupBox()
        sort_form = QFormLayout(self._sort_group)

        self._case_check = QCheckBox()
        self._case_check.toggled.connect(self.mark_dirty)
        sort_form.addRow(self._case_check)

        self._natural_check = QCheckBox()
        self._natural_check.toggled.connect(self.mark_dirty)
        sort_form.addRow(self._natural_check)

        self._special_check = QCheckBox()
        self._special_check.toggled.connect(self.mark_dirty)
        sort_form.addRow(self._special_check)

        # Combobox items are config keys — left unwrapped (English).
        self._folder_combo = QComboBox()
        for k in ["folders_first", "files_first", "mixed"]: self._folder_combo.addItem("", k)
        self._folder_combo.currentTextChanged.connect(self.mark_dirty)
        self._folder_label = QLabel()
        sort_form.addRow(self._folder_label, self._folder_combo)

        self._new_combo = QComboBox()
        for k in ["sorted", "top", "bottom"]: self._new_combo.addItem("", k)
        self._new_combo.currentTextChanged.connect(self.mark_dirty)
        self._new_label = QLabel()
        sort_form.addRow(self._new_label, self._new_combo)

        self._updated_combo = QComboBox()
        for k in ["no_change", "top", "bottom"]: self._updated_combo.addItem("", k)
        self._updated_combo.currentTextChanged.connect(self.mark_dirty)
        self._updated_label = QLabel()
        sort_form.addRow(self._updated_label, self._updated_combo)

        layout.addWidget(self._sort_group)

        # Column widths group
        self._colwidth_group = QGroupBox()
        col_form = QFormLayout(self._colwidth_group)

        self._autofit_mode_combo = QComboBox()
        for k in ["fixed", "average", "max"]: self._autofit_mode_combo.addItem("", k)
        self._autofit_mode_combo.currentTextChanged.connect(self.mark_dirty)
        self._autofit_mode_label = QLabel()
        col_form.addRow(self._autofit_mode_label, self._autofit_mode_combo)

        self._padding_spin = QDoubleSpinBox()
        self._padding_spin.setRange(1.0, 5.0)
        self._padding_spin.setSingleStep(0.05)
        self._padding_spin.setDecimals(2)
        self._padding_spin.setSuffix("x")
        self._padding_spin.valueChanged.connect(self.mark_dirty)
        self._padding_label = QLabel()
        col_form.addRow(self._padding_label, self._padding_spin)

        self._colwidth_hint = QLabel()
        self._colwidth_hint.setWordWrap(True)
        col_form.addRow(self._colwidth_hint)

        layout.addWidget(self._colwidth_group)

        # Date/Time format group
        self._dt_group = QGroupBox()
        dt_form = QFormLayout(self._dt_group)

        self._datetime_edit = QLineEdit()
        self._datetime_edit.textChanged.connect(self.mark_dirty)
        self._datetime_label = QLabel()
        dt_form.addRow(self._datetime_label, self._datetime_edit)

        self._sync_dt_edit = QLineEdit()
        self._sync_dt_edit.textChanged.connect(self.mark_dirty)
        self._sync_dt_label = QLabel()
        dt_form.addRow(self._sync_dt_label, self._sync_dt_edit)

        self._hint = QLabel()
        self._hint.setWordWrap(True)
        dt_form.addRow(self._hint)

        layout.addWidget(self._dt_group)

        # Color tags group (macOS only)
        self._color_tag_group = QGroupBox()
        color_tag_form = QFormLayout(self._color_tag_group)

        self._color_tag_check = QCheckBox()
        self._color_tag_check.toggled.connect(self.mark_dirty)
        self._color_tag_check.toggled.connect(self._on_color_tag_toggled)
        color_tag_form.addRow(self._color_tag_check)

        self._color_tag_interval_label = QLabel()
        self._color_tag_interval_spin = QDoubleSpinBox()
        self._color_tag_interval_spin.setRange(0, 300)
        self._color_tag_interval_spin.setSingleStep(1.0)
        self._color_tag_interval_spin.setDecimals(1)
        self._color_tag_interval_spin.setSuffix(" s")
        self._color_tag_interval_spin.setSpecialValueText(tr("Disabled"))
        self._color_tag_interval_spin.valueChanged.connect(self.mark_dirty)
        color_tag_form.addRow(self._color_tag_interval_label, self._color_tag_interval_spin)

        # Finder color tags exist only on macOS
        from atbcmder.platform.capabilities import feature_available
        if not feature_available("finder_color_tags"):
            self._color_tag_group.setVisible(False)

        layout.addWidget(self._color_tag_group)

        # Trackpad navigation group (issue #185)
        self._nav_group = QGroupBox()
        nav_form = QFormLayout(self._nav_group)
        self._trackpad_swipe_check = QCheckBox()
        self._trackpad_swipe_check.toggled.connect(self.mark_dirty)
        nav_form.addRow(self._trackpad_swipe_check)
        self._trackpad_swipe_hint = QLabel()
        self._trackpad_swipe_hint.setWordWrap(True)
        nav_form.addRow(self._trackpad_swipe_hint)
        self._open_focused_check = QCheckBox()
        self._open_focused_check.toggled.connect(self.mark_dirty)
        nav_form.addRow(self._open_focused_check)
        self._open_focused_hint = QLabel()
        self._open_focused_hint.setWordWrap(True)
        nav_form.addRow(self._open_focused_hint)
        layout.addWidget(self._nav_group)

        layout.addStretch()

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._columns_group.setTitle(tr("Columns"))
        self._columns_hint.setText(tr(
            "Drag columns to change their order; uncheck a column to hide it. "
            "The Name column always comes first."
        ))
        self._columns_reset_btn.setText(tr("Reset to Defaults"))
        self._retranslate_column_items()
        self._sort_group.setTitle(tr("Sorting"))
        self._case_check.setText(tr("Case sensitive sorting"))
        self._natural_check.setText(tr("Natural (numeric) sorting"))
        self._special_check.setText(tr("Special sorting"))
        self._folder_label.setText(tr("Folder sort mode:"))
        self._new_label.setText(tr("New files position:"))
        self._updated_label.setText(tr("Updated files position:"))
        self._folder_combo.setItemText(0, tr("Folders first"))
        self._folder_combo.setItemText(1, tr("Files first"))
        self._folder_combo.setItemText(2, tr("Mixed"))
        self._new_combo.setItemText(0, tr("Sorted"))
        self._new_combo.setItemText(1, tr("Top"))
        self._new_combo.setItemText(2, tr("Bottom"))
        self._updated_combo.setItemText(0, tr("No change"))
        self._updated_combo.setItemText(1, tr("Top"))
        self._updated_combo.setItemText(2, tr("Bottom"))
        self._autofit_mode_combo.setItemText(0, tr("Fixed"))
        self._autofit_mode_combo.setItemText(1, tr("Average mode"))
        self._autofit_mode_combo.setItemText(2, tr("Maximum width"))


        self._dt_group.setTitle(tr("Date/Time Format"))
        self._datetime_label.setText(tr("Long datetime format:"))
        self._sync_dt_label.setText(tr("Sync dirs format:"))
        self._hint.setText(tr("Format uses Python strftime patterns: %Y=year, %m=month, %d=day, %H=hour, %M=minute, %S=second"))

        self._colwidth_group.setTitle(tr("Column Widths"))
        self._autofit_mode_label.setText(tr("Column auto-fit mode:"))
        self._padding_label.setText(tr("Average mode padding factor:"))
        self._colwidth_hint.setText(tr(
            "When unchecked, column widths are fixed. Drag column borders in the "
            "file panel to set fixed widths; they are saved automatically."
        ))

        self._color_tag_group.setTitle(tr("Color Tags (macOS)"))
        self._color_tag_check.setText(tr("Show macOS Finder color tags in file panel"))
        self._color_tag_interval_label.setText(tr("Live-sync interval:"))
        self._color_tag_interval_spin.setSpecialValueText(tr("Disabled"))

        self._nav_group.setTitle(tr("Navigation"))
        self._trackpad_swipe_check.setText(tr("Swipe left/right with two fingers to go back/forward in folder history"))
        self._trackpad_swipe_hint.setText(tr(
            "Equivalent to Option+Left / Option+Right. Vertical scrolling is not affected."
        ))
        self._open_focused_check.setText(tr("Open the focused folder or archive in the opposite panel"))
        keys = "Cmd+Left / Cmd+Right" if sys.platform == "darwin" else "Ctrl+Left / Ctrl+Right"
        self._open_focused_hint.setText(tr(
            "{keys} opens the folder or archive under the cursor in the other panel "
            "(\"..\" opens the parent folder). When off, the other panel just "
            "switches to the current folder."
        ).format(keys=keys))

    # ------------------------------------------------------------------
    # Columns list
    # ------------------------------------------------------------------

    def _populate_columns(self, order: list[str], visible: dict[str, bool]) -> None:
        """Rebuild the columns list from a normalized order and visibility map."""
        self._columns_list.blockSignals(True)
        try:
            self._columns_list.clear()
            for key in order:
                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, key)
                item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled
                )
                item.setCheckState(
                    Qt.CheckState.Checked if visible.get(key, True) else Qt.CheckState.Unchecked
                )
                self._columns_list.addItem(item)
            self._retranslate_column_items()
        finally:
            self._columns_list.blockSignals(False)
        # Fit the list to its rows so the group does not leave dead space.
        rows_h = sum(self._columns_list.sizeHintForRow(r) for r in range(self._columns_list.count()))
        self._columns_list.setFixedHeight(rows_h + 2 * self._columns_list.frameWidth() + 4)

    def _retranslate_column_items(self) -> None:
        self._columns_list.blockSignals(True)
        try:
            for row in range(self._columns_list.count()):
                item = self._columns_list.item(row)
                key = item.data(Qt.ItemDataRole.UserRole)
                item.setText(f"{_DRAG_HANDLE}  {tr(_COLUMN_CAPTIONS[key])}")  # i18n: dynamic
                item.setToolTip(tr("Drag to reorder"))
        finally:
            self._columns_list.blockSignals(False)

    def _columns_state(self) -> tuple[list[str], dict[str, bool]]:
        """Return the (order, visibility) currently shown in the list."""
        keys: list[str] = []
        visible: dict[str, bool] = {}
        for row in range(self._columns_list.count()):
            item = self._columns_list.item(row)
            key = item.data(Qt.ItemDataRole.UserRole)
            keys.append(key)
            visible[key] = item.checkState() == Qt.CheckState.Checked
        return normalize_order(keys), normalize_visible(visible)

    def _reset_columns(self) -> None:
        self._populate_columns(list(DEFAULT_ORDER), dict(DEFAULT_VISIBLE))
        self.mark_dirty()

    def _on_color_tag_toggled(self, checked: bool) -> None:
        """Enable/disable the sync interval spinbox based on the feature toggle."""
        self._color_tag_interval_label.setEnabled(checked)
        self._color_tag_interval_spin.setEnabled(checked)

    def _combo_idx(self, combo: QComboBox, value: str) -> int:
        idx = combo.findData(value)
        return idx if idx >= 0 else 0

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._populate_columns(*load_column_config(cfg))
        self._case_check.setChecked(cfg.get("view", "sort_case_sensitive", default=False))
        self._natural_check.setChecked(cfg.get("view", "sort_natural", default=False))
        self._special_check.setChecked(cfg.get("view", "sort_special", default=False))

        folder_mode = cfg.get("view", "sort_folder_mode", default="folders_first")
        idx = self._folder_combo.findData(folder_mode)
        self._folder_combo.setCurrentIndex(idx if idx >= 0 else 0)

        new_pos = cfg.get("view", "new_files_position", default="sorted")
        idx = self._new_combo.findData(new_pos)
        self._new_combo.setCurrentIndex(idx if idx >= 0 else 0)

        upd_pos = cfg.get("view", "updated_files_position", default="no_change")
        idx = self._updated_combo.findData(upd_pos)
        self._updated_combo.setCurrentIndex(idx if idx >= 0 else 0)

        self._datetime_edit.setText(cfg.get("view", "datetime_format_long", default="%Y-%m-%d %H:%M:%S"))
        self._sync_dt_edit.setText(cfg.get("view", "datetime_format_sync", default="%Y.%m.%d %H:%M:%S"))
        mode = cfg.get("view", "auto_fit_mode", default="average")
        idx = self._autofit_mode_combo.findData(mode)
        self._autofit_mode_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._padding_spin.setValue(float(cfg.get("view", "auto_fit_padding", default=1.0)))

        # Color tags (macOS only) — default OFF
        color_tag_enabled = bool(cfg.get("view", "show_color_tags", default=False))
        self._color_tag_check.setChecked(color_tag_enabled)
        interval_s = float(cfg.get("view", "color_tag_sync_interval_ms", default=30000)) / 1000.0
        self._color_tag_interval_spin.setValue(interval_s)
        self._on_color_tag_toggled(color_tag_enabled)
        self._trackpad_swipe_check.setChecked(
            bool(cfg.get("view", "trackpad_swipe_navigation", default=False))
        )
        self._open_focused_check.setChecked(
            bool(cfg.get("view", "open_focused_in_opposite_panel", default=False))
        )
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        order, visible = self._columns_state()
        cfg.set("view", ORDER_KEY, order)
        cfg.set("view", VISIBLE_KEY, visible)
        cfg.set("view", "sort_case_sensitive", self._case_check.isChecked())
        cfg.set("view", "sort_natural", self._natural_check.isChecked())
        cfg.set("view", "sort_special", self._special_check.isChecked())
        cfg.set("view", "sort_folder_mode", self._folder_combo.currentData())
        cfg.set("view", "new_files_position", self._new_combo.currentData())
        cfg.set("view", "updated_files_position", self._updated_combo.currentData())
        cfg.set("view", "datetime_format_long", self._datetime_edit.text())
        # Also keep the legacy date_format in sync so older code paths stay consistent.
        cfg.set("view", "date_format", self._datetime_edit.text())
        cfg.set("view", "datetime_format_sync", self._sync_dt_edit.text())
        cfg.set("view", "auto_fit_mode", self._autofit_mode_combo.currentData())
        cfg.set("view", "auto_fit_padding", float(self._padding_spin.value()))
        # Color tags
        cfg.set("view", "show_color_tags", self._color_tag_check.isChecked())
        cfg.set("view", "trackpad_swipe_navigation", self._trackpad_swipe_check.isChecked())
        cfg.set("view", "open_focused_in_opposite_panel", self._open_focused_check.isChecked())
        interval_ms = int(self._color_tag_interval_spin.value() * 1000)
        cfg.set("view", "color_tag_sync_interval_ms", interval_ms)
        cfg.save()
        self.mark_clean()