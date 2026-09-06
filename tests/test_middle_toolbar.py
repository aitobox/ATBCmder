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
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", False)
    w = MainWindow()
    assert hasattr(w, "middle_toolbar_bar")
    
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", True)
    w2 = MainWindow()
    assert hasattr(w2, "splitter")
    assert not hasattr(w2, "middle_toolbar_bar")


def test_main_window_show_toolbar_preference(qtbot):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.config import Config
    
    cfg = Config()
    # Positive key takes precedence
    cfg.set("middle_toolbar", "show_toolbar", True)
    cfg.set("middle_toolbar", "use_classic_splitter", True)
    w = MainWindow()
    assert hasattr(w, "middle_toolbar_bar")
    
    cfg.set("middle_toolbar", "show_toolbar", False)
    cfg.set("middle_toolbar", "use_classic_splitter", False)
    w2 = MainWindow()
    assert hasattr(w2, "splitter")
    assert not hasattr(w2, "middle_toolbar_bar")


def test_middle_toolbar_options_page_positive_switch(qtbot):
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_toolbar import MiddleToolbarOptionsPage
    
    cfg = Config()
    
    # 1. Test positive key True
    cfg.set("middle_toolbar", "show_toolbar", True)
    cfg.set("middle_toolbar", "use_classic_splitter", False)
    page = MiddleToolbarOptionsPage()
    qtbot.addWidget(page)
    assert page.show_toolbar_check.isChecked() is True
    
    # 2. Test positive key False
    cfg.set("middle_toolbar", "show_toolbar", False)
    cfg.set("middle_toolbar", "use_classic_splitter", True)
    page2 = MiddleToolbarOptionsPage()
    qtbot.addWidget(page2)
    assert page2.show_toolbar_check.isChecked() is False
    
    # 3. Test fallback to legacy use_classic_splitter when show_toolbar is None
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", False)
    page3 = MiddleToolbarOptionsPage()
    qtbot.addWidget(page3)
    assert page3.show_toolbar_check.isChecked() is True  # not use_classic_splitter
    
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", True)
    page4 = MiddleToolbarOptionsPage()
    qtbot.addWidget(page4)
    assert page4.show_toolbar_check.isChecked() is False


def test_middle_toolbar_options_page_save(qtbot, monkeypatch):
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_toolbar import MiddleToolbarOptionsPage
    
    cfg = Config()
    monkeypatch.setattr(cfg, "save", lambda: None)
    
    page = MiddleToolbarOptionsPage()
    qtbot.addWidget(page)
    
    # Check it and save
    page.show_toolbar_check.setChecked(True)
    page.save_settings()
    assert cfg.get("middle_toolbar", "show_toolbar") is True
    assert cfg.get("middle_toolbar", "use_classic_splitter") is False
    
    # Uncheck it and save
    page.show_toolbar_check.setChecked(False)
    page.save_settings()
    assert cfg.get("middle_toolbar", "show_toolbar") is False
    assert cfg.get("middle_toolbar", "use_classic_splitter") is True


def test_middle_toolbar_default_enabled(qtbot):
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_toolbar import MiddleToolbarOptionsPage

    cfg = Config()
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", None)

    page = MiddleToolbarOptionsPage()
    qtbot.addWidget(page)
    assert page.show_toolbar_check.isChecked() is True


def test_middle_toolbar_clean_config_default_enabled(qtbot):
    from atbcmder.core.config import Config
    from atbcmder.ui.options.page_toolbar import MiddleToolbarOptionsPage

    cfg = Config()
    cfg._config = {}

    page = MiddleToolbarOptionsPage()
    qtbot.addWidget(page)
    assert page.show_toolbar_check.isChecked() is True


def test_main_window_default_shows_middle_toolbar(qtbot):
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.core.config import Config

    cfg = Config()
    cfg.set("middle_toolbar", "show_toolbar", None)
    cfg.set("middle_toolbar", "use_classic_splitter", None)
    w = MainWindow()
    assert hasattr(w, "middle_toolbar_bar")
    assert not hasattr(w, "splitter")



