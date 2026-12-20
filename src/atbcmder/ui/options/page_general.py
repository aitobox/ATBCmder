import sys
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QVBoxLayout, QGroupBox, QFormLayout, QCheckBox,
    QComboBox, QSpinBox, QLabel, QHBoxLayout, QPushButton, QKeySequenceEdit,
    QApplication
)
from PySide6.QtGui import QKeyEvent, QKeySequence
from atbcmder.core.config import Config
from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.theme_manager import normalize_appearance, normalize_theme
from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.ui.options.size_spin import ByteSizeSpinBox
from atbcmder.core.theme_metrics import space

# Default global hotkey in Qt portable-text format.
# On macOS: Ctrl=⌘Command, Alt=⌥Option → "Ctrl+Alt+H" = ⌘⌥H
_DEFAULT_GLOBAL_HOTKEY = "Ctrl+Alt+H"

_DARWIN_VK_TO_CHAR: dict[int, str] = {
    0: "a", 1: "s", 2: "d", 3: "f", 4: "h", 5: "g", 6: "z", 7: "x", 8: "c", 9: "v",
    11: "b", 12: "q", 13: "w", 14: "e", 15: "r", 16: "y", 17: "t", 18: "1", 19: "2",
    20: "3", 21: "4", 22: "6", 23: "5", 24: "=", 25: "9", 26: "7", 27: "-", 28: "8",
    29: "0", 30: "]", 31: "o", 32: "u", 33: "[", 34: "i", 35: "p", 37: "l", 38: "j",
    39: "'", 40: "k", 41: ";", 42: "\\", 43: ",", 44: "/", 45: "n", 46: "m", 47: ".",
    50: "`", 82: "0", 83: "1", 84: "2", 85: "3", 86: "4", 87: "5", 88: "6", 89: "7",
    91: "8", 92: "9",
}


class _MacAwareKeySequenceEdit(QKeySequenceEdit):
    """QKeySequenceEdit that normalizes macOS Option-modified diacritic keys to base ASCII keys."""

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if sys.platform == "darwin":
            vk = event.nativeVirtualKey()
            key_code = event.key()
            if vk in _DARWIN_VK_TO_CHAR and (key_code > 127 or key_code in (0, Qt.Key.Key_unknown)):
                base_char = _DARWIN_VK_TO_CHAR[vk].upper()
                event = QKeyEvent(
                    QEvent.Type.KeyPress,
                    ord(base_char),
                    event.modifiers(),
                    event.nativeScanCode(),
                    vk,
                    event.nativeModifiers(),
                    base_char,
                    event.isAutoRepeat(),
                    event.count(),
                )
        super().keyPressEvent(event)


