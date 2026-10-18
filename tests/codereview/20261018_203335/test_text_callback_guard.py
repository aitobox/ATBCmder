"""An obsolete append result must not clear a newer request's loading state."""
from __future__ import annotations

from pytestqt.qtbot import QtBot

from atbcmder.ui.universal_viewer.text_panel import TextPanel


def test_stale_append_does_not_clear_a_new_load_indicator(qtbot: QtBot) -> None:
    panel = TextPanel()
    qtbot.addWidget(panel)
    panel._load_generation = 2
    panel._is_streaming = True
    panel._on_append_chunk_loaded("obsolete", 8, True, gen=1)
    assert panel._is_streaming is True
    assert panel.code_viewer.toPlainText() == ""
    panel.cleanup()
