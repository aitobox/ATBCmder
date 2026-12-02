"""Guards the issue #130 split of ``ui/file_panel.py``.

``file_panel`` must keep re-exporting the names that moved to
``file_table_view``, ``file_panel_tab`` and ``file_panel_tabbar`` as the
*same objects*, so legacy imports and class-level monkeypatching still work.
"""
from __future__ import annotations

import ast
import inspect

import pytest

from atbcmder.ui import file_panel, file_panel_tab, file_panel_tabbar, file_table_view


_MODULE_LOCAL_NAMES = {"logger"}


def _top_level_names(module) -> list[str]:
    tree = ast.parse(inspect.getsource(module))
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
            names.append(node.name)
        elif isinstance(node, ast.Assign):
            names += [t.id for t in node.targets if isinstance(t, ast.Name)]
    return [n for n in names if n not in _MODULE_LOCAL_NAMES]


@pytest.mark.parametrize("module", [file_table_view, file_panel_tab, file_panel_tabbar])
def test_file_panel_reexports_every_moved_name(module) -> None:
    names = _top_level_names(module)
    assert names, module.__name__
    for name in names:
        assert getattr(file_panel, name) is getattr(module, name), name


def test_split_modules_own_their_classes() -> None:
    assert file_panel.FilePanel.__module__ == "atbcmder.ui.file_panel"
    assert file_panel.FileTableView.__module__ == "atbcmder.ui.file_table_view"
    assert file_panel.FilePanelTab.__module__ == "atbcmder.ui.file_panel_tab"
    assert file_panel.ATBTabBar.__module__ == "atbcmder.ui.file_panel_tabbar"
    assert file_panel.DriveComboBox.__module__ == "atbcmder.ui.file_panel_tabbar"
    assert file_panel.DriveCornerContainer is file_panel.DriveComboBox


def test_panel_resolves_patched_helpers_through_its_own_namespace() -> None:
    """Tests patch ``file_panel.QMenu`` / ``get_cloud_drives`` / ``get_drive_icon``; FilePanel must look them up there."""
    # Drive enumeration lives in the module-level collect_drive_snapshot() (#398).
    src = inspect.getsource(file_panel.FilePanel) + inspect.getsource(file_panel.collect_drive_snapshot)
    for name in ("QMenu(", "get_cloud_drives(", "get_drive_icon("):
        assert name in src, name
    for name in ("QMenu", "get_cloud_drives", "get_drive_icon"):
        assert name in vars(file_panel), name


def test_tabbar_finds_enclosing_panel_via_lazy_import(qtbot, tmp_path) -> None:
    """ATBTabBar resolves FilePanel lazily (circular import); the parent walk must still work."""
    from PySide6.QtWidgets import QWidget

    holder = QWidget()
    qtbot.addWidget(holder)
    assert file_panel_tabbar.ATBTabBar(holder)._get_panel() is None

    panel = file_panel.FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    orphan_bar = file_panel_tabbar.ATBTabBar(panel.tab_widget)  # no explicit panel=
    assert orphan_bar._get_panel() is panel
