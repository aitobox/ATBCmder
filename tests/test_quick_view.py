import pytest
from PySide6.QtWidgets import QApplication
import os
import tempfile

from atbcmder.ui.quick_view_panel import QuickViewContainer, QuickViewPropertiesWidget
from atbcmder.core.fs_model import FileEntry

@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app

def test_quick_view_properties_widget_load_file(qapp, tmp_path):
    test_file = tmp_path / "sample.txt"
    test_file.write_text("hello world")
    
    widget = QuickViewPropertiesWidget()
    widget.load_file(str(test_file))
    assert widget.filepath == str(test_file)
    assert widget.lbl_full_path_val.text() == str(test_file)

def test_quick_view_container_load_text_file(qapp, tmp_path):
    test_file = tmp_path / "test.py"
    test_file.write_text("print('hello')")
    
    container = QuickViewContainer()
    container.load_file(str(test_file))
    assert container.current_filepath == str(test_file)
    container.cleanup()

def test_quick_view_container_fallback_properties(qapp, tmp_path):
    test_dir = tmp_path / "folder"
    test_dir.mkdir()
    
    container = QuickViewContainer()
    container.load_file(str(test_dir))
    assert container.current_filepath == str(test_dir)
    assert container.stack.currentIndex() == 1  # Properties view index
    container.cleanup()

def test_file_panel_quick_view_mode(qapp, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    
    panel = FilePanel(str(tmp_path), side="left")
    assert not panel.is_quick_view_active()
    
    # Enable quick view
    panel.set_quick_view_mode(True)
    assert panel.is_quick_view_active()
    assert panel._quick_view_container is not None
    assert panel.main_stack.currentWidget() == panel._quick_view_container
    
    # Update quick view
    test_file = tmp_path / "test.txt"
    test_file.write_text("content")
    panel.update_quick_view(str(test_file))
    assert panel._quick_view_container.current_filepath == str(test_file)
    
    # Disable quick view
    panel.set_quick_view_mode(False)
    assert not panel.is_quick_view_active()
    assert panel._quick_view_container is None
    assert panel.main_stack.currentWidget() == panel.tab_widget