class GeneralPage(BaseOptionsPage):
    """General Preferences Page."""

    page_title: str = "General"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._cfg = Config()
        self._loading = False
        self._init_ui()
        self.load_settings()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(space("lg"))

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

        # Shown in readable units ("512 KB"); the stored value stays in bytes (#456).
        self.buffer_spin = ByteSizeSpinBox(self._ops_box)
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
        self.theme_combo.addItem(tr("Classic"), "classic")
        self.theme_combo.addItem(tr("macOS Native (Stylish)"), "stylish")
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)

        # Appearance of the macOS Native theme: follow macOS, or force Light/Dark.
        self.appearance_combo = QComboBox(self._ui_box)
        self.appearance_combo.addItem(tr("System"), "system")
        self.appearance_combo.addItem(tr("Light"), "light")
        self.appearance_combo.addItem(tr("Dark"), "dark")
        self.appearance_combo.currentIndexChanged.connect(self._on_theme_changed)

        self.font_spin = QSpinBox(self._ui_box)
        self.font_spin.setRange(8, 32)

        self.minimize_to_tray_cb = QCheckBox(self._ui_box)
        self.minimize_to_tray_cb.toggled.connect(self._on_tray_toggled)

        self.show_status_capsule_cb = QCheckBox(self._ui_box)
        self.show_cmd_line_cb = QCheckBox(self._ui_box)
        self.show_fkeys_cb = QCheckBox(self._ui_box)

        # Global hotkey for show/hide window (only meaningful when minimize-to-tray is on)
        self.global_hotkey_edit = _MacAwareKeySequenceEdit(self._ui_box)
        self.global_hotkey_edit.setMaximumSequenceLength(1)
        self._global_hotkey_reset_btn = QPushButton(self._ui_box)
        # Default sizing — button expands to fit its translated text automatically.
        self._global_hotkey_reset_btn.clicked.connect(self._on_reset_global_hotkey)

        _hk_row = QHBoxLayout()
        _hk_row.addWidget(self.global_hotkey_edit)
        _hk_row.addWidget(self._global_hotkey_reset_btn)

        self._global_hotkey_row_label = QLabel()

        self.show_hidden_cb.toggled.connect(self._mark_user_dirty)
        self.show_icons_cb.toggled.connect(self._mark_user_dirty)
        self.confirm_del_cb.toggled.connect(self._mark_user_dirty)
        self.confirm_overwrite_cb.toggled.connect(self._mark_user_dirty)
        self.use_trash_cb.toggled.connect(self._mark_user_dirty)
        self.buffer_spin.valueChanged.connect(self._mark_user_dirty)
        self.font_spin.valueChanged.connect(self._mark_user_dirty)
        self.show_status_capsule_cb.toggled.connect(self._mark_user_dirty)
        self.show_cmd_line_cb.toggled.connect(self._mark_user_dirty)
        self.show_fkeys_cb.toggled.connect(self._mark_user_dirty)
        self.minimize_to_tray_cb.toggled.connect(self._mark_user_dirty)
        self.global_hotkey_edit.keySequenceChanged.connect(self._mark_user_dirty)

        self._theme_label = QLabel()
        self._appearance_label = QLabel()
        self._font_label = QLabel()
        self._theme_label.setBuddy(self.theme_combo)
        self._appearance_label.setBuddy(self.appearance_combo)
        self._font_label.setBuddy(self.font_spin)
        ui_layout.addRow(self._theme_label, self.theme_combo)
        ui_layout.addRow(self._appearance_label, self.appearance_combo)
        ui_layout.addRow(self._font_label, self.font_spin)
        ui_layout.addRow(self.show_status_capsule_cb)
        ui_layout.addRow(self.show_cmd_line_cb)
        ui_layout.addRow(self.show_fkeys_cb)
        ui_layout.addRow(self.minimize_to_tray_cb)
        ui_layout.addRow(self._global_hotkey_row_label, _hk_row)
        layout.addWidget(self._ui_box)

        layout.addStretch()

        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._view_box.setTitle(tr("File Lists"))
        self.show_hidden_cb.setText(tr("Show hidden files and folders"))
        self.show_icons_cb.setText(tr("Show file and directory icons"))

        self._ops_box.setTitle(tr("Operations & Confirmations").replace("&&", "&").replace("&", "&&"))
        self.confirm_del_cb.setText(tr("Confirm delete operations"))
        self.confirm_overwrite_cb.setText(tr("Confirm file overwrite conflicts"))
        self.use_trash_cb.setText(tr("Use System Trash when deleting"))
        self._buffer_label.setText(tr("Copy/Move Buffer Size:"))

        self._ui_box.setTitle(tr("General Layout"))
        self._theme_label.setText(tr("Application Theme:"))
        self._appearance_label.setText(tr("Appearance:"))
        self.appearance_combo.setToolTip(
            tr("Follow the macOS appearance, or always use Light or Dark. "
               "Applies to the macOS Native theme.")
        )
        self._font_label.setText(tr("Default Font Size:"))
        self.show_status_capsule_cb.setText(tr("Show system status capsule on toolbar"))
        self.show_status_capsule_cb.setToolTip(
            tr("Display compact system resource monitor (CPU, RAM, Network) on the main toolbar")
        )
        self.show_cmd_line_cb.setText(tr("Show Command Line"))
        self.show_cmd_line_cb.setToolTip(
            tr("Show or hide the command line input bar at the bottom")
        )
        self.show_fkeys_cb.setText(tr("Show function key buttons"))
        self.show_fkeys_cb.setToolTip(
            tr("Show or hide the function key buttons (F3-F10) at the bottom")
        )
        self.minimize_to_tray_cb.setText(tr("Minimize to system tray (Requires Restart)"))
        self._global_hotkey_row_label.setText(tr("Show/Hide Window Hotkey:"))
        self._global_hotkey_reset_btn.setText(tr("Reset"))
        self._global_hotkey_reset_btn.setToolTip(safe_tr("Restore default hotkey (%s)", _DEFAULT_GLOBAL_HOTKEY))
        self.global_hotkey_edit.setToolTip(
            tr("Global hotkey to show or hide the main window.\n"
               "On macOS: Ctrl=⌘Command, Alt=⌥Option, Meta=⌃Control.\n"
               "Takes effect immediately without restart.")
        )

        self.theme_combo.setItemText(0, tr("Classic"))
        self.theme_combo.setItemText(1, tr("macOS Native (Stylish)"))
        self.appearance_combo.setItemText(0, tr("System"))
        self.appearance_combo.setItemText(1, tr("Light"))
        self.appearance_combo.setItemText(2, tr("Dark"))

    def _mark_user_dirty(self, *_args: object) -> None:
        if not getattr(self, "_loading", False):
            self.mark_dirty()

    def load_settings(self) -> None:
        self._loading = True
        try:
            self.show_hidden_cb.setChecked(self._cfg.get("view", "show_hidden", default=False))
            self.show_icons_cb.setChecked(self._cfg.get("view", "show_icons", default=True))

            self.confirm_del_cb.setChecked(self._cfg.get("operations", "confirm_delete", default=True))
            self.confirm_overwrite_cb.setChecked(self._cfg.get("operations", "confirm_overwrite", default=True))
            self.use_trash_cb.setChecked(self._cfg.get("operations", "use_trash", default=True))
            self.buffer_spin.setValue(self._cfg.get("operations", "copy_buffer_size", default=524288))

            theme, legacy_appearance = normalize_theme(self._cfg.get("ui", "theme", default="stylish"))
            appearance = normalize_appearance(
                legacy_appearance or self._cfg.get("ui", "appearance", default="system")
            )
            for combo, value in ((self.theme_combo, theme), (self.appearance_combo, appearance)):
                idx = combo.findData(value)
                if idx >= 0:
                    combo.blockSignals(True)
                    combo.setCurrentIndex(idx)
                    combo.blockSignals(False)
            self._update_appearance_enabled()
            self.font_spin.setValue(self._cfg.get("ui", "font_size", default=13))

            self.show_status_capsule_cb.setChecked(
                self._cfg.get("ui", "status_widget_visible", default=True)
            )
            self.show_cmd_line_cb.setChecked(
                self._cfg.get("ui", "cmdline_visible", default=False)
            )
            self.show_fkeys_cb.setChecked(
                self._cfg.get("ui", "function_keys_visible", default=True)
            )

            tray_enabled = self._cfg.get("ui", "minimize_to_tray", default=False)
            self.minimize_to_tray_cb.setChecked(tray_enabled)

            hotkey_str = self._cfg.get("ui", "global_hotkey", default=_DEFAULT_GLOBAL_HOTKEY)
            self.global_hotkey_edit.setKeySequence(QKeySequence(hotkey_str))

            # Show/hide the hotkey row based on tray setting (without triggering save)
            self._update_hotkey_row_visibility(tray_enabled)
        finally:
            self._loading = False
        self.mark_clean()

    def save_settings(self) -> None:
        self._cfg.set("view", "show_hidden", self.show_hidden_cb.isChecked())
        self._cfg.set("view", "show_icons", self.show_icons_cb.isChecked())

        self._cfg.set("operations", "confirm_delete", self.confirm_del_cb.isChecked())
        self._cfg.set("operations", "confirm_overwrite", self.confirm_overwrite_cb.isChecked())
        self._cfg.set("operations", "use_trash", self.use_trash_cb.isChecked())
        self._cfg.set("operations", "copy_buffer_size", self.buffer_spin.value())

        self._cfg.set("ui", "theme", self.theme_combo.currentData())
        self._cfg.set("ui", "appearance", self.appearance_combo.currentData())
        self._cfg.set("ui", "font_size", self.font_spin.value())
        status_capsule_visible = self.show_status_capsule_cb.isChecked()
        self._cfg.set("ui", "status_widget_visible", status_capsule_visible)
        cmdline_visible = self.show_cmd_line_cb.isChecked()
        self._cfg.set("ui", "cmdline_visible", cmdline_visible)
        fkeys_visible = self.show_fkeys_cb.isChecked()
        self._cfg.set("ui", "function_keys_visible", fkeys_visible)
        for w in QApplication.topLevelWidgets():
            if hasattr(w, "set_status_widget_visible"):
                w.set_status_widget_visible(status_capsule_visible)
            if hasattr(w, "set_cmdline_visible"):
                w.set_cmdline_visible(cmdline_visible)
            if hasattr(w, "set_function_keys_visible"):
                w.set_function_keys_visible(fkeys_visible)

        self._cfg.set("ui", "minimize_to_tray", self.minimize_to_tray_cb.isChecked())

        hotkey_seq = self.global_hotkey_edit.keySequence().toString()
        self._cfg.set("ui", "global_hotkey", hotkey_seq or _DEFAULT_GLOBAL_HOTKEY)
        self.mark_clean()

    def _update_hotkey_row_visibility(self, visible: bool) -> None:
        """Show or hide the global hotkey row based on minimize-to-tray state."""
        self._global_hotkey_row_label.setVisible(visible)
        self.global_hotkey_edit.setVisible(visible)
        self._global_hotkey_reset_btn.setVisible(visible)

    def _on_tray_toggled(self, checked: bool) -> None:
        self._update_hotkey_row_visibility(checked)

    def _on_reset_global_hotkey(self) -> None:
        self.global_hotkey_edit.setKeySequence(QKeySequence(_DEFAULT_GLOBAL_HOTKEY))

    def _update_appearance_enabled(self) -> None:
        self.appearance_combo.setEnabled(self.theme_combo.currentData() == "stylish")

    def _on_theme_changed(self) -> None:
        """Live-preview the selected theme and appearance."""
        from atbcmder.core.theme_manager import ThemeManager
        theme = self.theme_combo.currentData() or "stylish"
        appearance = self.appearance_combo.currentData() or "system"
        self._update_appearance_enabled()
        ThemeManager.instance().apply(theme, appearance)
        self._mark_user_dirty()
