import pytest
from unittest.mock import patch, MagicMock
from PySide6.QtCore import QTimer

from atbcmder.core.fs_model import FileSystemModel
from atbcmder.core.config import Config

def test_fs_model_auto_refresh_gating(qtbot, tmp_path):
    # Setup mock config
    cfg = Config()
    cfg.set("auto_refresh", "watch_file_name_change", False)
    
    model = FileSystemModel()
    
    model.navigate_to(str(tmp_path))
    
    # Mock refresh timer to see if it gets started
    with patch.object(model._refresh_timer, 'start') as mock_start:
        model._on_dir_changed(str(tmp_path))
        mock_start.assert_not_called()  # Should not start if gated
        
    cfg.set("auto_refresh", "watch_file_name_change", True)
    cfg.set("auto_refresh", "watch_exclude_dirs", True)
    cfg.set("auto_refresh", "exclude_dirs_list", str(tmp_path))
    model.apply_auto_refresh_config()
    
    with patch.object(model._refresh_timer, 'start') as mock_start:
        model._on_dir_changed(str(tmp_path))
        mock_start.assert_not_called()  # Excluded path
        
    model.shutdown()

def test_attr_polling_setup(qtbot, tmp_path):
    cfg = Config()
    cfg.set("auto_refresh", "watch_attributes_change", True)
    cfg.set("auto_refresh", "attr_poll_interval", 1)
    
    model = FileSystemModel()
    model.navigate_to(str(tmp_path))
    qtbot.waitUntil(lambda: model._attr_poll_timer.isActive(), timeout=5000)
    
    assert hasattr(model, '_attr_poll_timer')
    assert model._attr_poll_timer.isActive()
    assert model._attr_poll_timer.interval() == 1000
    
    model.shutdown()
