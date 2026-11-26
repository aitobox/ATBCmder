"""Directory hotlist/bookmarks options page."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QComboBox, QLineEdit,
                                QVBoxLayout, QGroupBox, QLabel, QHBoxLayout,
                                QListWidget, QListWidgetItem, QPushButton, QAbstractItemView, QFileDialog)
from PySide6.QtCore import Qt

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import tr
from atbcmder.core.hotlist_config import HotlistConfig

class DirectoryHotlistPage(BaseOptionsPage):
    page_title = "Directory Hotlist"
    page_category = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._cfg = HotlistConfig()
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Editor Group
        self.editor_group = QGroupBox()
        editor_layout = QVBoxLayout(self.editor_group)

        # List and Buttons
        list_btn_layout = QHBoxLayout()
        self.list_widget = QListWidget()
        self.list_widget.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list_widget.model().rowsMoved.connect(lambda *args: self.mark_dirty())
        self.list_widget.currentRowChanged.connect(self._on_row_changed)
        list_btn_layout.addWidget(self.list_widget)

        btn_layout = QVBoxLayout()
        self.btn_add = QPushButton()
        self.btn_add.clicked.connect(self._on_add)
        self.btn_delete = QPushButton()
        self.btn_delete.clicked.connect(self._on_delete)
        self.btn_up = QPushButton()
        self.btn_up.clicked.connect(self._on_move_up)
        self.btn_down = QPushButton()
        self.btn_down.clicked.connect(self._on_move_down)
        
        btn_layout.addWidget(self.btn_add)
        btn_layout.addWidget(self.btn_delete)
        btn_layout.addWidget(self.btn_up)
        btn_layout.addWidget(self.btn_down)
        btn_layout.addStretch()
        list_btn_layout.addLayout(btn_layout)
        editor_layout.addLayout(list_btn_layout)

        # Edit Fields
        form_layout = QFormLayout()
        self.edit_name = QLineEdit()
        self.edit_name.textChanged.connect(self._on_name_changed)
        self.edit_path = QLineEdit()
        self.edit_path.textChanged.connect(self._on_path_changed)
        
        path_layout = QHBoxLayout()
        path_layout.addWidget(self.edit_path)
        from atbcmder.ui.icons import get_symbol_icon
        self.btn_browse = QPushButton()
        self.btn_browse.setIcon(get_symbol_icon("folder", size=16))
        self.btn_browse.setToolTip(tr("Browse..."))
        self.btn_browse.setAccessibleName(tr("Browse..."))
        self.btn_browse.setFixedWidth(32)
        self.btn_browse.setStyleSheet("padding: 2px 4px;")
        self.btn_browse.clicked.connect(self._on_browse)
        path_layout.addWidget(self.btn_browse)

        self.lbl_name = QLabel()
        self.lbl_path = QLabel()
        form_layout.addRow(self.lbl_name, self.edit_name)
        form_layout.addRow(self.lbl_path, path_layout)
        editor_layout.addLayout(form_layout)
        
        layout.addWidget(self.editor_group, 1)

        # Options Group
        self._group = QGroupBox()
        form = QFormLayout(self._group)

        self._add_target_check = QCheckBox()
        self._add_target_check.toggled.connect(self.mark_dirty)
        form.addRow(self._add_target_check)

        self._full_expand_check = QCheckBox()
        self._full_expand_check.toggled.connect(self.mark_dirty)
        form.addRow(self._full_expand_check)

        self._show_path_check = QCheckBox()
        self._show_path_check.toggled.connect(self.mark_dirty)
        form.addRow(self._show_path_check)

        self._show_valid_check = QCheckBox()
        self._show_valid_check.toggled.connect(self.mark_dirty)
        form.addRow(self._show_valid_check)

        self._insert_combo = QComboBox()
        self._insert_combo.addItem(tr("Smart"), "smart")
        self._insert_combo.addItem(tr("Top"), "top")
        self._insert_combo.addItem(tr("Bottom"), "bottom")
        self._insert_combo.currentIndexChanged.connect(self.mark_dirty)
        self.lbl_insert = QLabel()
        form.addRow(self.lbl_insert, self._insert_combo)

        self._filename_combo = QComboBox()
        self._filename_combo.addItem(tr("Absolute"), "absolute")
        self._filename_combo.addItem(tr("Relative"), "relative")
        self._filename_combo.currentIndexChanged.connect(self.mark_dirty)
        self.lbl_filename = QLabel()
        form.addRow(self.lbl_filename, self._filename_combo)

        self._relative_edit = QLineEdit()
        self._relative_edit.textChanged.connect(self.mark_dirty)
        self.lbl_relative = QLabel()
        form.addRow(self.lbl_relative, self._relative_edit)

        layout.addWidget(self._group)

        # None of the "Other options" are wired into the hotlist popup yet;
        # keep them disabled and temporarily hidden while preserving config round-trip.
        self._group.setEnabled(False)
        self._group.hide()
        
        self._enable_editing(False)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.editor_group.setTitle(
            tr("Directory Hotlist (reorder by drag & drop)").replace("&&", "&").replace("&", "&&")
        )
        self.btn_add.setText(tr("Add..."))
        self.btn_delete.setText(tr("Delete..."))
        self.btn_up.setText(tr("Move Up"))
        self.btn_down.setText(tr("Move Down"))
        self.lbl_name.setText(tr("Name:"))
        self.lbl_path.setText(tr("Path:"))
        self.btn_browse.setToolTip(tr("Browse..."))
        self.btn_browse.setAccessibleName(tr("Browse..."))
        self._group.setTitle(tr("Other options"))
        self._add_target_check.setText(tr("Add target panel to hotlist entries"))
        self._full_expand_check.setText(tr("Fully expand hotlist tree on open"))
        self._show_path_check.setText(tr("Show path in hotlist popup"))
        self._show_valid_check.setText(tr("Show only valid environment variables"))
        self.lbl_insert.setText(tr("Where to add new entries:"))
        self.lbl_filename.setText(tr("Filename style:"))
        self.lbl_relative.setText(tr("Path relative to:"))
        self._group.setToolTip(tr("These options are not supported yet and have no effect."))

        self._insert_combo.setItemText(0, tr("Smart"))
        self._insert_combo.setItemText(1, tr("Top"))
        self._insert_combo.setItemText(2, tr("Bottom"))

        self._filename_combo.setItemText(0, tr("Absolute"))
        self._filename_combo.setItemText(1, tr("Relative"))

    def _enable_editing(self, enable: bool) -> None:
        self.edit_name.setEnabled(enable)
        self.edit_path.setEnabled(enable)
        self.btn_browse.setEnabled(enable)
        self.btn_delete.setEnabled(enable)
        self.btn_up.setEnabled(enable)
        self.btn_down.setEnabled(enable)

    def _on_row_changed(self, row: int) -> None:
        if row < 0:
            self._enable_editing(False)
            self.edit_name.clear()
            self.edit_path.clear()
            return
            
        self._enable_editing(True)
        item = self.list_widget.item(row)
        self.edit_name.blockSignals(True)
        self.edit_path.blockSignals(True)
        self.edit_name.setText(item.data(Qt.ItemDataRole.UserRole + 1) or "")
        self.edit_path.setText(item.data(Qt.ItemDataRole.UserRole) or "")
        self.edit_name.blockSignals(False)
        self.edit_path.blockSignals(False)

    def _on_name_changed(self, text: str) -> None:
        item = self.list_widget.currentItem()
        if item:
            item.setData(Qt.ItemDataRole.UserRole + 1, text)
            item.setText(text)
            self.mark_dirty()

    def _on_path_changed(self, text: str) -> None:
        item = self.list_widget.currentItem()
        if item:
            item.setData(Qt.ItemDataRole.UserRole, text)
            self.mark_dirty()

    def _on_add(self) -> None:
        item = QListWidgetItem(tr("New Bookmark"))
        item.setData(Qt.ItemDataRole.UserRole, "")
        item.setData(Qt.ItemDataRole.UserRole + 1, tr("New Bookmark"))
        self.list_widget.addItem(item)
        self.list_widget.setCurrentItem(item)
        self.edit_name.setFocus()
        self.edit_name.selectAll()
        self.mark_dirty()

    def _on_delete(self) -> None:
        row = self.list_widget.currentRow()
        if row >= 0:
            self.list_widget.takeItem(row)
            self.mark_dirty()

    def _on_move_up(self) -> None:
        row = self.list_widget.currentRow()
        if row > 0:
            item = self.list_widget.takeItem(row)
            self.list_widget.insertItem(row - 1, item)
            self.list_widget.setCurrentItem(item)
            self.mark_dirty()

    def _on_move_down(self) -> None:
        row = self.list_widget.currentRow()
        if row >= 0 and row < self.list_widget.count() - 1:
            item = self.list_widget.takeItem(row)
            self.list_widget.insertItem(row + 1, item)
            self.list_widget.setCurrentItem(item)
            self.mark_dirty()

    def _on_browse(self) -> None:
        dir_path = QFileDialog.getExistingDirectory(self, tr("Select Directory"))
        if dir_path:
            self.edit_path.setText(dir_path)

    def load_settings(self) -> None:
        cfg = self._cfg
        self.list_widget.clear()
        items = cfg.get("hotlist", "items", default=[])
        for data in items:
            name = data.get("name", "")
            path = data.get("path", "")
            item = QListWidgetItem(name or path)
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setData(Qt.ItemDataRole.UserRole + 1, name)
            self.list_widget.addItem(item)

        self._add_target_check.setChecked(cfg.get("hotlist", "add_target", default=False))
        self._full_expand_check.setChecked(cfg.get("hotlist", "full_expand", default=False))
        self._show_path_check.setChecked(cfg.get("hotlist", "show_path_in_popup", default=False))
        self._show_valid_check.setChecked(cfg.get("hotlist", "show_only_valid_env", default=True))
        insert_pos = cfg.get("hotlist", "insert_position", default="smart")
        idx = self._insert_combo.findData(insert_pos)
        self._insert_combo.setCurrentIndex(idx if idx >= 0 else 0)

        filename_style = cfg.get("hotlist", "filename_style", default="absolute")
        idx = self._filename_combo.findData(filename_style)
        self._filename_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self._relative_edit.setText(cfg.get("hotlist", "path_relative_to", default="%COMMANDER_PATH%"))
        self.mark_clean()

    def save_settings(self) -> None:
        cfg = self._cfg
        items = []
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            path = item.data(Qt.ItemDataRole.UserRole)
            if not path or not str(path).strip():
                continue
            items.append({
                "name": item.data(Qt.ItemDataRole.UserRole + 1),
                "path": str(path).strip()
            })
        cfg.set("hotlist", "items", items)
        
        cfg.set("hotlist", "add_target", self._add_target_check.isChecked())
        cfg.set("hotlist", "full_expand", self._full_expand_check.isChecked())
        cfg.set("hotlist", "show_path_in_popup", self._show_path_check.isChecked())
        cfg.set("hotlist", "show_only_valid_env", self._show_valid_check.isChecked())
        cfg.set("hotlist", "insert_position", self._insert_combo.currentData() or "smart")
        cfg.set("hotlist", "filename_style", self._filename_combo.currentData() or "absolute")
        cfg.set("hotlist", "path_relative_to", self._relative_edit.text())
        cfg.save()
        self.mark_clean()