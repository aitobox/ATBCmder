"""Tree construction restores the caller's drawing state, including on failure."""

from pathlib import Path
from typing import Any

import pytest
from pytestqt.qtbot import QtBot

from atbcmder.ui.universal_viewer.data_panel import DataPanel


@pytest.mark.parametrize("enabled", [True, False])
def test_tree_failure_restores_previous_state_and_reload_recovers(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, enabled: bool
) -> None:
    filepath = tmp_path / "data.json"
    filepath.write_text('{"first": 1, "second": 2}', encoding="utf-8")
    panel = DataPanel()
    qtbot.addWidget(panel)
    panel.tree.setUpdatesEnabled(enabled)
    build_tree = panel._build_tree

    def fail_after_build(*args: Any, **kwargs: Any) -> None:
        build_tree(*args, **kwargs)
        raise RuntimeError("injected tree construction failure")

    with monkeypatch.context() as scope:
        scope.setattr(panel, "_build_tree", fail_after_build)
        panel.load(str(filepath))
        assert not panel.error_banner.isHidden()
        assert "injected tree construction failure" in panel.error_label.text()
        assert panel.tree.updatesEnabled() is enabled
    panel.load(str(filepath))
    assert panel.error_banner.isHidden()
    assert panel.tree.topLevelItemCount() == 2
    assert panel.tree.topLevelItem(1).text(1) == "2"
    assert panel.tree.updatesEnabled() is enabled
    panel.cleanup()
    panel.cleanup()


def test_successful_tree_preserves_callers_disabled_updates(qtbot: QtBot, tmp_path: Path) -> None:
    filepath = tmp_path / "data.json"
    filepath.write_text('{"nested": {"value": 42}}', encoding="utf-8")
    panel = DataPanel()
    qtbot.addWidget(panel)
    panel.tree.setUpdatesEnabled(False)
    panel.load(str(filepath))
    assert not panel.tree.updatesEnabled()
    assert panel.tree.topLevelItem(0).child(0).text(1) == "42"
    panel.cleanup()
