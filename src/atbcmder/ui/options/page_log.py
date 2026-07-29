"""Double Commander compatible logging options page."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QMenu,
    QSpinBox,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.config import Config
from atbcmder.core.i18n import tr
from atbcmder.core.operation_log import actual_log_path
from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.ui.universal_viewer import UniversalViewerDialog


class LogPage(BaseOptionsPage):
    page_title = "Log"
    page_category = "Configuration"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        self._title_label = QLabel()
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_label.setFixedHeight(36)
        self._title_label.setStyleSheet(
            "QLabel { background: palette(mid); font-weight: bold; }"
        )
        layout.addWidget(self._title_label)

        self._file_group = QGroupBox()
        file_layout = QVBoxLayout(self._file_group)

        file_row = QHBoxLayout()
        self._enabled_check = QCheckBox()
        self._filename_edit = QLineEdit()
        self._browse_button = QToolButton()
        self._browse_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton)
        )
        self._special_path_button = QToolButton()
        self._special_path_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon)
        )
        self._view_button = QToolButton()
        self._view_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView)
        )
        file_row.addWidget(self._enabled_check)
        file_row.addWidget(self._filename_edit, 1)
        file_row.addWidget(self._browse_button)
        file_row.addWidget(self._special_path_button)
        file_row.addWidget(self._view_button)
        file_layout.addLayout(file_row)

        self._include_date_check = QCheckBox()
        file_layout.addWidget(self._include_date_check)

        count_row = QHBoxLayout()
        self._file_count_check = QCheckBox()
        self._file_count_spin = QSpinBox()
        self._file_count_spin.setRange(0, 999999)
        count_row.addWidget(self._file_count_check)
        count_row.addSpacing(12)
        count_row.addWidget(self._file_count_spin)
        count_row.addStretch()
        file_layout.addLayout(count_row)
        layout.addWidget(self._file_group)

        self._rotation_group = QGroupBox()
        rotation_layout = QFormLayout(self._rotation_group)
        self._rotation_check = QCheckBox()
        self._rotation_size_label = QLabel()
        self._rotation_size_spin = QSpinBox()
        self._rotation_size_spin.setRange(1, 10240)
        self._rotation_size_spin.setSuffix(" MB")
        self._rotation_count_label = QLabel()
        self._rotation_count_spin = QSpinBox()
        self._rotation_count_spin.setRange(1, 1000)
        rotation_layout.addRow(self._rotation_check)
        rotation_layout.addRow(self._rotation_size_label, self._rotation_size_spin)
        rotation_layout.addRow(self._rotation_count_label, self._rotation_count_spin)
        layout.addWidget(self._rotation_group)

        self._operations_group = QGroupBox()
        operations_layout = QVBoxLayout(self._operations_group)
        self._copy_move_check = QCheckBox()
        self._delete_check = QCheckBox()
        self._directory_check = QCheckBox()
        self._archive_check = QCheckBox()
        self._vfs_check = QCheckBox()
        self._start_shutdown_check = QCheckBox()
        self._command_line_check = QCheckBox()
        for checkbox in (
            self._copy_move_check,
            self._delete_check,
            self._directory_check,
            self._archive_check,
            self._vfs_check,
            self._start_shutdown_check,
            self._command_line_check,
        ):
            operations_layout.addWidget(checkbox)
        layout.addWidget(self._operations_group)

        self._status_group = QGroupBox()
        status_layout = QVBoxLayout(self._status_group)
        self._success_check = QCheckBox()
        self._errors_check = QCheckBox()
        self._information_check = QCheckBox()
        status_layout.addWidget(self._success_check)
        status_layout.addWidget(self._errors_check)
        status_layout.addWidget(self._information_check)
        layout.addWidget(self._status_group)
        layout.addStretch()

        self._enabled_check.toggled.connect(self._update_enabled_state)
        self._include_date_check.toggled.connect(self._update_enabled_state)
        self._file_count_check.toggled.connect(self._on_file_count_toggled)
        self._rotation_check.toggled.connect(self._update_enabled_state)
        self._browse_button.clicked.connect(self._browse_log_file)
        self._special_path_button.clicked.connect(self._show_special_paths)
        self._view_button.clicked.connect(self._view_log_file)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._title_label.setText(tr("Log"))
        self._file_group.setTitle(tr("File operation log file"))
        self._enabled_check.setText(tr("Create a log file:"))
        self._include_date_check.setText(tr("Include date in log filename"))
        self._file_count_check.setText(tr("Maximum log file count"))
        self._browse_button.setToolTip(tr("Select log file"))
        self._special_path_button.setToolTip(tr("Use configuration path"))
        self._view_button.setToolTip(tr("View log file content"))

        self._rotation_group.setTitle(tr("Log rotation"))
        self._rotation_check.setText(tr("Enable size-based log rotation"))
        self._rotation_size_label.setText(tr("Maximum log file size:"))
        self._rotation_count_label.setText(
            tr("Maximum log files to retain (including current):")
        )

        self._operations_group.setTitle(tr("Log operations"))
        self._copy_move_check.setText(tr("Copy/Move/Create link/symlink"))
        self._delete_check.setText(tr("Delete"))
        self._directory_check.setText(tr("Create/Delete directories"))
        self._archive_check.setText(tr("Pack/Unpack"))
        self._vfs_check.setText(tr("File system plugins"))
        self._start_shutdown_check.setText(tr("Start/shutdown"))
        self._command_line_check.setText(tr("External command line execution"))

        self._status_group.setTitle(tr("Operation status"))
        self._success_check.setText(tr("Log successful operations"))
        self._errors_check.setText(tr("Log errors"))
        self._information_check.setText(tr("Log information messages"))

    def _update_enabled_state(self) -> None:
        log_enabled = self._enabled_check.isChecked()
        self._include_date_check.setEnabled(log_enabled)
        count_enabled = log_enabled and self._include_date_check.isChecked()
        self._file_count_check.setEnabled(count_enabled)
        self._file_count_spin.setEnabled(count_enabled)
        self._rotation_group.setEnabled(log_enabled)
        rotation_enabled = log_enabled and self._rotation_check.isChecked()
        self._rotation_size_spin.setEnabled(rotation_enabled)
        self._rotation_count_spin.setEnabled(rotation_enabled)

    def _on_file_count_toggled(self, checked: bool) -> None:
        if checked and self._file_count_spin.value() == 0:
            self._file_count_spin.setValue(7)
        elif not checked:
            self._file_count_spin.setValue(0)

    def _browse_log_file(self) -> None:
        filename, _selected_filter = QFileDialog.getSaveFileName(
            self,
            tr("Select log file"),
            self._filename_edit.text(),
            tr("Log files (*.log);;All files (*)"),
        )
        if filename:
            self._filename_edit.setText(filename)

    def _show_special_paths(self) -> None:
        menu = QMenu(self)
        for path_macro in (
            "%ATMCMDER_CONFIG_PATH%",
            "%COMMANDER_PATH%",
            "%HOME%",
            "%TEMP%",
        ):
            action = menu.addAction(path_macro)
            action.triggered.connect(
                lambda checked=False, macro=path_macro: self._set_path_macro(macro)
            )
        menu.exec(
            self._special_path_button.mapToGlobal(
                self._special_path_button.rect().bottomLeft()
            )
        )

    def _set_path_macro(self, path_macro: str) -> None:
        current = self._filename_edit.text()
        basename = current.rsplit("/", 1)[-1] or "atbcmder.log"
        self._filename_edit.setText(f"{path_macro}/{basename}")

    def _view_log_file(self) -> None:
        path = actual_log_path(config=Config())
        if path.exists():
            dlg = UniversalViewerDialog(str(path), self)
            dlg.show()
        else:
            QMessageBox.information(
                self,
                tr("Log File"),
                tr("Log file does not exist yet."),
            )

    def load_settings(self) -> None:
        cfg = Config()
        count = int(cfg.get("log", "file_count", default=0))
        self._file_count_spin.setValue(count)
        self._file_count_check.setChecked(count > 0)
        self._include_date_check.setChecked(
            bool(cfg.get("log", "include_date", default=False))
        )
        self._enabled_check.setChecked(bool(cfg.get("log", "enabled", default=False)))
        self._filename_edit.setText(
            str(
                cfg.get(
                    "log",
                    "filename",
                    default="%ATMCMDER_CONFIG_PATH%/atbcmder.log",
                )
            )
        )
        self._rotation_size_spin.setValue(
            int(cfg.get("log", "rotation_size_mb", default=10))
        )
        self._rotation_count_spin.setValue(
            int(cfg.get("log", "rotation_file_count", default=5))
        )
        self._rotation_check.setChecked(
            bool(cfg.get("log", "rotation_enabled", default=True))
        )

        self._copy_move_check.setChecked(
            bool(cfg.get("log", "copy_move_link", default=True))
        )
        self._delete_check.setChecked(bool(cfg.get("log", "delete", default=True)))
        self._directory_check.setChecked(
            bool(cfg.get("log", "directory_operations", default=True))
        )
        self._archive_check.setChecked(bool(cfg.get("log", "pack_unpack", default=True)))
        self._vfs_check.setChecked(
            bool(cfg.get("log", "filesystem_plugins", default=True))
        )
        self._start_shutdown_check.setChecked(
            bool(cfg.get("log", "start_shutdown", default=True))
        )
        self._command_line_check.setChecked(
            bool(cfg.get("log", "command_line_execution", default=True))
        )
        self._success_check.setChecked(bool(cfg.get("log", "success", default=True)))
        self._errors_check.setChecked(bool(cfg.get("log", "errors", default=True)))
        self._information_check.setChecked(bool(cfg.get("log", "information", default=True)))
        self._update_enabled_state()
        self.mark_clean()

    def save_settings(self) -> None:
        cfg = Config()
        cfg.set("log", "enabled", self._enabled_check.isChecked())
        cfg.set("log", "filename", self._filename_edit.text())
        cfg.set("log", "include_date", self._include_date_check.isChecked())
        cfg.set("log", "file_count", self._file_count_spin.value())
        cfg.set("log", "rotation_enabled", self._rotation_check.isChecked())
        cfg.set("log", "rotation_size_mb", self._rotation_size_spin.value())
        cfg.set("log", "rotation_file_count", self._rotation_count_spin.value())
        cfg.set("log", "copy_move_link", self._copy_move_check.isChecked())
        cfg.set("log", "delete", self._delete_check.isChecked())
        cfg.set("log", "directory_operations", self._directory_check.isChecked())
        cfg.set("log", "pack_unpack", self._archive_check.isChecked())
        cfg.set("log", "filesystem_plugins", self._vfs_check.isChecked())
        cfg.set("log", "start_shutdown", self._start_shutdown_check.isChecked())
        cfg.set("log", "command_line_execution", self._command_line_check.isChecked())
        cfg.set("log", "success", self._success_check.isChecked())
        cfg.set("log", "errors", self._errors_check.isChecked())
        cfg.set("log", "information", self._information_check.isChecked())
        cfg.save()
        self.mark_clean()
