from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QGroupBox, QFormLayout, QCheckBox,
    QComboBox, QSpinBox, QLabel
)
from atbcmder.core.config import Config
from atbcmder.core.i18n import tr


class GeneralPage(QWidget):
    """General Preferences Page."""

    page_title: str = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._cfg = Config()
        self._init_ui()
        self.load_settings()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # 1. View / File Lists
        self._view_box = QGroupBox(self)
        view_layout = QFormLayout(self._view_box)
        self.show_hidden_cb = QCheckBox(self._view_box)
        self.show_icons_cb = QCheckBox(self._view_box)
        view_layout.addRow(self.show_hidden_cb)
        view_layout.addRow(self.show_icons_cb)
        layout.addWidget(self._view_box)

        # 2. Operations & Confirmations
        self._ops_box = QGroupBox(self)
        ops_layout = QFormLayout(self._ops_box)
        self.confirm_del_cb = QCheckBox(self._ops_box)
        self.confirm_overwrite_cb = QCheckBox(self._ops_box)
        self.use_trash_cb = QCheckBox(self._ops_box)

        self.buffer_spin = QSpinBox(self._ops_box)
        self.buffer_spin.setRange(4096, 10 * 1024 * 1024)  # 4KB to 10MB
        self.buffer_spin.setSingleStep(65536)
        self._buffer_label = QLabel()
        ops_layout.addRow(self.confirm_del_cb)
        ops_layout.addRow(self.confirm_overwrite_cb)
        ops_layout.addRow(self.use_trash_cb)
        ops_layout.addRow(self._buffer_label, self.buffer_spin)
        layout.addWidget(self._ops_box)

        # 3. User Interface / General Layout
        self._ui_box = QGroupBox(self)
        ui_layout = QFormLayout(self._ui_box)
        ui_layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.theme_combo = QComboBox(self._ui_box)
        self.theme_combo.addItem("Classic", "classic")
        self.theme_combo.addItem("Light", "light")
        self.theme_combo.addItem("Dark", "dark")
        self.theme_combo.addItem("macOS Native (Stylish)", "stylish")
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)

        self.font_spin = QSpinBox(self._ui_box)
        self.font_spin.setRange(8, 24)

        self.minimize_to_tray_cb = QCheckBox(self._ui_box)

        self._theme_label = QLabel()
        self._font_label = QLabel()
        ui_layout.addRow(self._theme_label, self.theme_combo)
        ui_layout.addRow(self._font_label, self.font_spin)
        ui_layout.addRow(self.minimize_to_tray_cb)
        layout.addWidget(self._ui_box)

        layout.addStretch()

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._view_box.setTitle(tr("File Lists"))
        self.show_hidden_cb.setText(tr("Show hidden files and folders"))
        self.show_icons_cb.setText(tr("Show file and directory icons"))

        self._ops_box.setTitle(tr("Operations & Confirmations"))
        self.confirm_del_cb.setText(tr("Confirm delete operations"))
        self.confirm_overwrite_cb.setText(tr("Confirm file overwrite conflicts"))
        self.use_trash_cb.setText(tr("Use System Trash when deleting"))
        self._buffer_label.setText(tr("Copy/Move Buffer Size:"))
        self.buffer_spin.setSuffix(tr(" bytes"))

        self._ui_box.setTitle(tr("General Layout"))
        self._theme_label.setText(tr("Application Theme:"))
        self._font_label.setText(tr("Default Font Size:"))
        self.minimize_to_tray_cb.setText(tr("Minimize to system tray (Requires Restart)"))
        
        self.theme_combo.setItemText(0, tr("Classic"))
        self.theme_combo.setItemText(1, tr("Light"))
        self.theme_combo.setItemText(2, tr("Dark"))
        self.theme_combo.setItemText(3, tr("macOS Native (Stylish)"))

    def load_settings(self) -> None:
        self.show_hidden_cb.setChecked(self._cfg.get("view", "show_hidden", default=False))
        self.show_icons_cb.setChecked(self._cfg.get("view", "show_icons", default=True))

        self.confirm_del_cb.setChecked(self._cfg.get("operations", "confirm_delete", default=True))
        self.confirm_overwrite_cb.setChecked(self._cfg.get("operations", "confirm_overwrite", default=True))
        self.use_trash_cb.setChecked(self._cfg.get("operations", "use_trash", default=True))
        self.buffer_spin.setValue(self._cfg.get("operations", "copy_buffer_size", default=524288))

        theme = self._cfg.get("ui", "theme", default="classic").lower()
        idx = self.theme_combo.findData(theme)
        if idx >= 0:
            self.theme_combo.blockSignals(True)
            self.theme_combo.setCurrentIndex(idx)
            self.theme_combo.blockSignals(False)
        self.font_spin.setValue(self._cfg.get("ui", "font_size", default=13))
        self.minimize_to_tray_cb.setChecked(self._cfg.get("ui", "minimize_to_tray", default=False))

    def save_settings(self) -> None:
        self._cfg.set("view", "show_hidden", self.show_hidden_cb.isChecked())
        self._cfg.set("view", "show_icons", self.show_icons_cb.isChecked())

        self._cfg.set("operations", "confirm_delete", self.confirm_del_cb.isChecked())
        self._cfg.set("operations", "confirm_overwrite", self.confirm_overwrite_cb.isChecked())
        self._cfg.set("operations", "use_trash", self.use_trash_cb.isChecked())
        self._cfg.set("operations", "copy_buffer_size", self.buffer_spin.value())

        self._cfg.set("ui", "theme", self.theme_combo.currentData())
        self._cfg.set("ui", "font_size", self.font_spin.value())
        self._cfg.set("ui", "minimize_to_tray", self.minimize_to_tray_cb.isChecked())

    def _on_theme_changed(self) -> None:
        from atbcmder.core.theme_manager import ThemeManager
        theme = self.theme_combo.currentData()
        if not theme:
            theme = "classic"
        ThemeManager.instance().apply(theme)