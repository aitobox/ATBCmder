import pytest
from atbcmder.core.toolbar_manager import ToolbarManager, ToolbarDef

def test_toolbar_manager_middle_defaults(tmp_path, monkeypatch):
    from atbcmder.core.config import Config
    cfg = Config()
    cfg._config = {}
    
    mgr = ToolbarManager()
    middle = mgr.get_toolbar("middle")
    assert middle is not None
    assert middle.name == "middle"
    assert len(middle.items) > 5
    assert middle.items[0].command_id == "cm_Copy"
