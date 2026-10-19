"""Structured views must not retain a second copy of the parsed object tree."""

import json
import weakref
from pathlib import Path
from typing import Any, TextIO

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot

from atbcmder.ui.universal_viewer import data_panel


class TrackedDict(dict):
    """A normal dictionary with weak-reference support for lifetime assertions."""


@pytest.mark.parametrize("next_content", ["", "not valid JSON", '{"new": 42}'])
def test_parsed_data_released_without_changing_tree_or_reload(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, next_content: str
) -> None:
    filepath = tmp_path / "data.json"
    filepath.write_text('{"nested": {"value": "hello"}, "other": false}', encoding="utf-8")
    parsed_refs: list[weakref.ReferenceType[TrackedDict]] = []
    original_load = json.load

    def tracked_load(stream: TextIO) -> dict[str, Any]:
        parsed = TrackedDict(original_load(stream))
        parsed_refs.append(weakref.ref(parsed))
        return parsed

    monkeypatch.setattr(data_panel.json, "load", tracked_load)
    panel = data_panel.DataPanel()
    qtbot.addWidget(panel)
    panel.load(str(filepath))
    assert parsed_refs[0]() is None
    assert panel.tree.topLevelItemCount() == 2
    nested = panel.tree.topLevelItem(0)
    value = nested.child(0)
    assert (value.text(0), value.text(1)) == ("value", "hello")
    assert value.data(0, Qt.ItemDataRole.UserRole) == "nested.value"
    panel.filter_edit.setText("hello")
    assert not nested.isHidden()
    assert panel.tree.topLevelItem(1).isHidden()
    panel.filter_edit.clear()
    assert not panel.tree.topLevelItem(1).isHidden()

    filepath.write_text(next_content, encoding="utf-8")
    panel.load(str(filepath))
    if next_content.startswith("{"):
        assert panel.tree.topLevelItem(0).text(1) == "42"
        assert panel.error_banner.isHidden()
        assert parsed_refs[-1]() is None
    else:
        assert panel.tree.topLevelItemCount() == 0
        assert not panel.error_banner.isHidden()
    panel.cleanup()
    panel.cleanup()
    assert panel.tree.topLevelItemCount() == 0
    assert panel._all_items == []
    assert panel.summary_label.text() == ""
