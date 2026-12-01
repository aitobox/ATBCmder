import pytest
from PySide6.QtWidgets import QWidget
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.base_panel import BaseViewerPanel
from atbcmder.ui.universal_viewer.text_panel import TextPanel
from atbcmder.ui.universal_viewer.data_panel import DataPanel
from pathlib import Path

class DummyPanel(BaseViewerPanel):
    SUPPORTED_EXTENSIONS = frozenset({".dummy"})
    def __init__(self, parent=None):
        super().__init__(parent)
        self.load_called_count = 0
    
    def load(self, filepath: str) -> None:
        self._is_loaded = True
        self.load_called_count += 1

class FailingPanel(BaseViewerPanel):
    SUPPORTED_EXTENSIONS = frozenset({".fail"})
    def __init__(self, parent=None):
        super().__init__(parent)
        self.load_called = False
    
    def load(self, filepath: str) -> None:
        self.load_called = True
        raise RuntimeError("Failed to load custom panel")

def test_showEvent_triggers_load(qtbot, monkeypatch, tmp_path):
    import atbcmder.ui.universal_viewer.dialog
    dummy = DummyPanel()
    monkeypatch.setattr(atbcmder.ui.universal_viewer.dialog.UniversalViewerDialog, "_detect_panel", lambda self, ext: dummy)
    
    file_path = tmp_path / "test.dummy"
    file_path.write_text("dummy")
    
    dlg = UniversalViewerDialog(str(file_path))
    qtbot.addWidget(dlg)
    
    # Load should not be called in __init__
    assert dummy.load_called_count == 0
    assert not dummy.is_loaded
    
    # Trigger showEvent
    dlg.show()
    qtbot.waitUntil(lambda: dummy.load_called_count == 1, timeout=15000)
    assert dummy.is_loaded

    # Second showEvent shouldn't reload if is_loaded is True
    dlg.hide()
    dlg.show()
    assert dummy.load_called_count == 1

def test_showEvent_fallback_on_load_exception(qtbot, monkeypatch, tmp_path):
    import atbcmder.ui.universal_viewer.dialog
    failing = FailingPanel()
    monkeypatch.setattr(atbcmder.ui.universal_viewer.dialog.UniversalViewerDialog, "_detect_panel", lambda self, ext: failing)
    
    file_path = tmp_path / "test.fail"
    file_path.write_text("fallback content")
    
    dlg = UniversalViewerDialog(str(file_path))
    qtbot.addWidget(dlg)
    
    dlg.show()
    # Should fallback to TextPanel
    qtbot.waitUntil(lambda: isinstance(dlg.stack.currentWidget(), TextPanel), timeout=15000)
    fallback_panel = dlg.stack.currentWidget()
    assert fallback_panel.is_loaded
    assert failing.load_called

def test_base_panel_is_loaded_property(tmp_path):
    panel = BaseViewerPanel()
    assert not panel.is_loaded
    panel._is_loaded = True
    assert panel.is_loaded
    panel.cleanup()  # Base cleanup resets the loaded flag for every panel
    assert not panel.is_loaded

def test_data_panel_is_loaded(qtbot, tmp_path):
    file_path = tmp_path / "test.json"
    file_path.write_text('{"key": "value"}')
    panel = DataPanel()
    qtbot.addWidget(panel)
    assert not panel.is_loaded
    panel.load(str(file_path))
    assert panel.is_loaded


def test_load_triggers_worker(qtbot, tmp_path):
    from atbcmder.ui.universal_viewer.text_panel import TextPanel, FileLoaderWorker
    file_path = tmp_path / "test.txt"
    file_path.write_text("hello world")
    
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.load(str(file_path))
    
    assert panel._active_worker is not None
    panel.show()
    assert panel.overlay_label.isVisible()
    panel.cleanup()

def test_chunk_ready_sets_text(qtbot, tmp_path):
    from atbcmder.ui.universal_viewer.text_panel import TextPanel, FileLoaderWorker
    file_path = tmp_path / "test.txt"
    file_path.write_text("hello world")
    
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.load(str(file_path))
    
    qtbot.waitUntil(lambda: panel.text_edit.toPlainText() == "hello world", timeout=15000)
    assert not panel.overlay_label.isVisible()
    panel.cleanup()

def test_highlighter_disabled_for_log(qtbot, tmp_path):
    from atbcmder.ui.universal_viewer.text_panel import TextPanel, FileLoaderWorker
    file_path = tmp_path / "test.log"
    file_path.write_text("log data")
    
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.load(str(file_path))
    
    assert panel.highlighter.document() is None
    panel.cleanup()

