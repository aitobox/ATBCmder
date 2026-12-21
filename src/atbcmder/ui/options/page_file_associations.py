from __future__ import annotations

import os
import shlex
import sys
from collections import OrderedDict
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QCheckBox,
    QHeaderView
)

from atbcmder.core.i18n import ptr, tr
from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.file_associations import (
    AssociationManager, FileAction, FileAssociation, _escape_in_double_quotes,
)
from atbcmder.core.theme_metrics import space
from ..main_window_support import _safe_delete_later


def _parse_external_command(command: str | None) -> tuple[str, str]:
    """Parse an external association command into ``(app_path, params)``."""
    raw = (command or "").strip()
    if not raw:
        return "", "%f"
    try:
        tokens = shlex.split(raw, posix=(sys.platform != "win32"))
    except ValueError:
        tokens = raw.split()
    if not tokens:
        return "", "%f"

    if sys.platform == "darwin" and len(tokens) >= 3 and tokens[0] == "open" and tokens[1] == "-a":
        path = tokens[2]
        rest = tokens[3:]
    else:
        path = tokens[0]
        rest = tokens[1:]

    if len(path) >= 2 and path[0] == path[-1] and path[0] in ('"', "'"):
        path = path[1:-1]

    if rest:
        params = " ".join(rest) if sys.platform == "win32" else shlex.join(rest)
    else:
        params = ""
    return path, params


