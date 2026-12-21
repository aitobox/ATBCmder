import pytest
from unittest.mock import patch
from PySide6.QtCore import Qt, QPoint, QModelIndex
from PySide6.QtWidgets import QMenu, QWidget
from atbcmder.ui.tree_view import DirTreeView
from atbcmder.core.i18n import tr

def test_tree_view_init(qtbot, tmp_path):
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)
    assert view.model() is not None
    assert not view.tree_model.show_files

def test_tree_view_toggle_show_files(qtbot, tmp_path, monkeypatch):
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)
    
    old_model = view.tree_model
    assert not old_model.show_files
    
    menu = view._create_context_menu()
    action = menu.actions()[0]
    
    action.trigger()
    
    assert view.tree_model is not old_model
    assert view.tree_model.show_files
    assert view.model() is view.tree_model

def test_tree_view_show_context_menu(qtbot, tmp_path, monkeypatch):
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)
    
    menu = view._create_context_menu()
    
    actions = menu.actions()
    assert len(actions) == 1
    assert actions[0].text() in ("Show Files", tr("Show Files"))
    assert actions[0].isCheckable()
    assert actions[0].parent() is menu
    menu.close()

def test_tree_view_on_clicked(qtbot, tmp_path):
    test_dir = tmp_path / "dummy_dir"
    test_dir.mkdir()
    
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)
    
    qtbot.waitUntil(lambda: view.model().rowCount(QModelIndex()) > 0, timeout=2000)
    
    index = view.model().index(0, 0)
    assert index.isValid()
    
    with qtbot.waitSignal(view.path_selected, timeout=1000) as blocker:
        view.clicked.emit(index)
        
    assert blocker.signal_triggered
    node = index.internalPointer()
    assert blocker.args[0] == node.entry.path

def test_tree_view_on_clicked_invalid_index(qtbot, tmp_path):
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)
    
    invalid_index = QModelIndex()
    assert not invalid_index.isValid()
    
    with qtbot.assertNotEmitted(view.path_selected):
        view._on_clicked(invalid_index)

def test_tree_view_ui_configuration(qtbot, tmp_path):
    from PySide6.QtWidgets import QAbstractItemView, QHeaderView
    from atbcmder.core.theme_manager import ThemeManager

    tm = ThemeManager.instance()
    prev_theme = tm.get_theme()
    try:
        tm.apply("stylish")
        view = DirTreeView(root_path=str(tmp_path))
        qtbot.addWidget(view)

        assert view.objectName() == "DirTreeSidebar"
        assert view.isSortingEnabled()
        assert view.selectionBehavior() == QAbstractItemView.SelectionBehavior.SelectRows
        assert view.uniformRowHeights()
        assert view.isHeaderHidden()
        assert view.header().sectionsClickable()
        assert not view.header().stretchLastSection()
        assert view.header().sectionResizeMode(0) == QHeaderView.ResizeMode.Stretch

        tm.apply("classic")
        assert not view.isHeaderHidden()
    finally:
        tm.apply(prev_theme)


def test_tree_view_sidebar_paints_in_light_and_dark_stylish(qtbot, tmp_path):
    from atbcmder.core.theme_manager import ThemeManager

    (tmp_path / "folder_a").mkdir()
    tm = ThemeManager.instance()
    prev_theme = tm.get_theme()
    try:
        view = DirTreeView(root_path=str(tmp_path))
        qtbot.addWidget(view)
        view.resize(240, 200)
        view.show()
        qtbot.waitUntil(lambda: view.model().rowCount(QModelIndex()) > 0, timeout=2000)

        for appearance in ("light", "dark"):
            tm.apply("stylish", appearance)
            img = view.grab().toImage()
            assert not img.isNull()
            assert img.width() > 0 and img.height() > 0
            assert view.isHeaderHidden()
    finally:
        tm.apply(prev_theme)

def test_tree_view_column_widths(qtbot, tmp_path):
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)

    view.setColumnHidden(1, False)
    view.setColumnHidden(2, False)
    view.setColumnHidden(3, False)
    
    assert view.columnWidth(1) == 150
    assert view.columnWidth(2) == 100
    assert view.columnWidth(3) == 100

