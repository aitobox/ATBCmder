import os
from PySide6.QtCore import QCoreApplication
from atbcmder.core.fs_model import FileSystemModel

def test_parent_directory_entry_exists(qtbot):
    model = FileSystemModel()
    temp_dir = os.path.expanduser("~")
    model.navigate_to(temp_dir)
    
    # Wait for the model to finish loading asynchronously
    def check_loaded():
        assert len(model.entries) > 0
    qtbot.waitUntil(check_loaded, timeout=5000)
    
    # The first entry should be the parent directory ".." if it's not root
    first_entry = model.entries[0]
    assert first_entry.name == ".."
    assert first_entry.is_dir is True
    
    # Explicitly wait for the thread to finish to prevent QThread destroyed warning
    if model._loader:
        model._loader.wait()


def test_flat_view_config_defaults():
    from atbcmder.core.config import Config, _DEFAULTS
    fv = _DEFAULTS["flat_view"]
    assert fv["soft_cap"] == 50000
    assert fv["batch_size"] == 400
    assert fv["exclude_dirs"] == []