class AssociationEditDialog(QDialog):
    """Dialog to create or edit a file association entry."""

    def __init__(self, parent: QWidget | None = None, is_new: bool = False) -> None:
        super().__init__(parent)
        self._is_new = is_new
        self._build_ui()
        self.retranslate_ui()
        self.resize(520, 260)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(space("lg"))
        form_layout = QFormLayout()

        # Pattern
        self.lbl_pattern = QLabel()
        self.pattern_edit = QLineEdit()
        form_layout.addRow(self.lbl_pattern, self.pattern_edit)

        # Mode
        self.lbl_mode = QLabel()
        self.mode_combo = QComboBox()
        form_layout.addRow(self.lbl_mode, self.mode_combo)

        # Internal command checkbox
        self.internal_check = QCheckBox()
        form_layout.addRow("", self.internal_check)

        # External container
        self.external_widget = QWidget()
        ext_layout = QFormLayout(self.external_widget)
        ext_layout.setContentsMargins(0, 0, 0, 0)

        self.lbl_app = QLabel()
        self.app_label = QLineEdit()
        self.app_label.setReadOnly(True)
        ext_layout.addRow(self.lbl_app, self.app_label)

        path_layout = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.browse_btn = QPushButton()
        path_layout.addWidget(self.path_edit)
        path_layout.addWidget(self.browse_btn)

        self.lbl_path = QLabel()
        ext_layout.addRow(self.lbl_path, path_layout)

        self.lbl_params = QLabel()
        self.params_edit = QLineEdit("%f")
        ext_layout.addRow(self.lbl_params, self.params_edit)

        form_layout.addRow(self.external_widget)

        # Internal container
        self.internal_widget = QWidget()
        int_layout = QFormLayout(self.internal_widget)
        int_layout.setContentsMargins(0, 0, 0, 0)

        self.lbl_command = QLabel()
        self.command_edit = QLineEdit()
        self.command_edit.setPlaceholderText("cm_View")
        int_layout.addRow(self.lbl_command, self.command_edit)

        form_layout.addRow(self.internal_widget)
        layout.addLayout(form_layout)

        # Buttons
        self.button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        layout.addWidget(self.button_box)

        # Signals
        self.internal_check.toggled.connect(self._toggle_internal)
        self.browse_btn.clicked.connect(self._browse)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)

        self.path_edit.textChanged.connect(self._update_app_label)
        self._toggle_internal(False)

    def retranslate_ui(self) -> None:
        if self._is_new:
            self.setWindowTitle(tr("Add File Association"))
        else:
            self.setWindowTitle(tr("Edit File Association"))

        self.lbl_pattern.setText(tr("Pattern:"))
        self.pattern_edit.setPlaceholderText(tr("e.g. *.ext"))

        self.lbl_mode.setText(tr("Mode:"))
        cur_data = self.mode_combo.currentData() or "View"
        self.mode_combo.clear()
        self.mode_combo.addItem(ptr("action", "View"), "View")
        self.mode_combo.addItem(tr("Edit"), "Edit")
        self.mode_combo.addItem(tr("Both"), "Both")
        idx = self.mode_combo.findData(cur_data)
        if idx >= 0:
            self.mode_combo.setCurrentIndex(idx)

        self.internal_check.setText(tr("Use internal command"))

        self.lbl_app.setText(tr("Application:"))
        self.lbl_path.setText(tr("Path:"))
        self.browse_btn.setText(tr("Browse…"))
        self.lbl_params.setText(tr("Parameters:"))

        self.lbl_command.setText(tr("Command:"))

        ok_btn = self.button_box.button(QDialogButtonBox.Ok)
        if ok_btn:
            ok_btn.setText(tr("OK"))
        cancel_btn = self.button_box.button(QDialogButtonBox.Cancel)
        if cancel_btn:
            cancel_btn.setText(tr("Cancel"))

    def _toggle_internal(self, checked: bool) -> None:
        self.external_widget.setVisible(not checked)
        self.internal_widget.setVisible(checked)

    def _browse(self) -> None:
        if sys.platform == "darwin":
            path, _ = QFileDialog.getOpenFileName(
                self, tr("Select Application"), "/Applications", tr("Applications (*.app);;All Files (*)")
            )
        elif sys.platform == "win32":
            path, _ = QFileDialog.getOpenFileName(
                self, tr("Select Application"), "C:\\Program Files", tr("Executables (*.exe);;All Files (*)")
            )
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, tr("Select Application"), "/usr/bin", tr("All Files (*)")
            )
        if path:
            self.path_edit.setText(path)
            self._update_app_label()

    def _update_app_label(self) -> None:
        path = self.path_edit.text()
        if not path:
            self.app_label.setText("")
            return

        basename = os.path.basename(path)
        name, _ = os.path.splitext(basename)
        self.app_label.setText(name)

    def accept(self) -> None:
        if not self.pattern_edit.text().strip():
            QMessageBox.warning(
                self,
                tr("Validation"),
                tr("Enter wildcard pattern (e.g. *.txt):").rstrip(":："),
            )
            self.pattern_edit.setFocus()
            return
        if self.internal_check.isChecked():
            if not self.command_edit.text().strip():
                QMessageBox.warning(
                    self,
                    tr("Validation"),
                    tr("Enter shell command here..."),
                )
                self.command_edit.setFocus()
                return
        else:
            if not self.path_edit.text().strip():
                QMessageBox.warning(
                    self,
                    tr("Validation"),
                    tr("Invalid Path"),
                )
                self.path_edit.setFocus()
                return
        super().accept()

    def get_data(self) -> dict[str, Any]:
        mode = self.mode_combo.currentData() or "View"
        return {
            "pattern": self.pattern_edit.text().strip(),
            "mode": mode,
            "is_internal": self.internal_check.isChecked(),
            "path": self.path_edit.text().strip(),
            "params": self.params_edit.text().strip(),
            "command": self.command_edit.text().strip(),
            "app_name": self.app_label.text().strip(),
        }

    def set_data(self, data: dict[str, Any]) -> None:
        self.pattern_edit.setText(data.get("pattern", ""))

        mode = data.get("mode", "View")
        idx = self.mode_combo.findData(mode)
        if idx >= 0:
            self.mode_combo.setCurrentIndex(idx)
        else:
            # Try case-insensitive matching
            for i in range(self.mode_combo.count()):
                if self.mode_combo.itemData(i).lower() == mode.lower():
                    self.mode_combo.setCurrentIndex(i)
                    break

        is_internal = data.get("is_internal", False)
        self.internal_check.setChecked(is_internal)

        if is_internal:
            self.command_edit.setText(data.get("command", ""))
        else:
            self.path_edit.setText(data.get("path", ""))
            self.params_edit.setText(data.get("params", "%f"))
            self.app_label.setText(data.get("app_name", ""))

        self._toggle_internal(is_internal)


