"""Plugin management options page — DSX/WCX/WDX/WFX/WLX plugin lists."""
from __future__ import annotations

from PySide6.QtWidgets import (QFormLayout, QCheckBox, QComboBox,
                                QVBoxLayout, QGroupBox, QTabWidget,
                                QTableWidget, QTableWidgetItem,
                                QPushButton, QHBoxLayout, QHeaderView,
                                QLabel, QWidget)

from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.core.i18n import tr


class PluginsPage(BaseOptionsPage):
    """Plugin management options page."""

    page_title = "Plugins"
    page_category = "Programs"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # General plugin settings
        self._gen_group = QGroupBox()
        gen_form = QFormLayout(self._gen_group)

        # Combobox items are config keys — left unwrapped.
        self._filename_combo = QComboBox()
        for k in ["absolute", "relative"]: self._filename_combo.addItem("", k)
        self._filename_combo.currentTextChanged.connect(self.mark_dirty)
        self._filename_label = QLabel()
        gen_form.addRow(self._filename_label, self._filename_combo)

        self._relative_edit = QComboBox()
        self._relative_edit.setEditable(True)
        self._relative_edit.addItem("%COMMANDER_PATH%")
        self._relative_edit.currentTextChanged.connect(self.mark_dirty)
        self._relative_label = QLabel()
        gen_form.addRow(self._relative_label, self._relative_edit)

        self._auto_tweak_check = QCheckBox()
        self._auto_tweak_check.toggled.connect(self.mark_dirty)
        gen_form.addRow(self._auto_tweak_check)

        self._wcx_view_combo = QComboBox()
        for k in ["by_plugin", "by_archive"]: self._wcx_view_combo.addItem("", k)
        self._wcx_view_combo.currentTextChanged.connect(self.mark_dirty)
        self._wcx_label = QLabel()
        gen_form.addRow(self._wcx_label, self._wcx_view_combo)

        layout.addWidget(self._gen_group)

        # Plugin lists tabs
        self._tabs = QTabWidget()
        self._tabs.addTab(self._make_plugin_tab(), "DSX")
        self._tabs.addTab(self._make_plugin_tab(), "WCX")
        self._tabs.addTab(self._make_plugin_tab(), "WDX")
        self._tabs.addTab(self._make_plugin_tab(), "WFX")
        self._tabs.addTab(self._make_plugin_tab(), "WLX")
        layout.addWidget(self._tabs)
        layout.addStretch()

        self.retranslate_ui()

    def _make_plugin_tab(self) -> QWidget:
        """Create a tab widget with a plugin table + add/remove buttons."""
        container = QWidget()
        vlayout = QVBoxLayout(container)

        table = QTableWidget(0, 4)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        vlayout.addWidget(table)

        btn_row = QHBoxLayout()
        add_btn = QPushButton()
        remove_btn = QPushButton()
        config_btn = QPushButton()
        btn_row.addWidget(add_btn)
        btn_row.addWidget(remove_btn)
        btn_row.addStretch()
        btn_row.addWidget(config_btn)
        vlayout.addLayout(btn_row)

        # Localize labels immediately (fine to retranslate; tables are rebuilt on load).
        table.setHorizontalHeaderLabels([tr("Name"), tr("Path"), tr("Enabled"), tr("Priority")])
        add_btn.setText(tr("Add..."))
        remove_btn.setText(tr("Remove"))
        config_btn.setText(tr("Configure..."))
        return container

    def retranslate_ui(self) -> None:
        self._gen_group.setTitle(tr("General Plugin Settings"))
        self._filename_label.setText(tr("Filename style:"))
        self._filename_combo.setItemText(0, tr("Absolute"))
        self._filename_combo.setItemText(1, tr("Relative"))
        self._wcx_view_combo.setItemText(0, tr("By plugin"))
        self._wcx_view_combo.setItemText(1, tr("By archive format"))

        self._relative_label.setText(tr("Path relative to:"))
        self._auto_tweak_check.setText(tr("Auto-tweak plugins on startup"))
        self._wcx_label.setText(tr("WCX config view mode:"))

    def load_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        self._filename_combo.setCurrentText(cfg.get("plugins", "filename_style", default="absolute"))
        self._relative_edit.setCurrentText(cfg.get("plugins", "path_relative_to", default="%COMMANDER_PATH%"))
        self._auto_tweak_check.setChecked(cfg.get("plugins", "auto_tweak", default=False))
        self._wcx_view_combo.setCurrentText(cfg.get("plugins", "wcx_config_view_mode", default="by_plugin"))
        self.mark_clean()

    def save_settings(self) -> None:
        from atbcmder.core.config import Config
        cfg = Config()
        cfg.set("plugins", "filename_style", self._filename_combo.currentData())
        cfg.set("plugins", "path_relative_to", self._relative_edit.currentText())
        cfg.set("plugins", "auto_tweak", self._auto_tweak_check.isChecked())
        cfg.set("plugins", "wcx_config_view_mode", self._wcx_view_combo.currentData())
        cfg.save()
        self.mark_clean()