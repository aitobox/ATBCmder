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