class FileAssociationsPage(BaseOptionsPage):
    """Options page for managing file-type-to-application associations."""

    page_title = "File Associations"
    page_category = "Tools"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._mgr = AssociationManager()
        self._build_ui()
        self.retranslate_ui()
        self.load_settings()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self.is_dirty():
            self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Table
        self.table = QTableWidget(0, 4)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setColumnWidth(0, 100)
        self.table.setColumnWidth(1, 80)
        self.table.setColumnWidth(2, 160)
        layout.addWidget(self.table)

        # Buttons
        btn_layout = QHBoxLayout()
        self.btn_add = QPushButton()
        self.btn_edit = QPushButton()
        self.btn_delete = QPushButton()
        self.btn_reset = QPushButton()

        btn_layout.addWidget(self.btn_add)
        btn_layout.addWidget(self.btn_edit)
        btn_layout.addWidget(self.btn_delete)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_reset)
        layout.addLayout(btn_layout)

        # Help text
        self.help_label = QLabel()
        self.help_label.setWordWrap(True)
        layout.addWidget(self.help_label)

        # Connections
        self.btn_add.clicked.connect(self._on_add)
        self.btn_edit.clicked.connect(self._on_edit)
        self.btn_delete.clicked.connect(self._on_delete)
        self.btn_reset.clicked.connect(self._on_reset)
        self.table.itemDoubleClicked.connect(self._on_edit)
        self.table.itemSelectionChanged.connect(self._update_buttons)

    @staticmethod
    def _translate_mode(mode: str) -> str:
        m = (mode or "").strip().lower()
        if m == "view":
            return ptr("action", "View")
        elif m == "edit":
            return tr("Edit")
        elif m == "both":
            return tr("Both")
        return tr(mode)  # i18n: dynamic

    def retranslate_ui(self) -> None:
        self.table.setHorizontalHeaderLabels([
            tr("Pattern"), tr("Mode"), tr("Application"), tr("Command")
        ])
        self.btn_add.setText(tr("Add…"))
        self.btn_edit.setText(tr("Edit…"))
        self.btn_delete.setText(tr("Delete"))
        self.btn_reset.setText(tr("Reset Defaults"))
        self.help_label.setText(
            tr("%f = full path, %d = directory, %n = name without ext, %e = extension")
        )

        # Update existing rows
        for row in range(self.table.rowCount()):
            item_mode = self.table.item(row, 1)
            if item_mode:
                raw_mode = item_mode.data(Qt.UserRole) or ""
                item_mode.setText(self._translate_mode(raw_mode))

            item_app = self.table.item(row, 2)
            item_cmd = self.table.item(row, 3)
            if item_app and item_cmd:
                is_internal = item_cmd.data(Qt.UserRole + 1)
                if is_internal:
                    item_app.setText(tr("(internal)"))

        self._update_buttons()

    def load_settings(self) -> None:
        self._mgr.load()
        self._populate_table()
        self.mark_clean()

    def save_settings(self) -> None:
        if not self.is_dirty():
            return

        # Reconstruct associations from table rows, grouping by pattern
        pattern_to_actions: dict[str, list[FileAction]] = OrderedDict()

        for row in range(self.table.rowCount()):
            pattern = self.table.item(row, 0).text()
            mode_raw = self.table.item(row, 1).data(Qt.UserRole)  # English "View"/"Edit"/"Both"
            app_item = self.table.item(row, 2)
            cmd_item = self.table.item(row, 3)

            command = cmd_item.data(Qt.UserRole)
            is_internal = cmd_item.data(Qt.UserRole + 1)
            app_display = app_item.text()

            mode = (mode_raw or "both").lower()

            if is_internal:
                label = mode_raw or "Open"
            else:
                label = f"[external] {mode_raw} with {app_display}"

            action = FileAction(
                label=label,
                command=command,
                is_internal=is_internal,
                mode=mode,
            )

            if pattern not in pattern_to_actions:
                pattern_to_actions[pattern] = []
            pattern_to_actions[pattern].append(action)

        new_associations = [
            FileAssociation(pattern=p, actions=acts, default_action_index=0)
            for p, acts in pattern_to_actions.items()
        ]

        self._mgr.set_associations(new_associations)
        self.mark_clean()

    def _populate_table(self) -> None:
        self.table.setRowCount(0)
        for assoc in self._mgr.list_associations():
            for action in assoc.actions:
                self._add_row(assoc.pattern, action)
        self._update_buttons()

    def _add_row(self, pattern: str, action: FileAction) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)

        mode_str = action.mode.capitalize() if action.mode else "Both"
        app_name = tr("(internal)")

        if not action.is_internal:
            if action.label.startswith("[external] "):
                parts = action.label[11:].split(" with ", 1)
                if not action.mode and len(parts) > 0:
                    mode_str = parts[0]
                if len(parts) > 1:
                    app_name = parts[1]
                else:
                    app_name = tr("External")
            else:
                app_name = tr("External")

        item_pattern = QTableWidgetItem(pattern)

        item_mode = QTableWidgetItem(self._translate_mode(mode_str))
        item_mode.setData(Qt.UserRole, mode_str)  # Keep english for saving

        item_app = QTableWidgetItem(app_name)
        if not action.is_internal:
            from atbcmder.ui.icons import get_symbol_icon
            item_app.setIcon(get_symbol_icon("app", size=14))

        item_command = QTableWidgetItem(action.command)
        item_command.setData(Qt.UserRole, action.command)
        item_command.setData(Qt.UserRole + 1, action.is_internal)

        self.table.setItem(row, 0, item_pattern)
        self.table.setItem(row, 1, item_mode)
        self.table.setItem(row, 2, item_app)
        self.table.setItem(row, 3, item_command)

    def _update_buttons(self) -> None:
        has_selection = len(self.table.selectedItems()) > 0
        self.btn_edit.setEnabled(has_selection)
        self.btn_delete.setEnabled(has_selection)

    def _on_add(self) -> None:
        dlg = AssociationEditDialog(self, is_new=True)
        try:
            if dlg.exec():
                data = dlg.get_data()
                self._apply_dialog_data(data)
                self.mark_dirty()
        finally:
            _safe_delete_later(dlg)

    def _on_edit(self, item: Any = None) -> None:
        items = self.table.selectedItems()
        if not items:
            return

        row = items[0].row()
        pattern = self.table.item(row, 0).text()
        mode = self.table.item(row, 1).data(Qt.UserRole)
        app_name_full = self.table.item(row, 2).text()
        command = self.table.item(row, 3).data(Qt.UserRole)
        is_internal = self.table.item(row, 3).data(Qt.UserRole + 1)

        data = {
            "pattern": pattern,
            "mode": mode,
            "is_internal": is_internal,
        }

        if is_internal:
            data["command"] = command or ""
        else:
            path, params = _parse_external_command(command)
            data["path"] = path
            data["params"] = params
            data["app_name"] = app_name_full

        dlg = AssociationEditDialog(self, is_new=False)
        dlg.set_data(data)

        try:
            if dlg.exec():
                new_data = dlg.get_data()
                self._apply_dialog_data(new_data, row)
                self.mark_dirty()
        finally:
            _safe_delete_later(dlg)

    def _on_delete(self) -> None:
        rows = sorted(list(set(item.row() for item in self.table.selectedItems())), reverse=True)
        if not rows:
            return

        reply = QMessageBox.question(
            self,
            tr("Confirm Delete"),
            tr("Are you sure you want to delete the selected associations?"),
            QMessageBox.Yes | QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            for row in rows:
                self.table.removeRow(row)
            self.mark_dirty()

    def _on_reset(self) -> None:
        reply = QMessageBox.question(
            self,
            tr("Confirm Reset"),
            tr("Are you sure you want to restore factory default file associations?"),
            QMessageBox.Yes | QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self._mgr._load_defaults()
            self._populate_table()
            self.mark_dirty()

    def _apply_dialog_data(self, data: dict[str, Any], row: int = -1) -> None:
        pattern = data["pattern"] or "*"
        mode = data["mode"]
        is_internal = data["is_internal"]

        if is_internal:
            command = data["command"]
            label = mode
        else:
            path = data["path"]
            params = data["params"]
            escaped_path = _escape_in_double_quotes(path)
            if sys.platform == "darwin":
                command = f'open -a "{escaped_path}" {params}'.strip()
            else:
                command = f'"{escaped_path}" {params}'.strip()

            label = f"[external] {mode} with {data['app_name']}"

        action = FileAction(label=label, command=command, is_internal=is_internal, mode=mode.lower())

        if row >= 0:
            self.table.removeRow(row)

        if mode == "Both":
            act_view = FileAction(
                label="View" if is_internal else f"[external] View with {data['app_name']}",
                command=command,
                is_internal=is_internal,
                mode="view"
            )
            act_edit = FileAction(
                label="Edit" if is_internal else f"[external] Edit with {data['app_name']}",
                command=command,
                is_internal=is_internal,
                mode="edit"
            )
            self._add_row(pattern, act_view)
            self._add_row(pattern, act_edit)
        else:
            self._add_row(pattern, action)
