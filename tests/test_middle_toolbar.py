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

def test_middle_toolbar_widget(qtbot):
    from PySide6.QtWidgets import QWidget
    from atbcmder.ui.middle_toolbar import MiddleToolBarWidget
    
    left = QWidget()
    right = QWidget()
    widget = MiddleToolBarWidget(left, right)
    qtbot.addWidget(widget)
    
    assert widget.get_ratio() == 0.5
    widget.set_ratio(0.3)
    assert widget.get_ratio() == 0.3

def test_main_window_classic_splitter_toggle(qtbot):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.config import Config
    
    cfg = Config()
    cfg.set("middle_toolbar", "use_classic_splitter", False)
    w = MainWindow()
    assert hasattr(w, "middle_toolbar_bar")
    
    cfg.set("middle_toolbar", "use_classic_splitter", True)
    w2 = MainWindow()
    assert hasattr(w2, "splitter")
    assert not hasattr(w2, "middle_toolbar_bar")
