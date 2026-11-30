import pytest
from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QKeyEvent
from atbcmder.ui.quick_search_overlay import QuickSearchOverlay


@pytest.fixture(autouse=True)
def _isolate_config(tmp_path, monkeypatch):
    import atbcmder.core.config as config_module
    from atbcmder.core.config import Config

    monkeypatch.setattr(config_module, "_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config_module, "_CONFIG_FILE", tmp_path / "atbcmder.xml")
    Config._instance = None
    yield
    Config._instance = None

def test_quick_search_overlay_signals(qtbot):
    overlay = QuickSearchOverlay()
    qtbot.addWidget(overlay)
    
    # Test text changed
    with qtbot.waitSignal(overlay.search_text_changed) as blocker:
        overlay.edit.setText("foo")
    assert blocker.args == ["foo"]
    
    # Test implicit mode
    overlay.show_mode(True)
    assert overlay.implicit_mode is True
    assert overlay.isHidden()
    assert overlay.timer.isActive()
    
    # Test explicit mode
    overlay.show_mode(False)
    assert overlay.implicit_mode is False
    assert not overlay.isHidden()
    
    # Test keyboard navigation signals via eventFilter
    with qtbot.waitSignal(overlay.navigate_match) as blocker:
        qtbot.keyPress(overlay.edit, Qt.Key.Key_Down)
    assert blocker.args == [1]
    
    with qtbot.waitSignal(overlay.navigate_match) as blocker:
        qtbot.keyPress(overlay.edit, Qt.Key.Key_Up)
    assert blocker.args == [-1]
    
    with qtbot.waitSignal(overlay.accept_match):
        qtbot.keyPress(overlay.edit, Qt.Key.Key_Enter)
        
    with qtbot.waitSignal(overlay.cancel_search):
        qtbot.keyPress(overlay.edit, Qt.Key.Key_Escape)

def test_quick_search_focus_out(qtbot):
    overlay = QuickSearchOverlay()
    qtbot.addWidget(overlay)
    
    with qtbot.waitSignal(overlay.focus_lost):
        from PySide6.QtGui import QFocusEvent
        from PySide6.QtCore import QCoreApplication
        event = QFocusEvent(QEvent.Type.FocusOut)
        QCoreApplication.sendEvent(overlay.edit, event)


def test_quick_search_original_controls(qtbot):
    overlay = QuickSearchOverlay()
    qtbot.addWidget(overlay)

    assert overlay.filter_button.text() == "Filter"
    assert overlay.match_beginning_button.text() == "{"
    assert overlay.match_ending_button.text() == "}"
    assert overlay.case_sensitive_button.text() == "Aa"
    assert overlay.files_button.text() == "F"
    assert overlay.directories_button.text() == "D"
    assert overlay.close_button.text() == "X"

    overlay.files_button.setChecked(False)
    overlay.directories_button.setChecked(False)
    assert overlay.files_button.isChecked() or overlay.directories_button.isChecked()


def test_unsaved_control_changes_last_for_current_session(qtbot):
    overlay = QuickSearchOverlay()
    qtbot.addWidget(overlay)

    overlay.show_for_mode("search")
    overlay.match_beginning_button.setChecked(False)
    overlay.hide()
    overlay.show_for_mode("filter")

    assert not overlay.match_beginning_button.isChecked()


@pytest.mark.parametrize("enabled", [True, False])
def test_current_options_reads_pinyin_search_from_config(qtbot, enabled: bool) -> None:
    from atbcmder.core.config import Config

    Config().set("quick_search", "pinyin_search", enabled)
    overlay = QuickSearchOverlay()
    qtbot.addWidget(overlay)
    assert overlay.current_options().pinyin_search is enabled
