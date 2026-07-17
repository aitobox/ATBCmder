from PySide6.QtWidgets import (
    QVBoxLayout, QGroupBox, QCheckBox, QLabel, QSpinBox, QHBoxLayout,
    QTextEdit
)
from .base_page import BaseOptionsPage
from ...core.i18n import tr

class AutoRefreshPage(BaseOptionsPage):
    page_title = "Auto refresh"
    page_category = "General"
    
    def __init__(self, parent=None):
        super().__init__(parent)
        
        layout = QVBoxLayout(self)
        
        # Group 1: Refresh file list
        self.gb_enable = QGroupBox(tr("Refresh file list"))
        gb_enable_layout = QVBoxLayout(self.gb_enable)
        
        self.cb_file_name = QCheckBox(tr("When files are created, deleted or renamed"))
        self.cb_attributes = QCheckBox(tr("When size, date or attributes change"))
        
        poll_layout = QHBoxLayout()
        self.lbl_poll = QLabel(tr("Polling interval (seconds):"))
        self.sp_poll = QSpinBox()
        self.sp_poll.setRange(1, 60)
        poll_layout.addWidget(self.lbl_poll)
        poll_layout.addWidget(self.sp_poll)
        poll_layout.addStretch()
        
        gb_enable_layout.addWidget(self.cb_file_name)
        gb_enable_layout.addWidget(self.cb_attributes)
        gb_enable_layout.addLayout(poll_layout)
        
        # Group 2: Disable auto-refresh
        self.gb_disable = QGroupBox(tr("Disable auto-refresh"))
        gb_disable_layout = QVBoxLayout(self.gb_disable)
        
        self.cb_foreground = QCheckBox(tr("When application is in the background"))
        self.cb_exclude = QCheckBox(tr("For the following paths and their subdirectories:"))
        self.txt_exclude = QTextEdit()
        self.txt_exclude.setMaximumHeight(100)
        
        gb_disable_layout.addWidget(self.cb_foreground)
        gb_disable_layout.addWidget(self.cb_exclude)
        gb_disable_layout.addWidget(self.txt_exclude)
        
        layout.addWidget(self.gb_enable)
        layout.addWidget(self.gb_disable)
        layout.addStretch()
        
        # Connections
        self.cb_file_name.toggled.connect(self._on_enable_changed)
        self.cb_attributes.toggled.connect(self._on_enable_changed)
        self.cb_exclude.toggled.connect(self.txt_exclude.setEnabled)
        
        self.cb_file_name.toggled.connect(self.mark_dirty)
        self.cb_attributes.toggled.connect(self.mark_dirty)
        self.sp_poll.valueChanged.connect(self.mark_dirty)
        self.cb_foreground.toggled.connect(self.mark_dirty)
        self.cb_exclude.toggled.connect(self.mark_dirty)
        self.txt_exclude.textChanged.connect(self.mark_dirty)
        
    def _on_enable_changed(self):
        enabled = self.cb_file_name.isChecked() or self.cb_attributes.isChecked()
        self.gb_disable.setEnabled(enabled)

    def load_settings(self):
        self.cb_file_name.setChecked(self._cfg.get("auto_refresh", "watch_file_name_change", default=True))
        self.cb_attributes.setChecked(self._cfg.get("auto_refresh", "watch_attributes_change", default=True))
        self.sp_poll.setValue(self._cfg.get("auto_refresh", "attr_poll_interval", default=5))
        self.cb_foreground.setChecked(self._cfg.get("auto_refresh", "watch_only_foreground", default=False))
        self.cb_exclude.setChecked(self._cfg.get("auto_refresh", "watch_exclude_dirs", default=False))
        self.txt_exclude.setPlainText(self._cfg.get("auto_refresh", "exclude_dirs_list", default=""))
        
        self._on_enable_changed()
        self.txt_exclude.setEnabled(self.cb_exclude.isChecked())
        self.mark_clean()

    def save_settings(self):
        if not self.is_dirty():
            return
            
        self._cfg.set("auto_refresh", "watch_file_name_change", self.cb_file_name.isChecked())
        self._cfg.set("auto_refresh", "watch_attributes_change", self.cb_attributes.isChecked())
        self._cfg.set("auto_refresh", "attr_poll_interval", self.sp_poll.value())
        self._cfg.set("auto_refresh", "watch_only_foreground", self.cb_foreground.isChecked())
        self._cfg.set("auto_refresh", "watch_exclude_dirs", self.cb_exclude.isChecked())
        self._cfg.set("auto_refresh", "exclude_dirs_list", self.txt_exclude.toPlainText())
        
        self.mark_clean()
        
        # Notify active models
        from PySide6.QtWidgets import QApplication
        from ...ui.main_window import MainWindow
        for w in QApplication.topLevelWidgets():
            if isinstance(w, MainWindow):
                if w.left_panel.current_model():
                    w.left_panel.current_model().apply_auto_refresh_config()
                if w.right_panel.current_model():
                    w.right_panel.current_model().apply_auto_refresh_config()
