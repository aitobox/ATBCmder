"""The parsed document lives as long as it is shown: the table, filter expressions and copying
read it. Loading another file and cleaning up must release it."""

import json
import weakref
from pathlib import Path
from typing import Any

import pytest
from pytestqt.qtbot import QtBot

from atbcmder.ui.universal_viewer import data_panel


class TrackedDict(dict):
    """A normal dictionary with weak-reference support for lifetime assertions."""


@pytest.mark.parametrize("next_content", ["", "not valid JSON", '{"new": 42}'])
def test_parsed_data_is_released_by_reload_and_cleanup(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, next_content: str
) -> None:
    filepath = tmp_path / "data.json"
    filepath.write_text('{"nested": {"value": "hello"}, "other": false}', encoding="utf-8")
    parsed_refs: list[weakref.ReferenceType[TrackedDict]] = []
    original_loads = json.loads

    def tracked_loads(payload: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        parsed = TrackedDict(original_loads(payload, *args, **kwargs))
        parsed_refs.append(weakref.ref(parsed))
        return parsed

    monkeypatch.setattr(data_panel.fast_json, "loads", tracked_loads)
    panel = data_panel.DataPanel()
    qtbot.addWidget(panel)
    panel.load(str(filepath))
    assert len(parsed_refs) == 1
    assert panel.tree.topLevelItemCount() == 2
    nested = panel.tree.topLevelItem(0)
    value = nested.child(0)
    assert (value.text(0), value.text(1)) == ("value", "hello")
    assert panel.get_item_jsonpath(value) == "$.nested.value"
    panel.filter_edit.setText("hello")
    assert not nested.isHidden()
    assert panel.tree.topLevelItem(1).isHidden()
    panel.filter_edit.clear()
    assert not panel.tree.topLevelItem(1).isHidden()

    filepath.write_text(next_content, encoding="utf-8")
    panel.load(str(filepath))
    assert parsed_refs[0]() is None
    if next_content.startswith("{"):
        assert panel.tree.topLevelItem(0).text(1) == "42"
        assert panel.error_banner.isHidden()
        assert len(parsed_refs) == 2
    else:
        assert panel.tree.topLevelItemCount() == 0
        assert not panel.error_banner.isHidden()
    panel.cleanup()
    panel.cleanup()
    assert all(ref() is None for ref in parsed_refs)
    assert panel.tree.topLevelItemCount() == 0
    assert panel._all_items == []
    assert panel.summary_label.text() == ""
