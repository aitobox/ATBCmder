"""Read-only streaming must not retain editable-document undo history."""

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget
from atbcmder.ui.universal_viewer.text_panel import TextPanel


@pytest.mark.parametrize("tail", [False, True])
def test_readonly_append_keeps_content_without_undo(qtbot: QtBot, tail: bool) -> None:
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel.code_viewer.setPlainText("first\n")
    try:
        if tail:
            panel._on_tail_appended("second\n")
        else:
            panel._on_append_chunk_loaded("second\n", 7, True, panel._load_generation)
        assert panel.code_viewer.toPlainText() == "first\nsecond\n"
        assert panel.code_viewer.isReadOnly()
        assert panel.code_viewer.document().availableUndoSteps() == 0
        assert not panel.code_viewer.isUndoRedoEnabled()
        panel.search_bar.search_text = "second"
        panel._perform_search()
        assert panel.code_viewer.textCursor().selectedText() == "second"
    finally:
        panel.cleanup()


def test_reload_and_encoding_change_keep_undo_disabled(qtbot: QtBot, tmp_path: Path) -> None:
    filepath = tmp_path / "log.txt"
    filepath.write_text("café\n", encoding="utf-8")
    panel = TextPanel()
    qtbot.addWidget(panel)
    try:
        panel.load(str(filepath), encoding="utf-8")
        qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() == "café\n")
        panel.change_encoding("latin-1")
        qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() == "cafÃ©\n")
        panel.change_encoding("utf-8")
        qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() == "café\n")
        panel._on_tail_appended("appended\n")
        assert panel.code_viewer.document().availableUndoSteps() == 0
        panel.load(str(filepath), encoding="utf-8")
        qtbot.waitUntil(lambda: panel.code_viewer.toPlainText() == "café\n")
        assert not panel.code_viewer.isUndoRedoEnabled()
    finally:
        panel.cleanup()


def test_shared_code_widget_still_supports_undo(qtbot: QtBot) -> None:
    widget = CodeViewerWidget()
    qtbot.addWidget(widget)
    widget.setReadOnly(False)
    widget.setPlainText("original")
    widget.textCursor().insertText("added ")
    assert widget.isUndoRedoEnabled()
    assert widget.document().isUndoAvailable()
    widget.undo()
    assert widget.toPlainText() == "original"
